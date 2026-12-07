"""Printer operations for the direct and official-driver backends."""

from collections.abc import Callable
from struct import pack, unpack
from typing import Any

from ._wire import (
    DirectSession,
    decode_text,
    driver_wire_data,
    encode_text,
    wire_integer,
)
from .errors import DeviceError, DriverError, ProtocolError
from .printing import (
    BarcodePrefixes,
    BarcodePrefixKind,
    ExtraLabelElement,
    ExtraLabelLayout,
    LabelElement,
    LabelFonts,
    LabelImageSize,
    LabelLayout,
    LabelPosition,
    PrintedLabel,
    PrinterStatus,
    PrintResult,
)

LAYOUT_SIZE = 54
EXTRA_LAYOUT_SIZE = 40
FONTS_SIZE = 39
LABEL_TEXT_SIZE = 30
SHOP_NAME_SIZE = 28
IMAGE_BLOCK_SIZE = 100
PRINTED_LABEL_SIZE = 7
_PARTIAL_PRINT = 9

FONT_ELEMENTS = (
    *(
        element
        for element in LabelElement
        if element
        not in {
            LabelElement.BARCODE,
            LabelElement.IMAGE_1,
            LabelElement.IMAGE_2,
            LabelElement.FRAME_START,
            LabelElement.FRAME_END,
        }
    ),
    *(
        element
        for element in ExtraLabelElement
        if element
        not in {
            ExtraLabelElement.IMAGE_3,
            ExtraLabelElement.IMAGE_4,
        }
    ),
)
_LENGTH_ELEMENTS = (
    LabelElement.DATE,
    LabelElement.TIME,
    LabelElement.SHELF_LIFE,
    LabelElement.WEIGHT,
    LabelElement.TARE,
    LabelElement.PRICE,
    LabelElement.LABEL_NUMBER,
    LabelElement.SCALE_NUMBER,
    LabelElement.GROUP_CODE,
    LabelElement.COST,
    LabelElement.PACKED_TITLE,
    LabelElement.SHELF_LIFE_TITLE,
    LabelElement.WEIGHT_TITLE,
    LabelElement.PRICE_TITLE,
    LabelElement.COST_TITLE,
    LabelElement.PLU_NUMBER,
    LabelElement.ITEM_CODE,
    LabelElement.SUMMATOR_COUNT,
    ExtraLabelElement.SHELF_LIFE_DAYS,
    ExtraLabelElement.MANUFACTURE_DATE,
    ExtraLabelElement.GROSS_WEIGHT,
    ExtraLabelElement.CALCULATED_NET_WEIGHT,
    ExtraLabelElement.CURRENCY_EQUIVALENT,
    ExtraLabelElement.SHELF_LIFE_DAYS_TITLE,
    ExtraLabelElement.MANUFACTURE_DATE_TITLE,
    ExtraLabelElement.GROSS_WEIGHT_TITLE,
)


def _decode_field_lengths(data: bytes) -> dict[LabelElement | ExtraLabelElement, int]:
    return dict(zip(_LENGTH_ELEMENTS, data[: len(_LENGTH_ELEMENTS)], strict=True))


def _position_bytes(position: LabelPosition) -> bytes:
    return bytes(
        (
            wire_integer("x_mm", position.x_mm, 255),
            wire_integer("y_mm", position.y_mm, 255),
        )
    )


def _encode_extra_layout(layout: ExtraLabelLayout) -> bytes:
    wire_integer("format_number", layout.format_number, 14, minimum=10)
    if set(layout.positions) != set(ExtraLabelElement):
        raise ValueError("the label layout must include every additional element")
    if not isinstance(layout.barcode_test_line, bool):
        raise TypeError("barcode_test_line must be a bool")
    positions = b"".join(
        _position_bytes(layout.positions[element]) for element in ExtraLabelElement
    )
    return (positions + bytes((layout.barcode_test_line,))).ljust(
        EXTRA_LAYOUT_SIZE, b"\0"
    )


