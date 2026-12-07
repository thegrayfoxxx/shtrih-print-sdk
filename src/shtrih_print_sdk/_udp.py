"""Unicast UDP, with optional reply synchronization."""

from collections.abc import Callable
from socket import AF_INET, SOCK_DGRAM, socket
from time import sleep

from ._wire import ACK, ENQ, NAK, STE, parse_response, request_frame, result_data
from .config import UdpConfig
from .errors import (
    CommandRejectedError,
    OutcomeUnknownError,
    ProtocolError,
    ResponseTimeoutError,
    SessionBusyError,
    TransportError,
)

_MAX_DATAGRAM_SIZE = 65535
_ACK_WINDOW = 1.0
_SYNC_COMMANDS = frozenset(
    {
        0x08,
        0x16,
        0x18,
        0x19,
        0x30,
        0x31,
        0x32,
        0x37,
        0x40,
        0x41,
        0x42,
        0x44,
        0x45,
        0xE1,
        0xE2,
        0xE3,
    }
)


class UdpSession:
    def __init__(self, config: UdpConfig) -> None:
        self._config = config
        self._socket: socket | None = None
        self._closed = False

    def open(self) -> socket:
        if self._closed:
            raise TransportError("UDP session is closed")
        if self._socket is not None:
            return self._socket

        config = self._config
        sock = None
        try:
            sock = socket(AF_INET, SOCK_DGRAM)
            sock.settimeout(config.timeout)
            sock.bind((config.local_host, config.local_port))
            sock.connect((config.host, config.port))
        except OSError as exc:
            if sock is not None:
                sock.close()
            raise TransportError(
                f"cannot open UDP session to {config.host}:{config.port}"
            ) from exc
        self._socket = sock
        return sock

    def close(self) -> None:
        self._closed = True
        if self._socket is not None:
            sock, self._socket = self._socket, None
            sock.close()

    def exchange(
        self,
        operation: str,
        command: int,
        payload: bytes = b"",
        *,
        reply_size: int | None,
        error_sizes: tuple[int, ...] = (0,),
        modifying: bool = False,
    ) -> bytes:
        sock = self.open()
        if self._config.synchronize and command in _SYNC_COMMANDS:
            return self._sync_exchange(
                sock, operation, command, payload, reply_size, error_sizes, modifying
            )
        self._send(sock, operation, request_frame(command, payload))
        try:
            reply = self._receive(sock, operation)
            if reply == NAK:
                raise CommandRejectedError(f"{operation}: scale returned NAK")
            return result_data(
                operation,
                parse_response(operation, command, reply, reply_size, error_sizes),
            )
        except (CommandRejectedError, SessionBusyError):
            raise
        except (TransportError, ProtocolError) as exc:
            # The next request could otherwise consume a late reply to this command.
            self.close()
            if modifying:
                raise OutcomeUnknownError(operation, exc) from exc
            raise

    @staticmethod
    def _send(sock: socket, operation: str, packet: bytes) -> None:
        try:
            if sock.send(packet) != len(packet):
                raise TransportError(f"{operation}: incomplete UDP send")
        except OSError as exc:
            raise TransportError(f"{operation}: UDP send failed") from exc

    @staticmethod
    def _receive(sock: socket, operation: str) -> bytes:
        try:
            reply = sock.recv(_MAX_DATAGRAM_SIZE)
        except TimeoutError as exc:
            raise ResponseTimeoutError(f"{operation}: UDP reply timed out") from exc
        except OSError as exc:
            raise TransportError(f"{operation}: UDP receive failed") from exc
        if len(reply) == 7 and reply[0] == 0x0B:
            raise SessionBusyError(
                f"{operation}: another UDP endpoint owns the saved reply"
            )
        return reply

    def _sync_exchange(
        self,
        sock: socket,
        operation: str,
        command: int,
        payload: bytes,
        reply_size: int | None,
        error_sizes: tuple[int, ...],
        modifying: bool,
    ) -> bytes:
        self._send(sock, operation, ENQ)
        if self._receive(sock, operation) != ACK:
            raise SessionBusyError(f"{operation}: scale is not ready for a new command")

        def parse(reply: bytes) -> tuple[int, bytes]:
            return parse_response(
                operation, command, reply, reply_size, error_sizes, prefix=STE
            )

        self._send(sock, operation, request_frame(command, payload, prefix=STE))
        try:
            try:
                reply = self._receive(sock, operation)
            except ResponseTimeoutError:
                response = self._recover(sock, operation, parse)
            else:
                if reply == NAK:
                    raise CommandRejectedError(f"{operation}: scale returned NAK")
                try:
                    response = parse(reply)
                except ProtocolError:
                    self._send(sock, operation, NAK)
                    response = self._recover(sock, operation, parse)
        except (CommandRejectedError, SessionBusyError):
            raise
        except (TransportError, ProtocolError) as exc:
            self.close()
            if modifying:
                raise OutcomeUnknownError(operation, exc) from exc
            raise

        try:
            self._confirm(sock, operation, response, parse)
        except (TransportError, ProtocolError):
            # The response is already known; only the transport's readiness is uncertain.
            self.close()
        return result_data(operation, response)

    def _recover(
        self, sock: socket, operation: str, parse: Callable[[bytes], tuple[int, bytes]]
    ) -> tuple[int, bytes]:
        for attempt in range(self._config.recovery_attempts):
            self._send(sock, operation, ENQ)
            try:
                reply = self._receive(sock, operation)
            except ResponseTimeoutError:
                continue
            except SessionBusyError as exc:
                raise ProtocolError(
                    f"{operation}: the saved response is no longer available"
                ) from exc
            if reply == ACK:
                break
            if reply == NAK:
                if attempt + 1 < self._config.recovery_attempts:
                    sleep(_ACK_WINDOW)
                continue
            try:
                return parse(reply)
            except ProtocolError:
                self._send(sock, operation, NAK)
        raise ResponseTimeoutError(
            f"{operation}: could not recover the saved UDP reply"
        )

    def _confirm(
        self,
        sock: socket,
        operation: str,
        response: tuple[int, bytes],
        parse: Callable[[bytes], tuple[int, bytes]],
    ) -> None:
        self._send(sock, operation, ACK)
        for attempt in range(self._config.recovery_attempts):
            self._send(sock, operation, ENQ)
            try:
                reply = self._receive(sock, operation)
            except ResponseTimeoutError:
                continue
            if reply == ACK:
                return
            if reply == NAK:
                if attempt + 1 < self._config.recovery_attempts:
                    sleep(_ACK_WINDOW)
            elif parse(reply) == response:
                self._send(sock, operation, ACK)
            else:
                raise ProtocolError(
                    f"{operation}: replay differs from the original response"
                )
        raise ResponseTimeoutError(
            f"{operation}: could not confirm the UDP acknowledgment"
        )
