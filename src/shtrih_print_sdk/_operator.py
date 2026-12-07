"""Keyboard, display-text, and currency-symbol operations for both backends."""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import KEEP, IntEnum, IntFlag
from struct import pack, unpack
from typing import Any

from ._weighing import boolean_byte
from ._wire import (
    DirectSession,
    decode_text,
    driver_wire_data,
    encode_text,
    wire_integer,
)
from .errors import DriverError

LABEL_HEADER_SIZE = 28
ADVERTISEMENT_SIZE = 22
URGENT_MESSAGE_SIZE = 22
DISPLAY_CURRENCY_SYMBOL_SIZE = 7
PRINT_CURRENCY_SYMBOL_SIZE = 48


class HotkeyFunction(IntEnum):
    """Function codes from Appendix 7 of the protocol and Appendix 6 of DrvLP."""

    SET_PRICE = 0
    SELECT_PLU = 1
    SET_PREPACK = 2
    SET_PRINT_MODE = 3
    SET_PRINT_OFFSET = 4
    SET_PRINT_CONTRAST = 5
    SET_CONTINUOUS_RIBBON = 6
    SET_LABEL_FORMAT = 7
    SET_PRINT_ON_ADD = 8
    SET_PRINT_TYPE = 9
    SET_LABEL_SENSOR = 10
    SET_RESET_AFTER_PRINT = 11
    NONE = 12
    SELECT_BY_ITEM_CODE = 13
    SET_CURRENCY_EQUIVALENT = 14
    ENTER_TIME = 15
    ENTER_DATE = 16
    ENTER_AUTOPRINT_THRESHOLD = 17
    ENTER_CURRENCY_COURSE = 18
    ENTER_CUSTOM_BARCODE = 19
    ENTER_MANUFACTURE_DATE = 20
    ENTER_PLU_NUMBER = 21
    ENTER_ITEM_CODE = 22
    SET_PRINT_ON_SELECT = 23
    ENTER_FIXED_WEIGHT = 24
    ENTER_EXPIRY_DATE = 25
    ENTER_SALE_DATE = 26
    UNPROGRAMMED = 0xFF


@dataclass(frozen=True, slots=True, kw_only=True)
class HotkeyValue:
    """A shortcut key assignment.

    ``value`` is a price in minor units for ``SET_PRICE``, a PLU number for
    ``SELECT_PLU``, and the raw documented parameter for other functions.
    """

    number: int
    function: int
    value: int

    @property
    def price_minor(self) -> int | None:
        return self.value if self.function == HotkeyFunction.SET_PRICE else None

    @property
    def plu_number(self) -> int | None:
        return self.value if self.function == HotkeyFunction.SELECT_PLU else None


class FunctionKey(IntFlag, boundary=KEEP):
    """Functional-key switches from command B2h/B3h.

    On the standard, M, F, and PV constructions bits 0..4 have the documented
    meanings below. On the SHRIKH-PRINT C construction bits 0 and 1 instead
    control Tare and Zero, and Zero is disabled when bit 1 is set.
    """

    DATE_TIME = 1 << 0
    CURRENCY_EQUIVALENT = 1 << 1
    AUTO_PACKAGING = 1 << 2
    RECORD = 1 << 3
    SUMMATOR = 1 << 4
    TARE = 1 << 0
    ZERO = 1 << 1


def _hotkey_number(number: int) -> int:
    return wire_integer("number", number, 255, minimum=1)


def _hotkey_function(function: HotkeyFunction | int) -> int:
    if isinstance(function, HotkeyFunction):
        value = int(function)
    elif type(function) is int:
        value = function
    else:
        raise TypeError("function must be a HotkeyFunction or int")
    return wire_integer("function", value, 255)


def _hotkey_value(value: int) -> int:
    return wire_integer("value", value, 0xFFFFFFFF)


def _function_flags(flags: FunctionKey | int) -> int:
    if isinstance(flags, FunctionKey):
        value = int(flags)
    elif type(flags) is int:
        value = flags
    else:
        raise TypeError("flags must be a FunctionKey or int")
    return wire_integer("flags", value, 255)


def _symbol_number(number: int) -> int:
    return wire_integer("symbol_number", number, 2, minimum=1)


def _symbol_data(data: bytes, size: int) -> bytes:
    if not isinstance(data, bytes):
        raise TypeError("data must be bytes")
    if len(data) != size:
        raise ValueError(f"data must contain exactly {size} bytes")
    return data


def _text_data(text: str, size: int) -> bytes:
    return encode_text("text", text, size).ljust(size, b"\0")


def _driver_int(operation: str, values: dict[str, Any], name: str) -> int:
    value = values.get(name)
    if type(value) is not int:
        raise DriverError(f"{operation}: driver omitted {name}")
    return value


def _scaled(value: object, places: int) -> int:
    return int(
        Decimal(str(value)).scaleb(places).to_integral_value(rounding=ROUND_HALF_UP)
    )