def _decode_extra_layout(number: int, data: bytes) -> ExtraLabelLayout:
    return ExtraLabelLayout(
        format_number=number,
        positions={
            element: LabelPosition(x_mm=data[2 * index], y_mm=data[2 * index + 1])
            for index, element in enumerate(ExtraLabelElement)
        },
        barcode_test_line=bool(data[30]),
    )


def _encode_fonts(fonts: LabelFonts) -> bytes:
    wire_integer("format_number", fonts.format_number, 14, minimum=10)
    if set(fonts.fonts) != set(FONT_ELEMENTS):
        raise ValueError("fonts must include every text element")
    return bytes(
        wire_integer(element.value, fonts.fonts[element], 6)
        for element in FONT_ELEMENTS
    ) + bytes(5)


def _decode_fonts(number: int, data: bytes) -> LabelFonts:
    return LabelFonts(
        format_number=number,
        fonts=dict(zip(FONT_ELEMENTS, data[: len(FONT_ELEMENTS)], strict=True)),
    )


def _image_blocks(size: LabelImageSize, pixels: bytes) -> tuple[bytes, ...]:
    width = wire_integer("width_mm", size.width_mm, 54, minimum=1)
    height = wire_integer("height_mm", size.height_mm, 120, minimum=1)
    expected_bytes = width * height * 8
    if expected_bytes > 400:
        raise ValueError("label images must fit in 400 bytes (50 mm²)")
    if not isinstance(pixels, bytes):
        raise TypeError("pixels must be bytes")
    if len(pixels) != expected_bytes:
        raise ValueError(f"pixel data must contain exactly {expected_bytes} bytes")
    return tuple(
        pixels[offset : offset + IMAGE_BLOCK_SIZE].ljust(IMAGE_BLOCK_SIZE, b"\0")
        for offset in range(0, expected_bytes, IMAGE_BLOCK_SIZE)
    )


def _encode_layout(layout: LabelLayout) -> bytes:
    wire_integer("format_number", layout.format_number, 14, minimum=10)
    if set(layout.positions) != set(LabelElement):
        raise ValueError("the label layout must include every basic element")
    data = bytearray((wire_integer("length_mm", layout.length_mm, 120),))
    for element in LabelElement:
        data.extend(_position_bytes(layout.positions[element]))
        if element is LabelElement.BARCODE:
            data.append(
                wire_integer("barcode_height_mm", layout.barcode_height_mm, 120)
            )
    return bytes(data)


def _decode_layout(number: int, data: bytes) -> LabelLayout:
    if len(data) != LAYOUT_SIZE:
        raise ProtocolError("read_label_layout: invalid geometry length")
    positions = {}
    offset = 1
    barcode_height = 0
    for element in LabelElement:
        positions[element] = LabelPosition(x_mm=data[offset], y_mm=data[offset + 1])
        offset += 2
        if element is LabelElement.BARCODE:
            barcode_height = data[offset]
            offset += 1
    return LabelLayout(
        format_number=number,
        length_mm=data[0],
        positions=positions,
        barcode_height_mm=barcode_height,
    )


def _printed_label(code: int, data: bytes | None) -> PrintedLabel:
    if data:
        cost, amount, goods_type = unpack("<IhB", data)
        return PrintedLabel(
            result_code=code, cost_minor=cost, amount=amount, goods_type=goods_type
        )
    return PrintedLabel(result_code=code, cost_minor=None, amount=None, goods_type=None)


