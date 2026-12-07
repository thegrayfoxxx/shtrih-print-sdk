"""Shared command and response framing."""

from functools import reduce
from operator import xor
from typing import Protocol

from .errors import DeviceError, ProtocolError

STX = 0x02
STE = 0x03
ENQ = b"\x05"
ACK = b"\x06"
NAK = b"\x15"

# These block results reject the command before processing any record,
# when the reply does not contain a failing record address.
BLOCK_REJECTION_CODES = frozenset({120, 121, 122, 123, 124, 167, 170})


def wire_integer(name: str, value: int, maximum: int, *, minimum: int = 0) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer between {minimum} and {maximum}")
    return value


def encode_text(name: str, value: str, width: int, encoding: str = "cp1251") -> bytes:
    try:
        data = value.encode(encoding)
    except UnicodeEncodeError as exc:
        raise ValueError(f"{name} must be encodable as {encoding}") from exc
    if len(data) > width or b"\0" in data:
        raise ValueError(f"{name} must be at most {width} bytes and contain no NUL")
    return data


def decode_text(data: bytes, encoding: str = "cp1251") -> str:
    return data.split(b"\0", 1)[0].rstrip(b" ").decode(encoding)


class DirectSession(Protocol):
    def open(self) -> object: ...
    def close(self) -> None: ...

    def exchange(
        self,
        operation: str,
        command: int,
        payload: bytes = b"",
        *,
        reply_size: int | None,
        error_sizes: tuple[int, ...] = (0,),
        modifying: bool = False,
    ) -> bytes: ...


def request_frame(command: int, payload: bytes, *, prefix: int = STX) -> bytes:
    size = 0xFF if command in (0x55, 0x59) else len(payload) + 1
    return bytes((prefix, size, command)) + payload


def lrc(frame: bytes) -> int:
    return reduce(xor, frame[1:], 0)


def parse_response(
    operation: str,
    command: int,
    frame: bytes,
    reply_size: int | None,
    error_sizes: tuple[int, ...],
    *,
    prefix: int = STX,
) -> tuple[int, bytes]:
    if len(frame) < 4 or frame[0] != prefix or frame[1] != len(frame) - 2:
        raise ProtocolError(f"{operation}: invalid reply frame")
    if frame[2] != command:
        raise ProtocolError(f"{operation}: reply echoed command 0x{frame[2]:02X}")
    result, data = frame[3], frame[4:]
    if result and len(data) not in error_sizes:
        raise ProtocolError(f"{operation}: invalid device error reply length")
    if not result and reply_size is not None and len(data) != reply_size:
        raise ProtocolError(f"{operation}: unexpected reply payload length {len(data)}")
    return result, data


def result_data(operation: str, response: tuple[int, bytes]) -> bytes:
    code, data = response
    if code:
        raise DeviceError(operation, code, data=data)
    return data


def driver_wire_data(
    output: object, command: int, code: int, size: int
) -> bytes | None:
    """Return one unambiguous response from the official driver's Output log."""
    if not isinstance(output, str):
        return None
    replies = set()
    for packet in output.split("|"):
        try:
            frame = bytes.fromhex(packet)
            if (
                len(frame) >= 5
                and len(frame) == frame[1] + 3
                and frame[-1] == lrc(frame[:-1])
            ):
                frame = frame[:-1]
            result, data = parse_response(
                "driver reply", command, frame, size, (0, size)
            )
        except (ValueError, ProtocolError):
            continue
        if result == code and len(data) == size:
            replies.add(data)
    return replies.pop() if len(replies) == 1 else None
