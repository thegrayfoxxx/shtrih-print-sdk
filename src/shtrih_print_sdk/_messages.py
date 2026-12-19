"""Message-line framing and shared verified upload."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from struct import pack

from ._wire import BLOCK_REJECTION_CODES, decode_text, encode_text, wire_integer
from .catalog import CatalogEntryStatus
from .errors import (
    CommandRejectedError,
    DeviceError,
    DriverError,
    OutcomeUnknownError,
    ProtocolError,
    ScaleError,
    TransportError,
)
from .messages import MessageLine, MessageLineResult, MessageUploadResult

MESSAGE_WIDTH = 50
MESSAGE_BLOCK_SIZE = 8


@dataclass(frozen=True, slots=True)
class EncodedMessage:
    line: MessageLine
    address: bytes
    data: bytes

    def result(
        self, status: CatalogEntryStatus, error: ScaleError | None = None
    ) -> MessageLineResult:
        return MessageLineResult(
            self.line.message_number, self.line.line_number, status, error
        )


def message_address(message_number: int, line_number: int) -> bytes:
    return pack(
        "<HB",
        wire_integer("message_number", message_number, 65535, minimum=1),
        wire_integer("line_number", line_number, 255, minimum=1),
    )


def encode_message(line: MessageLine) -> EncodedMessage:
    if not isinstance(line, MessageLine):
        raise TypeError("expected MessageLine")
    address = message_address(line.message_number, line.line_number)
    text = encode_text("message text", line.text, MESSAGE_WIDTH)
    return EncodedMessage(line, address, text.ljust(MESSAGE_WIDTH, b" "))


def decode_message(message_number: int, line_number: int, data: bytes) -> MessageLine:
    try:
        text = decode_text(data)
    except UnicodeDecodeError as exc:
        raise ProtocolError("read_message_line: invalid CP1251 reply") from exc
    return MessageLine(
        message_number=message_number, line_number=line_number, text=text
    )


def upload_messages(
    lines: Iterable[MessageLine],
    write_block: Callable[[list[EncodedMessage]], None],
    read_line: Callable[[int, int], MessageLine] | None,
) -> MessageUploadResult:
    records = [encode_message(line) for line in lines]
    if len({record.address for record in records}) != len(records):
        raise ValueError("duplicate message and line number")
    results: list[MessageLineResult] = []
    success = (
        CatalogEntryStatus.VERIFIED
        if read_line is not None
        else CatalogEntryStatus.ACKNOWLEDGED
    )
    for offset in range(0, len(records), MESSAGE_BLOCK_SIZE):
        chunk = records[offset : offset + MESSAGE_BLOCK_SIZE]
        batch_results = _upload_block(chunk, write_block, read_line)
        results.extend(batch_results)
        if any(result.status is not success for result in batch_results):
            results.extend(_mark(records[len(results) :], CatalogEntryStatus.NOT_SENT))
            break
    return MessageUploadResult(tuple(results))


def _upload_block(
    chunk: list[EncodedMessage],
    write_block: Callable[[list[EncodedMessage]], None],
    read_line: Callable[[int, int], MessageLine] | None,
) -> list[MessageLineResult]:
    try:
        write_block(chunk)
    except OutcomeUnknownError as exc:
        return _mark(chunk, CatalogEntryStatus.UNKNOWN, exc)
    except (DriverError, TransportError) as exc:
        return _mark(chunk, CatalogEntryStatus.NOT_SENT, exc)
    except CommandRejectedError as exc:
        return _mark(chunk, CatalogEntryStatus.REJECTED, exc)
    except DeviceError as exc:
        for index, record in enumerate(chunk):
            if record.address == exc.data:
                return (
                    _verify(chunk[:index], read_line)
                    + [record.result(CatalogEntryStatus.REJECTED, exc)]
                    + _mark(chunk[index + 1 :], CatalogEntryStatus.SKIPPED)
                )
        if exc.data in (b"", b"\0\0\0") and exc.code in BLOCK_REJECTION_CODES:
            return _mark(chunk, CatalogEntryStatus.REJECTED, exc)
        return _mark(chunk, CatalogEntryStatus.UNKNOWN, exc)
    return _verify(chunk, read_line)


def _verify(
    records: list[EncodedMessage], read_line: Callable[[int, int], MessageLine] | None
) -> list[MessageLineResult]:
    if read_line is None:
        return _mark(records, CatalogEntryStatus.ACKNOWLEDGED)
    results = []
    for index, record in enumerate(records):
        line = record.line
        try:
            observed = read_line(line.message_number, line.line_number)
        except DeviceError as exc:
            results.append(record.result(CatalogEntryStatus.VERIFICATION_FAILED, exc))
        except (DriverError, TransportError, ProtocolError) as exc:
            results.extend(_mark(records[index:], CatalogEntryStatus.ACKNOWLEDGED, exc))
            break
        else:
            status = (
                CatalogEntryStatus.VERIFIED
                if observed.text == line.text.rstrip(" ")
                else CatalogEntryStatus.VERIFICATION_FAILED
            )
            results.append(record.result(status))
    return results


def _mark(
    records: list[EncodedMessage],
    status: CatalogEntryStatus,
    error: ScaleError | None = None,
) -> list[MessageLineResult]:
    return [record.result(status, error) for record in records]