class DirectPrinter:
    def __init__(self, session: DirectSession, admin: bytes, special: bytes) -> None:
        self._session = session
        self._admin = admin
        self._special = special

    def read_printer_status(self) -> PrinterStatus:
        return PrinterStatus(flags=self._get_byte("read_printer_status", 0x4A))

    def set_print_mode(self, mode: int) -> None:
        self._set("set_print_mode", 0x27, bytes((wire_integer("mode", mode, 2),)))

    def set_autoprint_threshold(self, grams: int) -> None:
        self._set(
            "set_autoprint_threshold",
            0x28,
            pack("<H", wire_integer("grams", grams, 65535)),
        )

    def set_date_format(self, number: int) -> None:
        self._set("set_date_format", 0x24, bytes((wire_integer("number", number, 2),)))

    def set_time_format(self, number: int) -> None:
        self._set("set_time_format", 0x23, bytes((wire_integer("number", number, 1),)))

    def read_print_stock(self) -> int:
        return self._get_byte("read_print_stock", 0x7A)

    def set_print_stock(self, mode: int) -> None:
        self._set("set_print_stock", 0x7B, bytes((wire_integer("mode", mode, 1),)))

    def read_label_sensor_mode(self) -> int:
        return self._get_byte("read_label_sensor_mode", 0x7C)

    def set_label_sensor_mode(self, mode: int) -> None:
        self._set(
            "set_label_sensor_mode", 0x7D, bytes((wire_integer("mode", mode, 2),))
        )

    def read_printable_fields(self) -> int:
        return self._get_byte("read_printable_fields", 0x7E)

    def set_printable_fields(self, mask: int) -> None:
        self._set(
            "set_printable_fields", 0x7F, bytes((wire_integer("mask", mask, 255),))
        )

    def read_shop_name_line(self, number: int) -> str:
        return decode_text(
            self._get_indexed("read_shop_name_line", 0x94, number, SHOP_NAME_SIZE, 1, 2)
        )

    def write_shop_name_line(self, number: int, text: str) -> None:
        number = wire_integer("number", number, 2, minimum=1)
        data = encode_text("text", text, SHOP_NAME_SIZE)
        self._set(
            "write_shop_name_line",
            0x95,
            bytes((number,)) + data.ljust(SHOP_NAME_SIZE, b"\0"),
        )

    def feed_label(self) -> None:
        self._set("feed_label", 0x40)

    def print_label(self) -> PrintedLabel:
        try:
            data = self._session.exchange(
                "print_label",
                0x41,
                self._special,
                reply_size=PRINTED_LABEL_SIZE,
                error_sizes=(0, PRINTED_LABEL_SIZE),
                modifying=True,
            )
        except DeviceError as exc:
            if exc.code != _PARTIAL_PRINT:
                raise
            return _printed_label(exc.code, exc.data)
        return _printed_label(0, data)

    def print_total_label(self) -> PrintResult:
        return self._print("print_total_label", 0x42)

    def print_test_label(self) -> PrintResult:
        return self._print("print_test_label", 0x44)

    def print_sales_report(self, number: int) -> PrintResult:
        payload = pack("<H", wire_integer("number", number, 65535))
        return self._print("print_sales_report", 0x45, payload)

    def _print(self, operation: str, command: int, payload: bytes = b"") -> PrintResult:
        try:
            self._set(operation, command, payload)
        except DeviceError as exc:
            if exc.code != _PARTIAL_PRINT:
                raise
            return PrintResult(result_code=exc.code)
        return PrintResult(result_code=0)

    def read_label_format(self) -> int:
        return self._get_byte("read_label_format", 0x70)

    def set_label_format(self, number: int) -> None:
        self._set(
            "set_label_format", 0x71, bytes((wire_integer("number", number, 14),))
        )

    def read_label_layout(self, number: int) -> LabelLayout:
        payload = bytes((wire_integer("number", number, 14),))
        data = self._session.exchange(
            "read_label_layout", 0xA0, self._admin + payload, reply_size=LAYOUT_SIZE
        )
        return _decode_layout(number, data)

    def write_label_layout(self, layout: LabelLayout) -> None:
        data = _encode_layout(layout)
        self._set("write_label_layout", 0xA1, bytes((layout.format_number,)) + data)

    def read_extra_label_layout(self, number: int) -> ExtraLabelLayout:
        data = self._get_indexed(
            "read_extra_label_layout", 0xA2, number, EXTRA_LAYOUT_SIZE, 0, 14
        )
        return _decode_extra_layout(number, data)

    def write_extra_label_layout(self, layout: ExtraLabelLayout) -> None:
        data = _encode_extra_layout(layout)
        self._set(
            "write_extra_label_layout", 0xA3, bytes((layout.format_number,)) + data
        )

    def read_label_fonts(self, number: int) -> LabelFonts:
        data = self._get_indexed("read_label_fonts", 0xA4, number, FONTS_SIZE, 0, 14)
        return _decode_fonts(number, data)

    def write_label_fonts(self, fonts: LabelFonts) -> None:
        data = _encode_fonts(fonts)
        self._set("write_label_fonts", 0xA5, bytes((fonts.format_number,)) + data)

    def read_available_label_fonts(self) -> frozenset[int]:
        mask = self._get_number("read_available_label_fonts", 0xA6, 2)
        return frozenset(font for font in range(7) if mask & (1 << font))

    def read_label_field_lengths(self) -> dict[LabelElement | ExtraLabelElement, int]:
        data = self._session.exchange(
            "read_label_field_lengths", 0xA7, self._admin, reply_size=31
        )
        return _decode_field_lengths(data)

    def read_label_text(self, number: int) -> str:
        return decode_text(
            self._get_indexed("read_label_text", 0x99, number, LABEL_TEXT_SIZE, 1, 5)
        )

    def write_label_text(self, number: int, text: str) -> None:
        number = wire_integer("number", number, 5, minimum=1)
        data = encode_text("text", text, LABEL_TEXT_SIZE)
        self._set(
            "write_label_text",
            0x9A,
            bytes((number,)) + data.ljust(LABEL_TEXT_SIZE, b"\0"),
        )

    def read_label_image_size(self, number: int) -> LabelImageSize:
        width, height = self._get_indexed(
            "read_label_image_size", 0xC5, number, 2, 1, 4
        )
        return LabelImageSize(width_mm=width, height_mm=height)

    def read_label_image_position(self, number: int) -> LabelPosition:
        x, y = self._get_indexed("read_label_image_position", 0xC4, number, 2, 1, 4)
        return LabelPosition(x_mm=x, y_mm=y)

    def write_label_image_position(self, number: int, position: LabelPosition) -> None:
        number = wire_integer("number", number, 4, minimum=1)
        self._set(
            "write_label_image_position",
            0xC3,
            bytes((number,)) + _position_bytes(position),
        )

    def upload_label_image(
        self, number: int, size: LabelImageSize, pixels: bytes
    ) -> None:
        number = wire_integer("number", number, 4, minimum=1)
        for block, data in enumerate(_image_blocks(size, pixels), start=1):
            header = bytes((size.width_mm, size.height_mm, number, block))
            self._set("upload_label_image", 0xC0, header + data)

    def read_barcode_format(self) -> int:
        return self._get_byte("read_barcode_format", 0x74)

    def set_barcode_format(self, number: int) -> None:
        self._set(
            "set_barcode_format", 0x75, bytes((wire_integer("number", number, 14),))
        )

    def read_barcode_prefix_type(self) -> int:
        return self._get_byte("read_barcode_prefix_type", 0x72)

    def set_barcode_prefix_type(self, number: int) -> None:
        self._set(
            "set_barcode_prefix_type", 0x73, bytes((wire_integer("number", number, 3),))
        )

    def read_barcode_prefixes(self) -> BarcodePrefixes:
        weight, piece, total = self._session.exchange(
            "read_barcode_prefixes", 0x76, self._admin, reply_size=3
        )
        return BarcodePrefixes(weight=weight, piece=piece, total=total)

    def set_barcode_prefix(self, kind: BarcodePrefixKind, value: int) -> None:
        if not isinstance(kind, BarcodePrefixKind):
            raise TypeError("kind must be a BarcodePrefixKind")
        self._set(
            "set_barcode_prefix", 0x77, bytes((kind, wire_integer("value", value, 99)))
        )

    def read_gs1_prefix(self) -> int:
        return self._get_number("read_gs1_prefix", 0x6E, 2)

    def set_gs1_prefix(self, value: int) -> None:
        self._set("set_gs1_prefix", 0x6F, pack("<H", wire_integer("value", value, 999)))

    def read_gs1_company(self) -> int:
        return self._get_number("read_gs1_company", 0x6C, 4)

    def set_gs1_company(self, value: int) -> None:
        self._set(
            "set_gs1_company", 0x6D, pack("<I", wire_integer("value", value, 9999999))
        )

    def read_ean5_mode(self) -> int:
        return self._get_byte("read_ean5_mode", 0x3C)

    def set_ean5_mode(self, value: int) -> None:
        self._set("set_ean5_mode", 0x3D, bytes((wire_integer("value", value, 2),)))

    def _get_byte(self, operation: str, command: int) -> int:
        return self._get_number(operation, command, 1)

    def _get_number(self, operation: str, command: int, size: int) -> int:
        data = self._session.exchange(operation, command, self._admin, reply_size=size)
        return int.from_bytes(data, "little")

    def _get_indexed(
        self,
        operation: str,
        command: int,
        number: int,
        size: int,
        minimum: int,
        maximum: int,
    ) -> bytes:
        index = bytes((wire_integer("number", number, maximum, minimum=minimum),))
        return self._session.exchange(
            operation, command, self._admin + index, reply_size=size
        )

    def _set(self, operation: str, command: int, payload: bytes = b"") -> None:
        self._session.exchange(
            operation, command, self._admin + payload, reply_size=0, modifying=True
        )