class DirectOperator:
    """Keyboard and display commands over the direct UDP or RS-232C protocol.

    ``special`` is required only by key emulation (08h); all other commands
    use the administrator password.
    """

    def __init__(self, session: DirectSession, admin: bytes, special: bytes) -> None:
        self._session = session
        self._admin = admin
        self._special = special

    def emulate_key(self, key: int) -> None:
        """Press one device key. Codes follow Appendix 2 and depend on the model."""
        key = wire_integer("key", key, 255)
        self._session.exchange(
            "emulate_key",
            0x08,
            self._special + bytes((key,)),
            reply_size=0,
            modifying=True,
        )

    def set_keyboard_lock(self, locked: bool) -> None:
        """Lock (1) or unlock (0) the device keyboard."""
        self._session.exchange(
            "set_keyboard_lock",
            0x09,
            self._admin + bytes((boolean_byte("locked", locked),)),
            reply_size=0,
            modifying=True,
        )

    def read_label_header(self) -> str:
        """Read the 28-byte header printed when no PLU is selected."""
        return self._read_text("read_label_header", 0x90, LABEL_HEADER_SIZE)

    def write_label_header(self, text: str) -> None:
        """Write the header printed when no PLU is selected."""
        self._write_text("write_label_header", 0x91, text, LABEL_HEADER_SIZE)

    def read_total_label_header(self) -> str:
        """Read the 28-byte total-label header."""
        return self._read_text("read_total_label_header", 0x92, LABEL_HEADER_SIZE)

    def write_total_label_header(self, text: str) -> None:
        """Write the total-label header."""
        self._write_text("write_total_label_header", 0x93, text, LABEL_HEADER_SIZE)

    def read_advertisement(self) -> str:
        """Read the 22-byte idle advertisement shown by the display."""
        return self._read_text("read_advertisement", 0x96, ADVERTISEMENT_SIZE)

    def write_advertisement(self, text: str) -> None:
        """Write the idle advertisement shown after five minutes of inactivity."""
        self._write_text("write_advertisement", 0x97, text, ADVERTISEMENT_SIZE)

    def show_urgent_message(self, text: str) -> None:
        """Show a 22-byte urgent message; any key or key emulation dismisses it."""
        self._write_text("show_urgent_message", 0x98, text, URGENT_MESSAGE_SIZE)

    def read_hotkey(self, number: int) -> HotkeyValue:
        """Read a shortcut assignment.

        The number of available shortcut keys depends on the construction and
        firmware; the protocol itself does not report that limit.
        """
        number = _hotkey_number(number)
        data = self._session.exchange(
            "read_hotkey",
            0xB0,
            self._admin + bytes((number,)),
            reply_size=5,
        )
        function, value = unpack("<BI", data)
        return HotkeyValue(number=number, function=function, value=value)

    def write_hotkey(
        self, number: int, function: HotkeyFunction | int, value: int = 0
    ) -> None:
        """Assign a shortcut function and its 32-bit parameter."""
        number = _hotkey_number(number)
        function = _hotkey_function(function)
        value = _hotkey_value(value)
        self._set(
            "write_hotkey",
            0xB1,
            bytes((number,)) + pack("<BI", function, value),
        )

    def read_function_keys(self) -> FunctionKey:
        """Read the functional-key switch byte; bits vary by construction."""
        data = self._session.exchange(
            "read_function_keys", 0xB2, self._admin, reply_size=1
        )
        return FunctionKey(data[0])

    def write_function_keys(self, flags: FunctionKey | int) -> None:
        """Write the functional-key switch byte."""
        self._set(
            "write_function_keys",
            0xB3,
            bytes((_function_flags(flags),)),
        )

    def upload_display_currency_symbol(self, symbol_number: int, data: bytes) -> None:
        """Upload a 7-byte 5x7 screen currency symbol (1 main, 2 additional)."""
        number = _symbol_number(symbol_number)
        data = _symbol_data(data, DISPLAY_CURRENCY_SYMBOL_SIZE)
        self._set(
            "upload_display_currency_symbol",
            0xC1,
            bytes((number, DISPLAY_CURRENCY_SYMBOL_SIZE)) + data,
        )

    def upload_print_currency_symbol(self, symbol_number: int, data: bytes) -> None:
        """Upload a 48-byte 12x24 print currency symbol (1 main, 2 additional)."""
        number = _symbol_number(symbol_number)
        data = _symbol_data(data, PRINT_CURRENCY_SYMBOL_SIZE)
        self._set(
            "upload_print_currency_symbol",
            0xC2,
            bytes((number, PRINT_CURRENCY_SYMBOL_SIZE)) + data,
        )

    def _read_text(self, operation: str, command: int, size: int) -> str:
        data = self._session.exchange(operation, command, self._admin, reply_size=size)
        return decode_text(data)

    def _write_text(self, operation: str, command: int, text: str, size: int) -> None:
        data = _text_data(text, size)
        self._session.exchange(
            operation,
            command,
            self._admin + data,
            reply_size=0,
            modifying=True,
        )

    def _set(self, operation: str, command: int, payload: bytes = b"") -> None:
        self._session.exchange(
            operation,
            command,
            self._admin + payload,
            reply_size=0,
            modifying=True,
        )


