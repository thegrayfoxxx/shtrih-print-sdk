"""Codecs for the basic and extended PLU payloads."""

from dataclasses import dataclass
from struct import Struct

from ._wire import decode_text as _decode_text
from ._wire import encode_text as _text
from ._wire import wire_integer as _integer
from .errors import ProtocolError
from .plu import BasicPlu, ExtendedPlu, PluDate

_COMMON = Struct("<I28s28s")
_BASIC = Struct("<IHHHHB4s")
_EXTENDED = Struct("<3sBHHHHB4sBBB")
BASIC_SIZE = _COMMON.size + _BASIC.size
EXTENDED_SIZE = _COMMON.size + _EXTENDED.size


@dataclass(frozen=True, slots=True)
class EncodedPlu:
    number: int
    extended: bool
    data: bytes

    @property
    def address(self) -> bytes:
        return encode_number(self.number)


def encode_number(number: int) -> bytes:
    return _integer("number", number, 0xFFFF, minimum=1).to_bytes(2, "little")


def encode_plu(plu: BasicPlu | ExtendedPlu) -> EncodedPlu:
    if not isinstance(plu, (BasicPlu, ExtendedPlu)):
        raise TypeError("expected BasicPlu or ExtendedPlu")
    encode_number(plu.number)
    common = _COMMON.pack(
        _integer("item_code", plu.item_code, 999999, minimum=1),
        _text("name", plu.name, 28),
        _text("second_name", plu.second_name, 28),
    )
    fields = (
        _integer("shelf_life_days", plu.shelf_life_days, 9999),
        _integer("tare_grams", plu.tare_grams, 0xFFFF),
        _integer("group_code_or_date", plu.group_code_or_date, 0xFFFF),
        _integer("message_number", plu.message_number, 0xFFFF),
    )
    price = _integer("price_minor", plu.price_minor, 999999)
    rostest = _text("rostest", plu.rostest, 4, "ascii")
    if isinstance(plu, BasicPlu):
        body = _BASIC.pack(
            price, *fields, _integer("image_number", plu.image_number, 2), rostest
        )
        return EncodedPlu(plu.number, False, common + body)

    label = _integer("label_format", plu.label_format, 15)
    barcode = _integer("barcode_format", plu.barcode_format, 14)
    image = _integer("image_mask", plu.image_mask, 15)
    prefix = _integer("prefix_type", plu.prefix_type, 4)
    if type(plu.piece_goods) is not bool:
        raise ValueError("piece_goods must be a bool")
    flags = (int(plu.piece_goods) << 7) | (prefix << 4) | image
    expiry = plu.expiry_date
    expiry_fields = (
        (expiry.day, expiry.month, expiry.year) if expiry is not None else (0, 0, 0)
    )
    body = _EXTENDED.pack(
        price.to_bytes(3, "little"),
        (barcode << 4) | label,
        *fields,
        flags,
        rostest,
        *expiry_fields,
    )
    return EncodedPlu(plu.number, True, common + body)


def decode_basic(number: int, payload: bytes) -> BasicPlu:
    try:
        code, name, second_name = _COMMON.unpack_from(payload)
        price, life, tare, group, message, image, rostest = _BASIC.unpack_from(
            payload, _COMMON.size
        )
        return BasicPlu(
            number=number,
            item_code=code,
            name=_decode_text(name),
            second_name=_decode_text(second_name),
            price_minor=price,
            shelf_life_days=life,
            tare_grams=tare,
            group_code_or_date=group,
            message_number=message,
            image_number=image,
            rostest=_decode_text(rostest, "ascii"),
        )
    except UnicodeDecodeError as exc:
        raise ProtocolError("read_plu: invalid text encoding in reply") from exc


def decode_extended(number: int, payload: bytes) -> ExtendedPlu:
    try:
        code, name, second_name = _COMMON.unpack_from(payload)
        (
            price,
            priority,
            life,
            tare,
            group,
            message,
            flags,
            rostest,
            day,
            month,
            year,
        ) = _EXTENDED.unpack_from(payload, _COMMON.size)
        expiry = (
            PluDate(day=day, month=month, year=year)
            if (day, month, year) != (0, 0, 0)
            else None
        )
        return ExtendedPlu(
            number=number,
            item_code=code,
            name=_decode_text(name),
            second_name=_decode_text(second_name),
            price_minor=int.from_bytes(price, "little"),
            shelf_life_days=life,
            tare_grams=tare,
            group_code_or_date=group,
            message_number=message,
            label_format=priority & 0x0F,
            barcode_format=priority >> 4,
            image_mask=flags & 0x0F,
            prefix_type=(flags >> 4) & 7,
            piece_goods=bool(flags & 0x80),
            rostest=_decode_text(rostest, "ascii"),
            expiry_date=expiry,
        )
    except ValueError as exc:
        raise ProtocolError(
            "read_extended_plu: invalid text or expiry date in reply"
        ) from exc
