"""Typed catalog records for basic and extended PLUs."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True, kw_only=True)
class PluDate:
    """A protocol date with a two-digit year, without an implied century."""

    day: int
    month: int
    year: int

    def __post_init__(self) -> None:
        if not 0 <= self.year <= 99:
            raise ValueError("PLU date year must be between 0 and 99")
        date(2000 + self.year, self.month, self.day)

    @property
    def packed(self) -> int:
        """Return the packed manufacture date for a PLU's group/date field."""
        return (self.day << 11) | (self.month << 7) | self.year

    @classmethod
    def from_packed(cls, value: int) -> "PluDate | None":
        if not 0 <= value <= 0xFFFF:
            raise ValueError("packed PLU date must fit in 16 bits")
        if value == 0:
            return None
        return cls(day=value >> 11, month=(value >> 7) & 0x0F, year=value & 0x7F)


@dataclass(frozen=True, slots=True, kw_only=True)
class _PluFields:
    number: int
    item_code: int
    name: str
    price_minor: int
    second_name: str = ""
    shelf_life_days: int = 0
    tare_grams: int = 0
    group_code_or_date: int = 0
    message_number: int = 0
    rostest: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class BasicPlu(_PluFields):
    """Basic PLU; price is in the device's minimal monetary units."""

    image_number: int = 0


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtendedPlu(_PluFields):
    """Extended PLU with label priorities, item type, and an optional expiry date.

    The scale's group-code setting determines whether ``group_code_or_date``
    contains a group code or a packed manufacture date.
    """

    label_format: int = 0
    barcode_format: int = 0
    image_mask: int = 0
    prefix_type: int = 0
    piece_goods: bool = False
    expiry_date: PluDate | None = None
