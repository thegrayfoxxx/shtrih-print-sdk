"""Printer results and reusable elements of a scale label."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum, IntFlag, StrEnum
from types import MappingProxyType


@dataclass(frozen=True, slots=True, kw_only=True)
class PrinterStatus:
    flags: int

    @property
    def paper_present(self) -> bool:
        return bool(self.flags & 0x01)

    @property
    def label_present(self) -> bool:
        return bool(self.flags & 0x02)

    @property
    def positioned(self) -> bool:
        return bool(self.flags & 0x04)

    @property
    def head_open(self) -> bool:
        return bool(self.flags & 0x08)


@dataclass(frozen=True, slots=True, kw_only=True)
class PrintResult:
    """Zero means success; nine means printed with an incomplete-print warning."""

    result_code: int

    @property
    def partial(self) -> bool:
        return self.result_code == 9


@dataclass(frozen=True, slots=True, kw_only=True)
class PrintedLabel(PrintResult):
    """Product-label data returned by the scale. Amount is grams or pieces."""

    cost_minor: int | None
    amount: int | None
    goods_type: int | None


class BarcodePrefixKind(IntEnum):
    WEIGHT = 0
    PIECE = 1
    TOTAL = 2


class PrintableField(IntFlag):
    """Fields that can be enabled by the scale's print settings."""

    DATE = 1 << 0
    TIME = 1 << 1
    LABEL_NUMBER = 1 << 2
    SCALE_NUMBER = 1 << 3
    TARE = 1 << 4
    SHELF_LIFE = 1 << 5
    PRICE_AND_COST = 1 << 6
    CURRENCY_SYMBOLS = 1 << 7


@dataclass(frozen=True, slots=True, kw_only=True)
class BarcodePrefixes:
    weight: int
    piece: int
    total: int


class LabelElement(StrEnum):
    GOODS_NAME = "goods_name"
    SHOP_NAME = "shop_name"
    DATE = "date"
    TIME = "time"
    SHELF_LIFE = "shelf_life"
    WEIGHT = "weight"
    TARE = "tare"
    PRICE = "price"
    LABEL_NUMBER = "label_number"
    SCALE_NUMBER = "scale_number"
    GROUP_CODE = "group_code"
    MESSAGE = "message"
    COST = "cost"
    BARCODE = "barcode"
    PACKED_TITLE = "packed_title"
    SHELF_LIFE_TITLE = "shelf_life_title"
    WEIGHT_TITLE = "weight_title"
    PRICE_TITLE = "price_title"
    COST_TITLE = "cost_title"
    IMAGE_1 = "image_1"
    IMAGE_2 = "image_2"
    FRAME_START = "frame_start"
    FRAME_END = "frame_end"
    PLU_NUMBER = "plu_number"
    ITEM_CODE = "item_code"
    SUMMATOR_COUNT = "summator_count"


@dataclass(frozen=True, slots=True, kw_only=True)
class LabelPosition:
    x_mm: int
    y_mm: int


@dataclass(frozen=True, slots=True, kw_only=True)
class LabelLayout:
    """Complete basic geometry for one format. Additional fields are separate."""

    format_number: int
    length_mm: int
    positions: Mapping[LabelElement, LabelPosition]
    barcode_height_mm: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "positions", MappingProxyType(dict(self.positions)))


class ExtraLabelElement(StrEnum):
    IMAGE_3 = "image_3"
    IMAGE_4 = "image_4"
    SHELF_LIFE_DAYS = "shelf_life_days"
    MANUFACTURE_DATE = "manufacture_date"
    GROSS_WEIGHT = "gross_weight"
    CALCULATED_NET_WEIGHT = "calculated_net_weight"
    CURRENCY_EQUIVALENT = "currency_equivalent"
    SHELF_LIFE_DAYS_TITLE = "shelf_life_days_title"
    MANUFACTURE_DATE_TITLE = "manufacture_date_title"
    GROSS_WEIGHT_TITLE = "gross_weight_title"
    TEXT_1 = "text_1"
    TEXT_2 = "text_2"
    TEXT_3 = "text_3"
    TEXT_4 = "text_4"
    TEXT_5 = "text_5"


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtraLabelLayout:
    """Complete additional geometry for one label format."""

    format_number: int
    positions: Mapping[ExtraLabelElement, LabelPosition]
    barcode_test_line: bool

    def __post_init__(self) -> None:
        object.__setattr__(self, "positions", MappingProxyType(dict(self.positions)))


@dataclass(frozen=True, slots=True, kw_only=True)
class LabelFonts:
    """Font numbers for every text element of one label format."""

    format_number: int
    fonts: Mapping[LabelElement | ExtraLabelElement, int]

    def __post_init__(self) -> None:
        object.__setattr__(self, "fonts", MappingProxyType(dict(self.fonts)))


@dataclass(frozen=True, slots=True, kw_only=True)
class LabelImageSize:
    width_mm: int
    height_mm: int
