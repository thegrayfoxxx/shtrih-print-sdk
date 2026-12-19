"""Batch upload and read-back for the direct protocol."""

from collections.abc import Iterable, Iterator
from itertools import groupby, islice

from ._plu import EncodedPlu, decode_basic, decode_extended, encode_plu
from ._wire import BLOCK_REJECTION_CODES, DirectSession
from .catalog import CatalogEntryResult, CatalogEntryStatus, CatalogUploadResult
from .errors import (
    CommandRejectedError,
    DeviceError,
    OutcomeUnknownError,
    ProtocolError,
    ScaleError,
    TransportError,
)
from .plu import BasicPlu, ExtendedPlu


def prepare_catalog(records: Iterable[BasicPlu | ExtendedPlu]) -> list[EncodedPlu]:
    prepared = [encode_plu(record) for record in records]
    if len({record.number for record in prepared}) != len(prepared):
        raise ValueError("catalog contains duplicate PLU numbers")
    return prepared


def catalog_chunks(records: Iterable[EncodedPlu]) -> Iterator[tuple[EncodedPlu, ...]]:
    for extended, group in groupby(records, lambda record: record.extended):
        while chunk := tuple(islice(group, 6 if extended else 1)):
            yield chunk


def chunk_request(chunk: tuple[EncodedPlu, ...], password: bytes) -> tuple[int, bytes]:
    first = chunk[0]
    if first.extended:
        data = b"".join(record.address + record.data for record in chunk)
        return 0x55, password + bytes((len(chunk),)) + data
    return 0x50, password + first.address + first.data


def upload_catalog(
    session: DirectSession,
    password: bytes,
    records: list[EncodedPlu],
    *,
    verify: bool = True,
) -> CatalogUploadResult:
    """Execute prevalidated writes and stop on the first unsuccessful batch."""
    results: list[CatalogEntryResult] = []
    success = CatalogEntryStatus.VERIFIED if verify else CatalogEntryStatus.ACKNOWLEDGED
    for chunk in catalog_chunks(records):
        chunk_results = _upload_chunk(session, password, chunk, verify=verify)
        results.extend(chunk_results)
        if any(entry.status is not success for entry in chunk_results):
            results.extend(
                CatalogEntryResult(record.number, CatalogEntryStatus.NOT_SENT)
                for record in records[len(results) :]
            )
            break
    return CatalogUploadResult(tuple(results))


def _upload_chunk(
    session: DirectSession,
    password: bytes,
    chunk: tuple[EncodedPlu, ...],
    *,
    verify: bool,
) -> list[CatalogEntryResult]:
    operation = "upload_catalog"
    first = chunk[0]
    accepted = len(chunk)
    remaining: list[CatalogEntryResult] = []
    command, payload = chunk_request(chunk, password)
    try:
        session.exchange(
            operation,
            command,
            payload,
            reply_size=2 if first.extended else 0,
            error_sizes=(0, 2) if first.extended else (0,),
            modifying=True,
        )
    except OutcomeUnknownError as exc:
        return _mark(chunk, CatalogEntryStatus.UNKNOWN, exc)
    except TransportError as exc:
        return _mark(chunk, CatalogEntryStatus.NOT_SENT, exc)
    except CommandRejectedError as exc:
        return _mark(chunk, CatalogEntryStatus.REJECTED, exc)
    except DeviceError as exc:
        if not first.extended:
            return _mark(chunk, CatalogEntryStatus.REJECTED, exc)
        failed_at = next(
            (index for index, record in enumerate(chunk) if record.address == exc.data),
            None,
        )
        if failed_at is None:
            if exc.data in (b"", b"\0\0") and exc.code in BLOCK_REJECTION_CODES:
                return _mark(chunk, CatalogEntryStatus.REJECTED, exc)
            # An unrecognized error reply cannot establish which records were processed.
            return _mark(chunk, CatalogEntryStatus.UNKNOWN, exc)
        accepted = failed_at
        remaining.append(
            CatalogEntryResult(
                chunk[failed_at].number, CatalogEntryStatus.REJECTED, exc
            )
        )
        remaining.extend(_mark(chunk[failed_at + 1 :], CatalogEntryStatus.SKIPPED))
    accepted_records = chunk[:accepted]
    if verify:
        return verify_records(session, password, accepted_records) + remaining
    return _mark(accepted_records, CatalogEntryStatus.ACKNOWLEDGED) + remaining


def verify_records(
    session: DirectSession,
    password: bytes,
    records: list[EncodedPlu] | tuple[EncodedPlu, ...],
    *,
    unread_status: CatalogEntryStatus = CatalogEntryStatus.ACKNOWLEDGED,
) -> list[CatalogEntryResult]:
    results: list[CatalogEntryResult] = []
    for index, record in enumerate(records):
        try:
            observed = session.exchange(
                "verify_catalog",
                0x58 if record.extended else 0x51,
                password + record.address,
                reply_size=len(record.data),
            )
        except (TransportError, ProtocolError) as exc:
            results.extend(_mark(records[index:], unread_status, exc))
            break
        except DeviceError as exc:
            results.append(
                CatalogEntryResult(
                    record.number, CatalogEntryStatus.VERIFICATION_FAILED, exc
                )
            )
        else:
            results.append(_compare(record, observed))
    return results


def _compare(record: EncodedPlu, observed: bytes) -> CatalogEntryResult:
    decode = decode_extended if record.extended else decode_basic
    try:
        expected = decode(record.number, record.data)
        actual = decode(record.number, observed)
    except ProtocolError as exc:
        return CatalogEntryResult(
            record.number, CatalogEntryStatus.VERIFICATION_FAILED, exc
        )
    if expected != actual:
        return CatalogEntryResult(record.number, CatalogEntryStatus.VERIFICATION_FAILED)
    return CatalogEntryResult(record.number, CatalogEntryStatus.VERIFIED)


def _mark(
    records: Iterable[EncodedPlu],
    status: CatalogEntryStatus,
    error: ScaleError | None = None,
) -> list[CatalogEntryResult]:
    return [CatalogEntryResult(record.number, status, error) for record in records]
