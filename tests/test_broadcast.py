import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from shtrih_print_sdk import (
    BasicPlu,
    BroadcastCounts,
    CatalogEntryStatus,
    DeviceError,
    ExtendedPlu,
    OutcomeUnknownError,
    ResponseTimeoutError,
    ScaleClient,
    UdpConfig,
    upload_catalog_broadcast,
)
from shtrih_print_sdk._plu import encode_plu

_ADDRESS = "127.255.255.255"
_NETWORK = "127.0.0.0/8"


class BroadcastFailureTests(unittest.TestCase):
    def test_lost_enable_reply_stops_confirmed_and_possibly_enabled_devices(
        self,
    ) -> None:
        targets = [UdpConfig(host=f"127.0.0.{number}") for number in (1, 2)]
        record = BasicPlu(number=1, item_code=1, name="Test", price_minor=99)

        with (
            patch("shtrih_print_sdk.broadcast.socket", autospec=True) as factory,
            patch("shtrih_print_sdk.broadcast.UdpSession", autospec=True) as session,
        ):
            session.return_value.exchange.side_effect = [
                bytes(3),
                bytes(3),
                b"",
                OutcomeUnknownError(
                    "enable_broadcast", ResponseTimeoutError("no response")
                ),
                bytes(4),
                bytes(4),
            ]
            result = upload_catalog_broadcast(_NETWORK, targets, [record])

        self.assertFalse(result.all_verified)
        self.assertEqual(result.sent_datagrams, 0)
        self.assertIsInstance(result.targets[1].enable_error, OutcomeUnknownError)
        for target in result.targets:
            self.assertEqual(target.counts, BroadcastCounts(0, 0))
            self.assertEqual(
                target.catalog.entries[0].status, CatalogEntryStatus.NOT_SENT
            )
        self.assertEqual(
            [call.args[1] for call in session.return_value.exchange.call_args_list],
            [0x12, 0x12, 0x0A, 0x0A, 0x0B, 0x0B],
        )
        factory.return_value.__enter__.return_value.sendto.assert_not_called()

    def test_readback_match_does_not_override_missing_datagram_counter(self) -> None:
        target = UdpConfig(host="127.0.0.1")
        record = BasicPlu(number=1, item_code=1, name="Test", price_minor=99)
        with (
            patch("shtrih_print_sdk.broadcast.socket", autospec=True) as factory,
            patch("shtrih_print_sdk.broadcast.UdpSession", autospec=True) as session,
        ):
            sender = factory.return_value.__enter__.return_value
            sender.sendto.side_effect = lambda packet, address: len(packet)
            session.return_value.exchange.side_effect = [
                bytes(3),
                b"",
                bytes(4),
                encode_plu(record).data,
            ]
            result = upload_catalog_broadcast(
                _NETWORK, [target], [record], settle_delay=0
            )
        self.assertEqual(result.sent_datagrams, 1)
        self.assertTrue(result.targets[0].catalog.all_verified)
        self.assertFalse(result.all_verified)

    def test_partial_local_send_still_finishes_and_verifies_sent_prefix(self) -> None:
        target = UdpConfig(host="127.0.0.1")
        first = BasicPlu(number=1, item_code=1, name="Test", price_minor=99)
        second = BasicPlu(number=2, item_code=2, name="Test 2", price_minor=99)
        with (
            patch("shtrih_print_sdk.broadcast.socket", autospec=True) as factory,
            patch("shtrih_print_sdk.broadcast.UdpSession", autospec=True) as session,
        ):
            sender = factory.return_value.__enter__.return_value
            sender.sendto.side_effect = [86, OSError("send failed")]
            session.return_value.exchange.side_effect = [
                bytes(3),
                b"",
                b"\x01\0\x01\0",
                encode_plu(first).data,
            ]
            result = upload_catalog_broadcast(
                _NETWORK, [target], [first, second], packet_interval=0, settle_delay=0
            )
        self.assertEqual(result.planned_datagrams, 2)
        self.assertEqual(result.sent_datagrams, 1)
        self.assertIsNotNone(result.send_error)
        self.assertEqual(result.targets[0].counts, BroadcastCounts(1, 1))
        self.assertEqual(
            [entry.status for entry in result.targets[0].catalog.entries],
            [CatalogEntryStatus.VERIFIED, CatalogEntryStatus.NOT_SENT],
        )

    def test_out_of_subnet_target_is_rejected_before_io(self) -> None:
        target = UdpConfig(host="192.0.2.1")
        record = BasicPlu(number=1, item_code=1, name="Test", price_minor=99)
        with (
            patch("shtrih_print_sdk.broadcast.UdpSession") as session,
            self.assertRaisesRegex(ValueError, "selected subnet"),
        ):
            upload_catalog_broadcast(_NETWORK, [target], [record])
        session.assert_not_called()


