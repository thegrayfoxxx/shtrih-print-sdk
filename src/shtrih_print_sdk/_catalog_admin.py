"""Administrative catalog commands 18h, 54h, 56h, 5Ah, 5Bh and D0h-D5h.

The direct implementation sends the documented command frames.  It does not
poll command 12h after a destructive request: a successful 18h reply only means
that the asynchronous clear has started, and a successful D5h reply still
requires another 18h/19h cycle before the device is ready for normal work.

The driver implementation calls the local COM host with this contract::

    call(operation, *, modifying=False, **fields) -> (code, values)

For unknown operations, or for methods missing from the installed DrvLP, the
COM host should raise ``AttributeError``, ``KeyError`` or
``NotImplementedError``; this module translates those failures into
``UnsupportedOperationError``.  The required host cases are:

    operation                  DrvLP call / COM fields
    -------------------------  --------------------------------------------
    clear_goods_db             ClearGoodsDB()
    delete_plu                 DeletePLUData(); PLUNumber=number
    set_fast_load              SetLoadMode(); QuickLoadON=enabled
    find_plu_by_item_code      GetPLUNumberByCode(); ItemCode=item_code,
                               result PLUNumber
    find_empty_plu             GetEmptyPLUNumber(); result PLUNumber
    read_plu_capacity          GetPLUCount(); result PLUCount
    read_message_capacity      GetMessagesCount(); result MessagesCount
    read_message_line_count    GetStringsCountInMessage();
                               result StringsCountInMessage
    read_name_line_count       GetStringsCountInName(); result StringsCountInName
    write_name_line_count      SetStringsCountInName(); StringsCountInName=count
    write_db_structure         SetDBStruct(); DBStructProp=structure

All mutating calls must set ``modifying=True`` so that a lost reply is reported
as an unknown outcome rather than being retried automatically.
"""

from collections.abc import Callable
from typing import Any

from ._plu import encode_number
from ._weighing import boolean_byte
from ._wire import DirectSession, wire_integer
from .errors import DriverError, ProtocolError, UnsupportedOperationError

_MESSAGE_LINE_COUNTS = frozenset({0, 4, 8, 12, 20, 30})
_NAME_LINE_MAXIMUM = 2
_DB_STRUCTURE_MAXIMUM = 5


def _validate_admin(admin: bytes) -> bytes:
    if not isinstance(admin, bytes) or len(admin) != 4 or not admin.isdigit():
        raise ValueError("admin must contain four ASCII digits")
    return admin


def _read_integer(operation: str, data: bytes, size: int) -> int:
    if len(data) != size:
        raise ProtocolError(
            f"{operation}: expected a {size}-byte reply, got {len(data)} bytes"
        )
    return int.from_bytes(data, "little")


def _check_range(
    operation: str, field: str, value: int, minimum: int, maximum: int
) -> int:
    if not minimum <= value <= maximum:
        raise ProtocolError(
            f"{operation}: {field} {value} is outside the range {minimum}..{maximum}"
        )
    return value


def _read_plu_number(operation: str, data: bytes) -> int:
    return _check_range(
        operation, "PLU number", _read_integer(operation, data, 2), 1, 0xFFFF
    )


def _read_capacity(operation: str, data: bytes) -> int:
    return _read_integer(operation, data, 2)


def _read_message_line_count(operation: str, data: bytes) -> int:
    value = _read_integer(operation, data, 1)
    if value not in _MESSAGE_LINE_COUNTS:
        raise ProtocolError(f"{operation}: invalid message line count {value}")
    return value


def _read_name_line_count(operation: str, data: bytes) -> int:
    value = _read_integer(operation, data, 1)
    return _check_range(operation, "name line count", value, 0, _NAME_LINE_MAXIMUM)


def _driver_values(operation: str, reply: tuple[int, dict[str, Any]]) -> dict[str, Any]:
    code, values = reply
    if code:
        raise DriverError(f"{operation}: driver result {code}", code=code)
    if not isinstance(values, dict):
        raise DriverError(f"{operation}: driver bridge omitted the result fields")
    return values