class DriverOperator:
    """The same operations through the official AddIn.DrvLP driver bridge."""

    def __init__(self, call: Callable[..., tuple[int, dict[str, Any]]]) -> None:
        self._call = call

    def emulate_key(self, key: int) -> None:
        self._call(
            "emulate_key",
            modifying=True,
            key=wire_integer("key", key, 255),
        )

    def set_keyboard_lock(self, locked: bool) -> None:
        self._call(
            "set_keyboard_lock",
            modifying=True,
            locked=bool(boolean_byte("locked", locked)),
        )

    def read_label_header(self) -> str:
        return self._read_text(
            "read_label_header", 0x90, LABEL_HEADER_SIZE, "LabelTitle"
        )

    def write_label_header(self, text: str) -> None:
        self._write_text("write_label_header", text, LABEL_HEADER_SIZE)

    def read_total_label_header(self) -> str:
        return self._read_text(
            "read_total_label_header", 0x92, LABEL_HEADER_SIZE, "TotalLabelTitle"
        )

    def write_total_label_header(self, text: str) -> None:
        self._write_text("write_total_label_header", text, LABEL_HEADER_SIZE)

    def read_advertisement(self) -> str:
        return self._read_text(
            "read_advertisement", 0x96, ADVERTISEMENT_SIZE, "ReclameString"
        )

    def write_advertisement(self, text: str) -> None:
        self._write_text("write_advertisement", text, ADVERTISEMENT_SIZE)

    def show_urgent_message(self, text: str) -> None:
        self._call(
            "show_urgent_message",
            modifying=True,
            data=list(_text_data(text, URGENT_MESSAGE_SIZE)),
        )

    def read_hotkey(self, number: int) -> HotkeyValue:
        number = _hotkey_number(number)
        _, values = self._call("read_hotkey", number=number)
        function = _driver_int("read_hotkey", values, "HotkeyType")
        if function == HotkeyFunction.SET_PRICE:
            point = _driver_int("read_hotkey", values, "DriverPointPosition")
            price = values.get("Price")
            if price is None:
                raise DriverError("read_hotkey: driver omitted Price")
            value = _scaled(price, point)
        elif function == HotkeyFunction.SELECT_PLU:
            value = _driver_int("read_hotkey", values, "PLUNumber")
        else:
            value = _driver_int("read_hotkey", values, "HotkeyValue")
        return HotkeyValue(number=number, function=function, value=value)

    def write_hotkey(
        self, number: int, function: HotkeyFunction | int, value: int = 0
    ) -> None:
        self._call(
            "write_hotkey",
            modifying=True,
            number=_hotkey_number(number),
            function=_hotkey_function(function),
            value=_hotkey_value(value),
        )

    def read_function_keys(self) -> FunctionKey:
        _, values = self._call("read_function_keys")
        return FunctionKey(_driver_int("read_function_keys", values, "FuncKeyValue"))

    def write_function_keys(self, flags: FunctionKey | int) -> None:
        self._call(
            "write_function_keys",
            modifying=True,
            value=_function_flags(flags),
        )

    def upload_display_currency_symbol(self, symbol_number: int, data: bytes) -> None:
        self._upload_currency_symbol(
            "upload_display_currency_symbol",
            symbol_number,
            data,
            DISPLAY_CURRENCY_SYMBOL_SIZE,
        )

    def upload_print_currency_symbol(self, symbol_number: int, data: bytes) -> None:
        self._upload_currency_symbol(
            "upload_print_currency_symbol",
            symbol_number,
            data,
            PRINT_CURRENCY_SYMBOL_SIZE,
        )

    def _read_text(
        self, operation: str, command: int, size: int, property_name: str
    ) -> str:
        code, values = self._call(operation)
        data = driver_wire_data(values.get("Output"), command, code, size)
        if data is not None:
            return decode_text(data)
        text = values.get(property_name)
        if isinstance(text, str):
            return text.split("\0", 1)[0].rstrip(" ")
        raise DriverError(
            f"{operation}: driver omitted {property_name} and a valid "
            f"{command:02X}h reply"
        )

    def _write_text(self, operation: str, text: str, size: int) -> None:
        self._call(
            operation,
            modifying=True,
            data=list(_text_data(text, size)),
        )

    def _upload_currency_symbol(
        self,
        operation: str,
        symbol_number: int,
        data: bytes,
        size: int,
    ) -> None:
        self._call(
            operation,
            modifying=True,
            symbol_number=_symbol_number(symbol_number),
            size=size,
            data=list(_symbol_data(data, size)),
        )