@unittest.skipUnless(
    sys.platform == "linux", "the emulator's UDP broadcast needs Linux"
)
class BroadcastIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reservation:
            reservation.bind(("127.0.0.1", 0))
            self.port = reservation.getsockname()[1]
        self.first = self._start("127.0.0.1")
        self.second = self._start("127.0.0.2")

    def _start(self, host: str) -> UdpConfig:
        log = self.enterContext(tempfile.TemporaryFile())
        process = subprocess.Popen(
            [
                sys.executable,
                "-X",
                "utf8",
                "-m",
                "shtrih_print_emulator",
                "--host",
                host,
                "--port",
                str(self.port),
                "--broadcast-address",
                _ADDRESS,
            ],
            stdout=log,
            stderr=log,
        )
        self.addCleanup(self._stop, process)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.settimeout(0.1)
            probe.connect((host, self.port))
            deadline = time.monotonic() + 5.0
            while process.poll() is None and time.monotonic() < deadline:
                try:
                    probe.send(b"\x05")
                    if probe.recv(16) == b"\x06":
                        return UdpConfig(host=host, port=self.port, timeout=0.25)
                except (TimeoutError, ConnectionError):
                    continue
        self._stop(process)
        log.seek(0)
        self.fail(log.read().decode("utf-8", errors="replace"))

    @staticmethod
    def _stop(process: subprocess.Popen[bytes]) -> None:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)

    def test_two_devices_receive_and_verify_mixed_catalog(self) -> None:
        records = [BasicPlu(number=1, item_code=101, name="Груши", price_minor=99)]
        extended = [
            ExtendedPlu(number=n, item_code=100 + n, name="Яблоки", price_minor=123)
            for n in range(2, 9)
        ]
        result = upload_catalog_broadcast(
            _NETWORK, [self.first, self.second], [*records, *extended]
        )
        self.assertTrue(result.all_verified, result)
        self.assertEqual(result.sent_datagrams, 3)
        for target in result.targets:
            self.assertEqual(target.counts, BroadcastCounts(3, 3))
        # A second upload also checks that the first completed and disabled reception.
        self.assertTrue(
            upload_catalog_broadcast(
                _NETWORK, [self.first, self.second], records
            ).all_verified
        )

    def test_unreachable_target_prevents_sending_catalog(self) -> None:
        missing = UdpConfig(host="127.0.0.3", port=self.port, timeout=0.1)
        record = BasicPlu(number=1, item_code=1, name="Груши", price_minor=99)
        result = upload_catalog_broadcast(_NETWORK, [self.first, missing], [record])
        self.assertEqual(result.sent_datagrams, 0)
        self.assertFalse(result.all_verified)
        self.assertIsNotNone(result.targets[1].enable_error)
        with ScaleClient(self.first) as scale, self.assertRaises(DeviceError):
            scale.read_plu(1)

    def test_partial_block_is_reported_per_device(self) -> None:
        # Only the second scale interprets the group field as a packed date.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as control:
            control.settimeout(1)
            control.connect((self.second.host, self.port))
            control.send(b"\x02\x06\x8d" + b"0030\x01")
            self.assertEqual(control.recv(16), b"\x02\x02\x8d\x00")
        records = [
            ExtendedPlu(
                number=n,
                item_code=n,
                name="Яблоки",
                price_minor=100,
                group_code_or_date=group,
            )
            for n, group in [(1, 0), (2, 9999), (3, 0)]
        ]
        result = upload_catalog_broadcast(_NETWORK, [self.first, self.second], records)
        first, second = result.targets
        self.assertFalse(result.all_verified)
        self.assertEqual(first.counts, BroadcastCounts(1, 1))
        self.assertEqual(second.counts, BroadcastCounts(1, 0))
        self.assertTrue(first.catalog.all_verified)
        self.assertEqual(
            [entry.status for entry in second.catalog.entries],
            [
                CatalogEntryStatus.VERIFIED,
                CatalogEntryStatus.VERIFICATION_FAILED,
                CatalogEntryStatus.VERIFICATION_FAILED,
            ],
        )
