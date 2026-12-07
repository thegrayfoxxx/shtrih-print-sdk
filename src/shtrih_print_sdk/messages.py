"""Public models for message lines and their upload results."""

from dataclasses import dataclass

from .catalog import CatalogEntryStatus
from .errors import ScaleError


@dataclass(frozen=True, slots=True, kw_only=True)
class MessageLine:
    """A single addressable line, up to 50 bytes in CP1251."""

    message_number: int
    line_number: int
    text: str


@dataclass(frozen=True, slots=True)
class MessageLineResult:
    message_number: int
    line_number: int
    status: CatalogEntryStatus
    error: ScaleError | None = None


@dataclass(frozen=True, slots=True)
class MessageUploadResult:
    """One result per input line, in input order."""

    entries: tuple[MessageLineResult, ...]

    @property
    def all_verified(self) -> bool:
        return all(
            entry.status is CatalogEntryStatus.VERIFIED for entry in self.entries
        )
