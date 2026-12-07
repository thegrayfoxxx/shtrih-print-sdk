"""Public results of catalog uploads."""

from dataclasses import dataclass
from enum import StrEnum

from .errors import ScaleError


class CatalogEntryStatus(StrEnum):
    """Outcome for a PLU in an upload, including its read-back."""

    VERIFIED = "verified"
    ACKNOWLEDGED = "acknowledged"
    VERIFICATION_FAILED = "verification_failed"
    REJECTED = "rejected"
    UNKNOWN = "unknown"
    SKIPPED = "skipped"
    NOT_SENT = "not_sent"


@dataclass(frozen=True, slots=True)
class CatalogEntryResult:
    plu_number: int
    status: CatalogEntryStatus
    error: ScaleError | None = None


@dataclass(frozen=True, slots=True)
class CatalogUploadResult:
    """One result per input record, in input order."""

    entries: tuple[CatalogEntryResult, ...]

    @property
    def all_verified(self) -> bool:
        return all(
            entry.status is CatalogEntryStatus.VERIFIED for entry in self.entries
        )


@dataclass(frozen=True, slots=True)
class BroadcastCounts:
    """Device counters count commands (datagrams), not PLUs."""

    received: int
    succeeded: int


@dataclass(frozen=True, slots=True)
class BroadcastTargetResult:
    host: str
    catalog: CatalogUploadResult
    counts: BroadcastCounts | None = None
    enable_error: ScaleError | None = None
    finish_error: ScaleError | None = None


@dataclass(frozen=True, slots=True)
class BroadcastUploadResult:
    """Local send totals and independent evidence from every target."""

    planned_datagrams: int
    sent_datagrams: int
    targets: tuple[BroadcastTargetResult, ...]
    send_error: ScaleError | None = None

    @property
    def all_verified(self) -> bool:
        expected = BroadcastCounts(self.planned_datagrams, self.planned_datagrams)
        return (
            self.send_error is None
            and self.sent_datagrams == self.planned_datagrams
            and all(
                target.enable_error is None
                and target.finish_error is None
                and (self.planned_datagrams == 0 or target.counts == expected)
                and target.catalog.all_verified
                for target in self.targets
            )
        )
