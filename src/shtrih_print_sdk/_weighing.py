"""Shared display-reply decoding and boolean command validation."""

from struct import unpack

from .weighing import WeighingData

DISPLAY_WARNINGS = (152, 153)
DISPLAY_SIZE = 11


def decode_display(payload: bytes, result_code: int) -> WeighingData:
    amount, price, cost, goods_type = unpack("<hIIB", payload)
    return WeighingData(
        amount=amount,
        goods_type=goods_type,
        price_minor=price,
        cost_minor=None if result_code else cost,
        result_code=result_code,
    )


def boolean_byte(name: str, enabled: bool) -> int:
    if type(enabled) is not bool:
        raise ValueError(f"{name} must be a bool")
    return int(enabled)
