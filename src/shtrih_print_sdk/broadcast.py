"""Verified one-to-many catalog upload over direct IPv4 UDP."""

from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
from math import isfinite
from socket import AF_INET, SO_BROADCAST, SOCK_DGRAM, SOL_SOCKET, socket
from struct import unpack
from time import sleep

from ._plu import EncodedPlu
from ._udp import UdpSession
from ._upload import catalog_chunks, chunk_request, prepare_catalog, verify_records
from ._wire import DirectSession, request_frame
from .catalog import (
    BroadcastCounts,
    BroadcastTargetResult,
    BroadcastUploadResult,
    CatalogEntryResult,
    CatalogEntryStatus,
    CatalogUploadResult,
)
from .config import UdpConfig
from .errors import OutcomeUnknownError, ScaleError, SessionBusyError, TransportError
from .plu import BasicPlu, ExtendedPlu


def enable_broadcast(session: DirectSession, password: bytes) -> None:
    session.exchange("enable_broadcast", 0x0A, password, reply_size=0, modifying=True)


def finish_broadcast(session: DirectSession, password: bytes) -> BroadcastCounts:
    data = session.exchange(
        "finish_broadcast", 0x0B, password, reply_size=4, modifying=True
    )
    received, succeeded = unpack("<HH", data)
    return BroadcastCounts(received, succeeded)


@dataclass(slots=True)
class _Target:
    config: UdpConfig
    enable_error: ScaleError | None = None
    finish_error: ScaleError | None = None
    counts: BroadcastCounts | None = None
    needs_finish: bool = False

    @property
    def password(self) -> bytes:
        return self.config.admin_password.encode("ascii")

    def check_ready(self) -> None:
        try:
            with closing(UdpSession(self.config)) as session:
                status = session.exchange("broadcast_preflight", 0x12, reply_size=3)
            if status[2] & 0x40:
                raise SessionBusyError("target is already receiving broadcast commands")
        except ScaleError as exc:
            self.enable_error = exc

    def enable(self) -> None:
        self.needs_finish = True
        try:
            with closing(UdpSession(self.config)) as session:
                enable_broadcast(session, self.password)
        except ScaleError as exc:
            self.enable_error = exc
            self.needs_finish = isinstance(exc, OutcomeUnknownError)

    def finish(self) -> None:
        if not self.needs_finish:
            return
        try:
            with closing(UdpSession(self.config)) as session:
                self.counts = finish_broadcast(session, self.password)
        except ScaleError as exc:
            self.finish_error = exc

    def report(
        self, records: list[EncodedPlu], sent_records: int
    ) -> BroadcastTargetResult:
        entries = []
        if sent_records:
            with closing(UdpSession(self.config)) as session:
                entries = verify_records(
                    session,
                    self.password,
                    records[:sent_records],
                    unread_status=CatalogEntryStatus.UNKNOWN,
                )
        entries.extend(
            CatalogEntryResult(record.number, CatalogEntryStatus.NOT_SENT)
            for record in records[sent_records:]
        )
        return BroadcastTargetResult(
            self.config.host,
            CatalogUploadResult(tuple(entries)),
            self.counts,
            self.enable_error,
            self.finish_error,
        )


def upload_catalog_broadcast(
    network: str | IPv4Network,
    targets: Iterable[UdpConfig],
    records: Iterable[BasicPlu | ExtendedPlu],
    *,
    local_host: str = "0.0.0.0",
    packet_interval: float = 0.01,
    settle_delay: float = 0.1,
) -> BroadcastUploadResult:
    """Broadcast one catalog and check device counters and individual records.

    All targets must be ready before data is sent. Pass the actual IPv4 subnet
    in CIDR notation. Other devices already listening on that subnet may also
    receive the catalog.
    """
    group = [_Target(config) for config in targets]
    subnet = IPv4Network(network)
    port = _validate_targets(subnet, group)
    destination = (str(subnet.broadcast_address), port)
    if not all(
        isfinite(delay) and delay >= 0 for delay in (packet_interval, settle_delay)
    ):
        raise ValueError("broadcast delays must be finite and nonnegative")
    address = IPv4Address(local_host)
    if not address.is_unspecified and not _is_host(subnet, address):
        raise ValueError(
            "broadcast local_host must be an address in the selected subnet"
        )
    prepared = prepare_catalog(records)
    chunks = list(catalog_chunks(prepared))
    for target in group:
        if chunks:
            target.check_ready()
    sent = sent_records = 0
    send_error = None
    if chunks and not any(target.enable_error is not None for target in group):
        try:
            with socket(AF_INET, SOCK_DGRAM) as sender:
                sender.setsockopt(SOL_SOCKET, SO_BROADCAST, 1)
                sender.bind((local_host, 0))
                sender.settimeout(max(target.config.timeout for target in group))
                for target in group:
                    target.enable()
                    if target.enable_error is not None:
                        break
                else:
                    for chunk in chunks:
                        if sent and packet_interval:
                            sleep(packet_interval)
                        command, payload = chunk_request(chunk, b"0000")
                        packet = request_frame(command, payload)
                        if sender.sendto(packet, destination) != len(packet):
                            raise OSError("incomplete UDP datagram send")
                        sent += 1
                        sent_records += len(chunk)
        except OSError as exc:
            send_error = TransportError(f"broadcast send failed: {exc}")
        finally:
            try:
                if sent and settle_delay:
                    sleep(settle_delay)
            finally:
                for target in group:
                    target.finish()
    return BroadcastUploadResult(
        len(chunks),
        sent,
        tuple(target.report(prepared, sent_records) for target in group),
        send_error,
    )


def _validate_targets(subnet: IPv4Network, targets: list[_Target]) -> int:
    if not 1 <= subnet.prefixlen <= 30 or subnet.broadcast_address.is_multicast:
        raise ValueError("expected an IPv4 subnet with a directed broadcast address")
    if not targets:
        raise ValueError("at least one broadcast target is required")
    if not all(isinstance(target.config, UdpConfig) for target in targets):
        raise TypeError("broadcast targets must be UdpConfig instances")
    hosts: set[IPv4Address] = set()
    port = targets[0].config.port
    for target in targets:
        config = target.config
        host = IPv4Address(config.host)
        if host in hosts or not _is_host(subnet, host):
            raise ValueError(
                "target IPv4 addresses must be distinct hosts in the selected subnet"
            )
        if config.port != port or config.synchronize:
            raise ValueError(
                "broadcast targets need a shared port and synchronization disabled"
            )
        hosts.add(host)
    return port


def _is_host(subnet: IPv4Network, address: IPv4Address) -> bool:
    return (
        address in subnet
        and address not in (subnet.network_address, subnet.broadcast_address)
        and not address.is_multicast
    )