def _driver_integer(operation: str, values: dict[str, Any], name: str) -> int:
    value = values.get(name)
    if type(value) is not int:
        raise DriverError(f"{operation}: driver omitted integer field {name}")
    return value


class DirectCatalogAdmin:
    """Catalog administration over a direct UDP or RS-232C session."""

    def __init__(self, session: DirectSession, admin: bytes) -> None:
        self._session = session
        self._admin = _validate_admin(admin)

    def clear_goods_db(self) -> None:
        """Start clearing the product and message tables (18h).

        A successful reply only starts an asynchronous operation.  Poll
        ``read_mode`` until the clear submode is gone before using the device.
        A lost reply leaves the outcome unknown.
        """
        self._session.exchange(
            "clear_goods_db",
            0x18,
            self._admin,
            reply_size=0,
            modifying=True,
        )

    def delete_plu(self, number: int) -> None:
        """Clear one PLU (54h); a later read reports the empty PLU."""
        address = encode_number(number)
        self._session.exchange(
            "delete_plu",
            0x54,
            self._admin + address,
            reply_size=0,
            modifying=True,
        )

    def set_fast_load(self, enabled: bool) -> None:
        """Enable or disable the fast-load mode (56h).

        Fast load stops weight calculation.  It can also be cancelled from the
        device keyboard, so the requested state is not a read-back guarantee.
        """
        payload = bytes((boolean_byte("enabled", enabled),))
        self._session.exchange(
            "set_fast_load",
            0x56,
            self._admin + payload,
            reply_size=0,
            modifying=True,
        )

    def find_plu_by_item_code(self, item_code: int) -> int:
        """Return the first PLU with this item code (5Ah, error 156 if none)."""
        code = wire_integer("item_code", item_code, 999999, minimum=1)
        data = self._session.exchange(
            "find_plu_by_item_code",
            0x5A,
            self._admin + code.to_bytes(4, "little"),
            reply_size=2,
        )
        return _read_plu_number("find_plu_by_item_code", data)

    def find_empty_plu(self) -> int:
        """Return the first empty PLU number (5Bh, error 156 if none)."""
        data = self._session.exchange("find_empty_plu", 0x5B, self._admin, reply_size=2)
        return _read_plu_number("find_empty_plu", data)

    def read_plu_capacity(self) -> int:
        """Read the maximum PLU count for the current layout (D0h)."""
        data = self._session.exchange(
            "read_plu_capacity", 0xD0, self._admin, reply_size=2
        )
        return _read_capacity("read_plu_capacity", data)

    def read_message_capacity(self) -> int:
        """Read the maximum message count for the current layout (D1h)."""
        data = self._session.exchange(
            "read_message_capacity", 0xD1, self._admin, reply_size=2
        )
        return _read_capacity("read_message_capacity", data)

    def read_message_line_count(self) -> int:
        """Read the number of lines in each message (D2h)."""
        data = self._session.exchange(
            "read_message_line_count", 0xD2, self._admin, reply_size=1
        )
        return _read_message_line_count("read_message_line_count", data)

    def read_name_line_count(self) -> int:
        """Read how many lines the product name uses (D3h)."""
        data = self._session.exchange(
            "read_name_line_count", 0xD3, self._admin, reply_size=1
        )
        return _read_name_line_count("read_name_line_count", data)

    def write_name_line_count(self, count: int) -> None:
        """Set how many lines the product name uses (D4h)."""
        payload = bytes((wire_integer("count", count, _NAME_LINE_MAXIMUM),))
        self._session.exchange(
            "write_name_line_count",
            0xD4,
            self._admin + payload,
            reply_size=0,
            modifying=True,
        )

    def write_db_structure(self, structure: int) -> None:
        """Select a catalog/message layout (D5h).

        The product and message tables and sales totals must be empty first.
        After a successful change, clear the tables and totals again.  The
        device may reject the request with ``DeviceError`` code 155 when the
        tables are not empty.
        """
        payload = bytes((wire_integer("structure", structure, _DB_STRUCTURE_MAXIMUM),))
        self._session.exchange(
            "write_db_structure",
            0xD5,
            self._admin + payload,
            reply_size=0,
            modifying=True,
        )