DRIVER_PRINT_OPERATIONS = frozenset(
    {
        "print_label",
        "print_total_label",
        "print_test_label",
        "print_sales_report",
    }
)


class DriverPrinter:
    def __init__(self, call: Callable[..., tuple[int, dict[str, Any]]]) -> None:
        self._call = call

    def read_printer_status(self) -> PrinterStatus:
        return PrinterStatus(flags=self._get_int("read_printer_status", "PrinterMode"))

    def set_print_mode(self, mode: int) -> None:
        self._call(
            "set_print_mode", modifying=True, value=wire_integer("mode", mode, 2)
        )

    def set_autoprint_threshold(self, grams: int) -> None:
        self._call(
            "set_autoprint_threshold",
            modifying=True,
            value=wire_integer("grams", grams, 65535),
        )

    def set_date_format(self, number: int) -> None:
        self._call(
            "set_date_format", modifying=True, value=wire_integer("number", number, 2)
        )

    def set_time_format(self, number: int) -> None:
        self._call(
            "set_time_format", modifying=True, value=wire_integer("number", number, 1)
        )

    def read_print_stock(self) -> int:
        _, values = self._call("read_print_stock")
        value = values.get("PrintContinuousRibbonON")
        if not isinstance(value, bool):
            raise DriverError(
                "read_print_stock: driver omitted the continuous-ribbon flag"
            )
        return int(value)

    def set_print_stock(self, mode: int) -> None:
        self._call(
            "set_print_stock", modifying=True, value=wire_integer("mode", mode, 1)
        )

    def read_label_sensor_mode(self) -> int:
        return self._get_int("read_label_sensor_mode", "ControlLabelProp")

    def set_label_sensor_mode(self, mode: int) -> None:
        self._call(
            "set_label_sensor_mode", modifying=True, value=wire_integer("mode", mode, 2)
        )

    def read_printable_fields(self) -> int:
        return self._get_int("read_printable_fields", "PrintableFields")

    def set_printable_fields(self, mask: int) -> None:
        self._call(
            "set_printable_fields",
            modifying=True,
            value=wire_integer("mask", mask, 255),
        )

    def read_shop_name_line(self, number: int) -> str:
        wire_integer("number", number, 2, minimum=1)
        return decode_text(
            self._read_output(
                "read_shop_name_line", 0x94, SHOP_NAME_SIZE, number=number
            )
        )

    def write_shop_name_line(self, number: int, text: str) -> None:
        wire_integer("number", number, 2, minimum=1)
        data = encode_text("text", text, SHOP_NAME_SIZE)
        self._call(
            "write_shop_name_line", modifying=True, number=number, data=list(data)
        )

    def feed_label(self) -> None:
        self._call("feed_label", modifying=True)

    def print_label(self) -> PrintedLabel:
        code, values = self._call("print_label", modifying=True)
        data = driver_wire_data(values.get("Output"), 0x41, code, PRINTED_LABEL_SIZE)
        return _printed_label(code, data)

    def print_total_label(self) -> PrintResult:
        code, _ = self._call("print_total_label", modifying=True)
        return PrintResult(result_code=code)

    def print_test_label(self) -> PrintResult:
        code, _ = self._call("print_test_label", modifying=True)
        return PrintResult(result_code=code)

    def print_sales_report(self, number: int) -> PrintResult:
        code, _ = self._call(
            "print_sales_report",
            modifying=True,
            number=wire_integer("number", number, 65535),
        )
        return PrintResult(result_code=code)

    def read_label_format(self) -> int:
        return self._get_int("read_label_format", "LabelFormat")

    def set_label_format(self, number: int) -> None:
        self._call(
            "set_label_format",
            modifying=True,
            number=wire_integer("number", number, 14),
        )

    def read_label_layout(self, number: int) -> LabelLayout:
        wire_integer("number", number, 14)
        data = self._read_output("read_label_layout", 0xA0, LAYOUT_SIZE, number=number)
        return _decode_layout(number, data)

    def write_label_layout(self, layout: LabelLayout) -> None:
        data = _encode_layout(layout)
        # DrvLP encodes the third barcode byte as BCYPos + BCHeight - 1.
        height = (
            layout.barcode_height_mm - layout.positions[LabelElement.BARCODE].y_mm + 1
        )
        if height < 0:
            raise ValueError(
                "this barcode height and Y position cannot be encoded exactly by DrvLP"
            )
        self._call(
            "write_label_layout",
            modifying=True,
            number=layout.format_number,
            layout=list(data),
            barcode_height=height,
        )
        if self.read_label_layout(layout.format_number) != layout:
            raise DriverError(
                "write_label_layout: device geometry differs after acknowledged write"
            )

    def read_extra_label_layout(self, number: int) -> ExtraLabelLayout:
        wire_integer("number", number, 14)
        data = self._read_output(
            "read_extra_label_layout", 0xA2, EXTRA_LAYOUT_SIZE, number=number
        )
        return _decode_extra_layout(number, data)

    def write_extra_label_layout(self, layout: ExtraLabelLayout) -> None:
        data = _encode_extra_layout(layout)
        self._call(
            "write_extra_label_layout",
            modifying=True,
            number=layout.format_number,
            data=list(data),
        )

    def read_label_fonts(self, number: int) -> LabelFonts:
        wire_integer("number", number, 14)
        data = self._read_output("read_label_fonts", 0xA4, FONTS_SIZE, number=number)
        return _decode_fonts(number, data)

    def write_label_fonts(self, fonts: LabelFonts) -> None:
        data = _encode_fonts(fonts)
        self._call(
            "write_label_fonts",
            modifying=True,
            number=fonts.format_number,
            data=list(data),
        )

    def read_available_label_fonts(self) -> frozenset[int]:
        mask = self._get_int("read_available_label_fonts", "AvaibleFontsProp")
        return frozenset(font for font in range(7) if mask & (1 << font))

    def read_label_field_lengths(self) -> dict[LabelElement | ExtraLabelElement, int]:
        return _decode_field_lengths(
            self._read_output("read_label_field_lengths", 0xA7, 31)
        )

    def read_label_text(self, number: int) -> str:
        wire_integer("number", number, 5, minimum=1)
        data = self._read_output(
            "read_label_text", 0x99, LABEL_TEXT_SIZE, number=number
        )
        return decode_text(data)

    def write_label_text(self, number: int, text: str) -> None:
        wire_integer("number", number, 5, minimum=1)
        data = encode_text("text", text, LABEL_TEXT_SIZE)
        self._call("write_label_text", modifying=True, number=number, data=list(data))

    def read_label_image_size(self, number: int) -> LabelImageSize:
        wire_integer("number", number, 4, minimum=1)
        width, height = self._read_output(
            "read_label_image_size", 0xC5, 2, number=number
        )
        return LabelImageSize(width_mm=width, height_mm=height)

    def read_label_image_position(self, number: int) -> LabelPosition:
        wire_integer("number", number, 4, minimum=1)
        x, y = self._read_output("read_label_image_position", 0xC4, 2, number=number)
        return LabelPosition(x_mm=x, y_mm=y)

    def write_label_image_position(self, number: int, position: LabelPosition) -> None:
        wire_integer("number", number, 4, minimum=1)
        self._call(
            "write_label_image_position",
            modifying=True,
            number=number,
            data=list(_position_bytes(position)),
        )

    def upload_label_image(
        self, number: int, size: LabelImageSize, pixels: bytes
    ) -> None:
        wire_integer("number", number, 4, minimum=1)
        blocks = _image_blocks(size, pixels)
        _, values = self._call(
            "prepare_label_image", blocks=[list(data) for data in blocks]
        )
        texts = values.get("blocks")
        if (
            not isinstance(texts, list)
            or len(texts) != len(blocks)
            or any(
                not isinstance(text, str) or len(text) != IMAGE_BLOCK_SIZE
                for text in texts
            )
        ):
            raise DriverError("upload_label_image: invalid prepared image blocks")
        for block, text in enumerate(texts, start=1):
            self._call(
                "upload_label_image",
                modifying=True,
                number=number,
                block=block,
                width=size.width_mm,
                height=size.height_mm,
                text=text,
            )

    def _read_output(
        self, operation: str, command: int, size: int, **fields: int
    ) -> bytes:
        code, values = self._call(operation, **fields)
        data = driver_wire_data(values.get("Output"), command, code, size)
        if data is None:
            raise DriverError(
                f"{operation}: driver omitted a valid {command:02X}h reply"
            )
        return data

    def read_barcode_format(self) -> int:
        return self._get_int("read_barcode_format", "BCFormat")

    def set_barcode_format(self, number: int) -> None:
        self._call(
            "set_barcode_format",
            modifying=True,
            number=wire_integer("number", number, 14),
        )

    def read_barcode_prefix_type(self) -> int:
        return self._get_int("read_barcode_prefix_type", "PrefixBCType")

    def set_barcode_prefix_type(self, number: int) -> None:
        self._call(
            "set_barcode_prefix_type",
            modifying=True,
            number=wire_integer("number", number, 3),
        )

    def read_barcode_prefixes(self) -> BarcodePrefixes:
        _, values = self._call("read_barcode_prefixes")
        return BarcodePrefixes(
            weight=values["PrefixBCWeightGoods"],
            piece=values["PrefixBCPieceGoods"],
            total=values["PrefixBCTotalLabel"],
        )

    def set_barcode_prefix(self, kind: BarcodePrefixKind, value: int) -> None:
        if not isinstance(kind, BarcodePrefixKind):
            raise TypeError("kind must be a BarcodePrefixKind")
        self._call(
            "set_barcode_prefix",
            modifying=True,
            kind=int(kind),
            value=wire_integer("value", value, 99),
        )

    def read_gs1_prefix(self) -> int:
        return self._get_int("read_gs1_prefix", "GS1BCPrefix")

    def set_gs1_prefix(self, value: int) -> None:
        self._call(
            "set_gs1_prefix", modifying=True, value=wire_integer("value", value, 999)
        )

    def read_gs1_company(self) -> int:
        return self._get_int("read_gs1_company", "GS1PlantNumber")

    def set_gs1_company(self, value: int) -> None:
        self._call(
            "set_gs1_company",
            modifying=True,
            value=wire_integer("value", value, 9999999),
        )

    def read_ean5_mode(self) -> int:
        return self._get_int("read_ean5_mode", "UseEAN5Prop")

    def set_ean5_mode(self, value: int) -> None:
        self._call(
            "set_ean5_mode", modifying=True, value=wire_integer("value", value, 2)
        )

    def _get_int(self, operation: str, property_name: str) -> int:
        _, values = self._call(operation)
        value = values.get(property_name)
        if type(value) is not int:
            raise DriverError(f"{operation}: driver omitted {property_name}")
        return value
