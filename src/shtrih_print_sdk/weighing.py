"""Typed weighing data and sales counters."""

from dataclasses import dataclass
from enum import IntEnum


class GoodsType(IntEnum):
    WEIGHT = 0
    PIECE = 1


@dataclass(frozen=True, slots=True, kw_only=True)
class _GoodsAmount:
    amount: int
    goods_type: int

    @property
    def weight_grams(self) -> int | None:
        return self.amount if self.goods_type == GoodsType.WEIGHT else None

    @property
    def quantity(self) -> int | None:
        return self.amount if self.goods_type == GoodsType.PIECE else None


@dataclass(frozen=True, slots=True, kw_only=True)
class WeighingData(_GoodsAmount):
    """Display data; an unfixed weight (152) or overflow (153) invalidates cost."""

    price_minor: int
    cost_minor: int | None
    result_code: int


@dataclass(frozen=True, slots=True, kw_only=True)
class WeighingState(_GoodsAmount):
    tare_grams: int
    flags: int

    @property
    def weight_fixed(self) -> bool:
        return bool(self.flags & 0x01)

    @property
    def weight_stable(self) -> bool:
        return bool(self.flags & 0x10)


@dataclass(frozen=True, slots=True, kw_only=True)
class Summator:
    """Current purchase accumulator. Amount is grams or pieces in prepacking."""

    total_minor: int
    amount: int
    operations: int


@dataclass(frozen=True, slots=True, kw_only=True)
class PluSalesTotals:
    """Sales for one PLU. Amount is in grams or pieces; the reply omits type."""

    plu_number: int
    total_minor: int
    amount: int
    sales_count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class SalesTotals:
    unlisted_weight_minor: int
    unlisted_piece_minor: int
    catalog_minor: int
