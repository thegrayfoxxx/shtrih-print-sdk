"""Codecs for identification and status replies."""

from math import isfinite
from struct import unpack_from

from .errors import ProtocolError
from .status import DeviceIdentification, ScaleStatus

STATUS_SIZE = 72


def decode_identification(payload: bytes) -> DeviceIdentification:
    if len(payload) < 6:
        raise ProtocolError("identify: missing identification fields")
    device_type, subtype, major, minor, model, language = payload[:6]
    return DeviceIdentification(
        device_type=device_type,
        device_subtype=subtype,
        protocol_major=major,
        protocol_minor=minor,
        model=model,
        language=language,
        raw_name=payload[6:],
    )


def decode_status(
    payload: bytes, result_code: int, *, float_exchange_rate: bool = False
) -> ScaleStatus:
    try:
        firmware = ".".join(payload[:2].decode("ascii"))
    except UnicodeDecodeError as exc:
        raise ProtocolError("read_status: invalid firmware version in reply") from exc
    amount, tare, price, cost, selected_plu = unpack_from("<hhIIH", payload, 38)
    rate, equivalent, accumulated_cost, accumulated_amount = unpack_from(
        "<IIIH", payload, 54
    )
    if float_exchange_rate:
        (raw_rate,) = unpack_from("<f", payload, 54)
        places = payload[30]
        if not isfinite(raw_rate) or raw_rate < 0 or places not in (0, 1, 2):
            raise ProtocolError("read_status: invalid floating-point exchange rate")
        rate = round(raw_rate * 10**places)
        if rate > 999999:
            raise ProtocolError(
                "read_status: exchange rate exceeds the supported range"
            )
    clock_valid = result_code != 165
    catalog_valid = result_code != 168
    return ScaleStatus(
        result_code=result_code,
        firmware_version=firmware,
        hardware_variant=int.from_bytes(payload[2:4], "little"),
        firmware_date=(payload[4], payload[5], payload[6]),
        plu_capacity=int.from_bytes(payload[7:9], "little") if catalog_valid else None,
        message_capacity=int.from_bytes(payload[9:11], "little")
        if catalog_valid
        else None,
        lines_per_message=payload[11] if catalog_valid else None,
        maximum_kg=payload[12],
        division_flags=payload[13],
        scale_number=payload[14],
        label_number=int.from_bytes(payload[15:17], "little"),
        mode_flags=int.from_bytes(payload[17:19], "little"),
        submode_flags=payload[19],
        keyboard_flags=payload[20],
        current_date=(payload[21], payload[22], payload[23]) if clock_valid else None,
        current_time=(payload[24], payload[25], payload[26]) if clock_valid else None,
        date_format=payload[27],
        time_format=payload[28],
        decimal_places=payload[30],
        prepack_enabled=bool(payload[31]),
        sound_enabled=bool(payload[32]),
        print_mode=payload[33],
        autoprint_threshold_grams=int.from_bytes(payload[34:36], "little"),
        printer_flags=payload[36],
        weighing_flags=payload[37],
        amount=amount,
        tare_grams=tare,
        price_minor=price,
        cost_minor=cost,
        selected_plu=selected_plu,
        goods_type=payload[52],
        currency_enabled=bool(payload[53]),
        exchange_rate_units=rate,
        currency_equivalent_minor=equivalent,
        accumulated_cost_minor=accumulated_cost,
        accumulated_amount=accumulated_amount,
        purchase_count=payload[68],
        ethernet_collisions=payload[69],
        ethernet_late_collisions=payload[70],
        display_type=payload[71],
    )