class DriverCatalogAdmin:
    """Catalog administration through the local AddIn.DrvLP host."""

    def __init__(self, call: Callable[..., tuple[int, dict[str, Any]]]) -> None:
        self._call = call

    def _invoke(
        self, operation: str, *, modifying: bool = False, **fields: object
    ) -> tuple[int, dict[str, Any]]:
        try:
            if modifying:
                return self._call(operation, modifying=True, **fields)
            return self._call(operation, **fields)
        except (AttributeError, KeyError, NotImplementedError) as exc:
            raise UnsupportedOperationError(
                f"{operation}: the installed AddIn.DrvLP has no faithful method"
            ) from exc

    def _read_integer(self, operation: str, name: str) -> int:
        values = _driver_values(operation, self._invoke(operation))
        return _driver_integer(operation, values, name)

    def clear_goods_db(self) -> None:
        """Clear the product and message tables through ``ClearGoodsDB``."""
        self._invoke("clear_goods_db", modifying=True)

    def delete_plu(self, number: int) -> None:
        """Clear one PLU through ``DeletePLUData``."""
        number = wire_integer("number", number, 0xFFFF, minimum=1)
        self._invoke("delete_plu", modifying=True, number=number)

    def set_fast_load(self, enabled: bool) -> None:
        """Set ``QuickLoadON`` through ``SetLoadMode``."""
        enabled = bool(boolean_byte("enabled", enabled))
        self._invoke("set_fast_load", modifying=True, enabled=enabled)

    def find_plu_by_item_code(self, item_code: int) -> int:
        """Find a PLU through ``GetPLUNumberByCode`` and its ``ItemCode``."""
        item_code = wire_integer("item_code", item_code, 999999, minimum=1)
        values = _driver_values(
            "find_plu_by_item_code",
            self._invoke("find_plu_by_item_code", item_code=item_code),
        )
        value = _driver_integer("find_plu_by_item_code", values, "PLUNumber")
        return _check_range("find_plu_by_item_code", "PLU number", value, 1, 0xFFFF)

    def find_empty_plu(self) -> int:
        """Find the first empty PLU through ``GetEmptyPLUNumber``."""
        value = self._read_integer("find_empty_plu", "PLUNumber")
        return _check_range("find_empty_plu", "PLU number", value, 1, 0xFFFF)

    def read_plu_capacity(self) -> int:
        """Read ``PLUCount`` through ``GetPLUCount``."""
        value = self._read_integer("read_plu_capacity", "PLUCount")
        return _check_range("read_plu_capacity", "PLU capacity", value, 0, 0xFFFF)

    def read_message_capacity(self) -> int:
        """Read ``MessagesCount`` through ``GetMessagesCount``."""
        value = self._read_integer("read_message_capacity", "MessagesCount")
        return _check_range(
            "read_message_capacity", "message capacity", value, 0, 0xFFFF
        )

    def read_message_line_count(self) -> int:
        """Read ``StringsCountInMessage`` via ``GetStringsCountInMessage``."""
        value = self._read_integer("read_message_line_count", "StringsCountInMessage")
        if value not in _MESSAGE_LINE_COUNTS:
            raise ProtocolError(
                f"read_message_line_count: invalid message line count {value}"
            )
        return value

    def read_name_line_count(self) -> int:
        """Read ``StringsCountInName`` through ``GetStringsCountInName``."""
        value = self._read_integer("read_name_line_count", "StringsCountInName")
        return _check_range(
            "read_name_line_count", "name line count", value, 0, _NAME_LINE_MAXIMUM
        )

    def write_name_line_count(self, count: int) -> None:
        """Write ``StringsCountInName`` through ``SetStringsCountInName``."""
        count = wire_integer("count", count, _NAME_LINE_MAXIMUM)
        self._invoke("write_name_line_count", modifying=True, count=count)

    def write_db_structure(self, structure: int) -> None:
        """Write ``DBStructProp`` through ``SetDBStruct``."""
        structure = wire_integer("structure", structure, _DB_STRUCTURE_MAXIMUM)
        self._invoke("write_db_structure", modifying=True, structure=structure)
