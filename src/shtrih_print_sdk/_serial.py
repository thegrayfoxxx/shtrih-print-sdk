"""RS-232C transport with response replay and no command retransmission."""

from typing import TYPE_CHECKING

from ._wire import ACK, ENQ, NAK, STX, lrc, parse_response, request_frame, result_data
from .config import SerialConfig
from .errors import (
    CommandRejectedError,
    OutcomeUnknownError,
    ProtocolError,
    ResponseTimeoutError,
    SessionBusyError,
    TransportError,
)

if TYPE_CHECKING:
    from serial import Serial


class SerialSession:
    def __init__(self, config: SerialConfig) -> None:
        self._config = config
        self._port: Serial | None = None
        self._closed = False

    def open(self) -> "Serial":
        if self._closed:
            raise TransportError("RS-232C session is closed")
        if self._port is None:
            try:
                from serial import Serial
            except ImportError as exc:
                raise TransportError(
                    "RS-232C requires shtrih-print-sdk[serial]"
                ) from exc
            config = self._config
            try:
                self._port = Serial(
                    config.port,
                    baudrate=config.baudrate,
                    bytesize=8,
                    parity="N",
                    stopbits=1,
                    xonxoff=False,
                    rtscts=False,
                    dsrdtr=False,
                    timeout=config.timeout,
                    write_timeout=config.timeout,
                )
            except OSError as exc:
                raise TransportError(f"cannot open RS-232C port {config.port}") from exc
        return self._port

    def close(self) -> None:
        self._closed = True
        if self._port is not None:
            port, self._port = self._port, None
            port.close()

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
        port = self.open()
        try:
            # If a response is pending, it cannot be attributed to this command.
            _write(port, ENQ, operation)
            if _read(port, 1, operation) != NAK:
                raise SessionBusyError(f"{operation}: RS-232C scale is not ready")
        except (TransportError, ProtocolError):
            self.close()
            raise

        packet = request_frame(command, payload)
        try:
            # A serial write exception may occur after some bytes reached the scale.
            _write(port, packet + bytes((lrc(packet),)), operation)
            try:
                if _read(port, 1, operation) == NAK:
                    raise CommandRejectedError(f"{operation}: scale returned NAK")
            except ResponseTimeoutError:
                # The command ACK may have been lost. Only query for the saved reply.
                pass
            response = self._get_response(
                port, operation, command, reply_size, error_sizes
            )
        except CommandRejectedError:
            raise
        except (TransportError, ProtocolError) as exc:
            self.close()
            if modifying:
                raise OutcomeUnknownError(operation, exc) from exc
            raise

        try:
            _write(port, ACK, operation)
        except TransportError:
            # As with UDP, an ACK failure does not invalidate a response already read.
            self.close()
        return result_data(operation, response)

    def _get_response(
        self,
        port: "Serial",
        operation: str,
        command: int,
        reply_size: int | None,
        error_sizes: tuple[int, ...],
    ) -> tuple[int, bytes]:
        for attempt in range(self._config.recovery_attempts):
            _write(port, ENQ, operation)
            try:
                control = _read(port, 1, operation)
                if control == NAK:
                    raise TransportError(
                        f"{operation}: scale has no saved RS-232C reply"
                    )
                if control != ACK:
                    raise ProtocolError(
                        f"{operation}: invalid reply to RS-232C ENQ (0x{control.hex()})"
                    )
                header = _read(port, 2, operation)
                if header[0] != STX or header[1] < 2:
                    raise ProtocolError(f"{operation}: invalid RS-232C reply header")
                frame_and_check = header + _read(port, header[1] + 1, operation)
                if lrc(frame_and_check) != 0:
                    raise ProtocolError(f"{operation}: RS-232C reply LRC mismatch")
                return parse_response(
                    operation, command, frame_and_check[:-1], reply_size, error_sizes
                )
            except (ResponseTimeoutError, ProtocolError):
                if attempt + 1 == self._config.recovery_attempts:
                    raise
                try:
                    port.reset_input_buffer()
                except OSError as exc:
                    raise TransportError(
                        f"{operation}: cannot clear RS-232C input"
                    ) from exc
                _write(port, NAK, operation)
        raise AssertionError("SerialConfig requires at least one response attempt")


def _read(port: "Serial", size: int, operation: str) -> bytes:
    try:
        data = port.read(size)
    except OSError as exc:
        raise TransportError(f"{operation}: RS-232C read failed") from exc
    if len(data) != size:
        raise ResponseTimeoutError(f"{operation}: RS-232C reply timed out")
    return data


def _write(port: "Serial", data: bytes, operation: str) -> None:
    try:
        if port.write(data) != len(data):
            raise TransportError(f"{operation}: incomplete RS-232C write")
    except OSError as exc:
        raise TransportError(f"{operation}: RS-232C write failed") from exc
