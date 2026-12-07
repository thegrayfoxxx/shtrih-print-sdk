"""Service and general commands: 13h-17h, 1Ah, 20h-22h, 25h, 2Ah and 2Bh.

``DirectService`` writes frames through a ``DirectSession``. ``DriverService``
uses the same operation names through the official driver bridge.

Session and configuration semantics
-----------------------------------

* ``beep`` (13h) needs no password.
* ``read_exchange_parameters``/``set_exchange_parameters`` (15h/14h) and
  ``restore_defaults`` (17h) are RS-232C only. Create the service with
  ``serial=True`` for a serial session; otherwise these methods raise
  ``UnsupportedOperationError`` before sending anything.
* ``set_exchange_parameters`` changes the device rate immediately. The current
  ``DirectSession``/``SerialConfig`` is not reconfigured: close it and reopen at
  the returned rate before further traffic.
* ``change_admin_password`` (16h) updates the password used by this
  ``DirectService`` only after a successful reply. If the reply is lost, the
  transport raises ``OutcomeUnknownError``; the local password is not changed,
  so verify the candidate password from a new session.
* ``restore_defaults`` restores factory settings, including the factory admin
  password ``0030`` and the default exchange settings. After success the service
  switches its internal password to ``0030``; existing links may need reopening.
* All modifying commands are sent with ``modifying=True``. This module never
  retries them: the transport turns an undetermined reply into
  ``OutcomeUnknownError`` instead of resending a mutation.

Driver operation names and arguments
-----------------------------------

The ``call`` argument receives ``(operation, *, modifying, **fields)`` and must
return ``(code, values)``. It must raise on transport/driver failures and on
non-zero device results; the driver backend's ``_call`` already does this.

============================  =========================================  =========
Operation                     Fields                                     Values
============================  =========================================  =========
``beep``                      --                                         --
``read_exchange_parameters``  ``port=0``                                 ``BaudRate``,
                                                                         ``TimeOut``
``set_exchange_parameters``   ``port=0``, ``baud_code``, ``timeout``    --
``change_admin_password``     ``new_password`` (0..9999)                --
``restore_defaults``          --                                         --
``read_serial_number``        --                                         ``SerialNumberProp``
``set_decimal_places``        ``position`` (0 or 2)                      --
``set_time``                  ``time`` (``HH:MM:SS``)                    --
``set_date``                  ``date`` (``YYYY-MM-DD``)                  --
``set_scale_number``          ``number`` (1..99)                         --
``set_sound``                 ``enabled`` (0 or 1)                       --
``set_exchange_rate``         ``rate_units`` (0..999999)                 --
============================  =========================================  =========
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time
from struct import pack, unpack
from typing import Any, Protocol

from ._weighing import boolean_byte
from ._wire import DirectSession, driver_wire_data, wire_integer
from .broadcast import enable_broadcast, finish_broadcast
from .catalog import BroadcastCounts
from .config import BAUD_RATES
from .errors import DeviceError, DriverError, ProtocolError, UnsupportedOperationError

# Protocol codes 0..6 for commands 14h and 15h. The order is normative.
_BAUD_CODES = {rate: code for code, rate in enumerate(BAUD_RATES)}
_DEFAULT_ADMIN = b"0030"


@dataclass(frozen=True, slots=True)
class ExchangeParameters:
    """RS-232C exchange settings read by 15h.

    ``baud_rate`` is the actual rate, not the protocol's 0..6 code.
    ``timeout`` is the raw receive-byte timeout (0 means 256 ms).
    """

    baud_rate: int
    timeout: int


class DriverCall(Protocol):
    """Callable provided by the driver backend."""

    def __call__(
        self, operation: str, *, modifying: bool = False, **fields: object
    ) -> tuple[int, dict[str, Any]]: ...


class DirectService:
    """Service and general commands for a direct UDP or RS-232C session."""

    def __init__(
        self,
        session: DirectSession,
        admin: bytes,
        *,
        serial: bool = False,
        rate_places: Callable[[], int] | None = None,
    ) -> None:
        self._session = session
        self._admin = _admin_bytes(admin)
        if type(serial) is not bool:
            raise ValueError("serial must be a bool")
        self._serial = serial
        self._rate_places = rate_places

    @property
    def admin_password(self) -> bytes:
        """Password this service will use next; updated after 16h or 17h."""
        return self._admin

    def beep(self) -> None:
        """Sound the device beeper (13h); no password is required."""
        self._session.exchange("beep", 0x13, reply_size=0)

    def enable_broadcast(self) -> None:
        if self._serial:
            raise UnsupportedOperationError("broadcast reception requires Ethernet")
        enable_broadcast(self._session, self._admin)

    def finish_broadcast(self) -> BroadcastCounts:
        if self._serial:
            raise UnsupportedOperationError("broadcast reception requires Ethernet")
        return finish_broadcast(self._session, self._admin)

    def read_exchange_parameters(self) -> ExchangeParameters:
        """Read the RS-232C rate and timeout (15h). Requires ``serial=True``."""
        self._require_serial("read_exchange_parameters")
        data = self._session.exchange(
            "read_exchange_parameters",
            0x15,
            self._admin + b"\x00",
            reply_size=2,
        )
        baud_code, timeout = data
        if baud_code >= len(BAUD_RATES):
            raise ProtocolError(
                f"read_exchange_parameters: unknown baud code {baud_code}"
            )
        return ExchangeParameters(BAUD_RATES[baud_code], timeout)

    def set_exchange_parameters(self, baud_rate: int, timeout: int) -> None:
        """Set the RS-232C rate and timeout (14h). Requires ``serial=True``.

        The device applies the new rate immediately. Reopen the session at that
        rate before sending another command.
        """
        if type(baud_rate) is not int or baud_rate not in _BAUD_CODES:
            raise ValueError(f"baud_rate must be one of {BAUD_RATES}")
        timeout = wire_integer("timeout", timeout, 255)
        self._require_serial("set_exchange_parameters")
        self._modify(
            "set_exchange_parameters",
            0x14,
            b"\x00" + bytes((_BAUD_CODES[baud_rate], timeout)),
        )

    def change_admin_password(self, new_password: str) -> None:
        """Change the administrator password (16h).

        On success later calls use ``new_password``. On an unknown outcome the
        local password is left unchanged; verify it from a new session.
        """
        encoded = _password_bytes(new_password)
        self._session.exchange(
            "change_admin_password",
            0x16,
            self._admin + encoded,
            reply_size=0,
            modifying=True,
        )
        self._admin = encoded

    def restore_defaults(self) -> None:
        """Restore factory parameters (17h). Requires ``serial=True``.

        Factory exchange settings and the ``0030`` administrator password are
        restored; the current link may need reopening. This service switches its
        internal password to ``0030`` after a successful reply.
        """
        self._require_serial("restore_defaults")
        self._modify("restore_defaults", 0x17)
        self._admin = _DEFAULT_ADMIN

    def read_serial_number(self) -> int:
        """Read the factory serial number (1Ah), not the logical scale number."""
        data = self._session.exchange(
            "read_serial_number",
            0x1A,
            self._admin,
            reply_size=2,
        )
        (number,) = unpack("<H", data)
        return number

    def set_decimal_places(self, places: int) -> None:
        """Set the decimal point position (20h) to 0 or 2 places."""
        if type(places) is not int or places not in (0, 2):
            raise ValueError("places must be 0 or 2")
        self._modify("set_decimal_places", 0x20, bytes((places,)))

    def set_time(self, value: time) -> None:
        """Set the device clock (21h); seconds are always transmitted."""
        self._modify("set_time", 0x21, _time_fields(value))

    def set_date(self, value: date) -> None:
        """Set the device date (22h); the wire format carries a two-digit year."""
        self._modify("set_date", 0x22, _date_fields(value))

    def set_scale_number(self, number: int) -> None:
        """Set the logical scale number (25h), range 1..99."""
        number = wire_integer("scale_number", number, 99, minimum=1)
        self._modify("set_scale_number", 0x25, bytes((number,)))

    def set_sound(self, enabled: bool) -> None:
        """Enable or disable the device sound (2Ah)."""
        self._modify("set_sound", 0x2A, bytes((boolean_byte("enabled", enabled),)))

    def set_exchange_rate(self, rate_units: int) -> None:
        """Set the currency exchange rate (2Bh) in point-scaled units."""
        rate = wire_integer("rate_units", rate_units, 999999)
        data = pack("<I", rate)
        if self._rate_places is not None:
            places = self._rate_places()
            if places not in (0, 1, 2):
                raise ProtocolError("set_exchange_rate: invalid decimal point position")
            data = pack("<f", rate / 10**places)
        self._modify("set_exchange_rate", 0x2B, data)

    def _modify(self, operation: str, command: int, payload: bytes = b"") -> None:
        self._session.exchange(
            operation,
            command,
            self._admin + payload,
            reply_size=0,
            modifying=True,
        )

    def _require_serial(self, operation: str) -> None:
        if not self._serial:
            raise UnsupportedOperationError(
                f"{operation} is supported only on an RS-232C session"
            )


class DriverService:
    """Service and general commands through the official driver bridge."""

    def __init__(self, call: DriverCall, *, serial: bool = False) -> None:
        self._call_driver = call
        if type(serial) is not bool:
            raise ValueError("serial must be a bool")
        self._serial = serial

    def beep(self) -> None:
        """Sound the device beeper (``Beep``)."""
        self._call("beep")

    def enable_broadcast(self) -> None:
        if self._serial:
            raise UnsupportedOperationError("broadcast reception requires Ethernet")
        self._call("enable_broadcast", modifying=True)

    def finish_broadcast(self) -> BroadcastCounts:
        if self._serial:
            raise UnsupportedOperationError("broadcast reception requires Ethernet")
        values = self._call("finish_broadcast", modifying=True)
        data = driver_wire_data(values.get("Output"), 0x0B, 0, 4)
        if data is None:
            raise DriverError("finish_broadcast: driver omitted a valid 0Bh reply")
        received, succeeded = unpack("<HH", data)
        return BroadcastCounts(received, succeeded)

    def read_exchange_parameters(self) -> ExchangeParameters:
        """Read the RS-232C rate and timeout (``GetExchangeParam``).

        Requires a driver session connected over RS-232C (``serial=True``).
        """
        self._require_serial("read_exchange_parameters")
        values = self._call("read_exchange_parameters", port=0)
        baud_code = _int_field("read_exchange_parameters", values, "BaudRate")
        timeout = _int_field("read_exchange_parameters", values, "TimeOut")
        if not 0 <= baud_code < len(BAUD_RATES):
            raise ProtocolError(
                f"read_exchange_parameters: unknown baud code {baud_code}"
            )
        if not 0 <= timeout <= 255:
            raise ProtocolError(f"read_exchange_parameters: invalid timeout {timeout}")
        return ExchangeParameters(BAUD_RATES[baud_code], timeout)

    def set_exchange_parameters(self, baud_rate: int, timeout: int) -> None:
        """Set the RS-232C rate and timeout (``SetExchangeParam``).

        Requires a driver session connected over RS-232C (``serial=True``).
        Reopen the driver session at the new rate before further traffic.
        """
        if type(baud_rate) is not int or baud_rate not in _BAUD_CODES:
            raise ValueError(f"baud_rate must be one of {BAUD_RATES}")
        timeout = wire_integer("timeout", timeout, 255)
        self._require_serial("set_exchange_parameters")
        self._call(
            "set_exchange_parameters",
            modifying=True,
            port=0,
            baud_code=_BAUD_CODES[baud_rate],
            timeout=timeout,
        )

    def change_admin_password(self, new_password: str) -> None:
        """Change the administrator password (``SetPassword``).

        The client closes the session; the next one uses ``new_password``.
        """
        encoded = _password_bytes(new_password)
        self._call(
            "change_admin_password",
            modifying=True,
            new_password=int(encoded),
        )

    def restore_defaults(self) -> None:
        """Restore factory parameters (``RestoreParam``).

        Requires a driver session connected over RS-232C (``serial=True``).
        Factory exchange settings and the ``0030`` password are restored.
        """
        self._require_serial("restore_defaults")
        self._call("restore_defaults", modifying=True)

    def read_serial_number(self) -> int:
        """Read the factory serial number (``GetSerialNumber``)."""
        values = self._call("read_serial_number")
        number = _int_field("read_serial_number", values, "SerialNumberProp")
        if not 0 <= number <= 65535:
            raise ProtocolError(f"read_serial_number: invalid serial number {number}")
        return number

    def set_decimal_places(self, places: int) -> None:
        """Set the decimal point position (``SetPointPosition``) to 0 or 2."""
        if type(places) is not int or places not in (0, 2):
            raise ValueError("places must be 0 or 2")
        self._call("set_decimal_places", modifying=True, position=places)

    def set_time(self, value: time) -> None:
        """Set the device clock (``SetTime``). Its ``Time`` property is a date-time."""
        _time_fields(value)
        self._call("set_time", modifying=True, time=value.isoformat())

    def set_date(self, value: date) -> None:
        """Set the device date (``SetDate``). Its ``Date`` property is a date-time."""
        _date_fields(value)
        self._call("set_date", modifying=True, date=value.isoformat())

    def set_scale_number(self, number: int) -> None:
        """Set the logical scale number (``SetScalesNumber``), range 1..99."""
        number = wire_integer("scale_number", number, 99, minimum=1)
        self._call("set_scale_number", modifying=True, number=number)

    def set_sound(self, enabled: bool) -> None:
        """Enable or disable the device sound (``SetSoundMode``)."""
        self._call(
            "set_sound",
            modifying=True,
            enabled=boolean_byte("enabled", enabled),
        )

    def set_exchange_rate(self, rate_units: int) -> None:
        """Set the currency rate (``SetCurrencyCourse``) in point-scaled units."""
        rate = wire_integer("rate_units", rate_units, 999999)
        self._call("set_exchange_rate", modifying=True, rate_units=rate)

    def _call(
        self, operation: str, *, modifying: bool = False, **fields: object
    ) -> dict[str, Any]:
        code, values = self._call_driver(operation, modifying=modifying, **fields)
        if type(code) is not int:
            raise DriverError(f"{operation}: invalid driver result code")
        if code:
            raise DeviceError(operation, code)
        if not isinstance(values, dict):
            raise DriverError(f"{operation}: driver bridge omitted the result fields")
        return values

    def _require_serial(self, operation: str) -> None:
        if not self._serial:
            raise UnsupportedOperationError(
                f"{operation} is supported only on an RS-232C driver session"
            )


def _admin_bytes(admin: object) -> bytes:
    if not isinstance(admin, bytes):
        raise TypeError("admin must be bytes")
    if len(admin) != 4 or any(not 0x30 <= value <= 0x39 for value in admin):
        raise ValueError("admin must contain four ASCII digits")
    return admin


def _password_bytes(new_password: object) -> bytes:
    if not isinstance(new_password, str):
        raise TypeError("new_password must be a string")
    if len(new_password) != 4 or any(
        not 0x30 <= ord(character) <= 0x39 for character in new_password
    ):
        raise ValueError("new_password must contain four ASCII digits")
    return new_password.encode("ascii")


def _time_fields(value: object) -> bytes:
    if not isinstance(value, time):
        raise TypeError("value must be a datetime.time")
    if value.microsecond:
        raise ValueError("time must not contain microseconds")
    if value.tzinfo is not None:
        raise ValueError("time must be the scale's local time")
    return bytes((value.hour, value.minute, value.second))


def _date_fields(value: object) -> bytes:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise TypeError("value must be a datetime.date")
    if not 2000 <= value.year <= 2099:
        raise ValueError("date year must be between 2000 and 2099")
    return bytes((value.day, value.month, value.year % 100))


def _int_field(operation: str, values: dict[str, Any], name: str) -> int:
    value = values.get(name)
    if type(value) is not int:
        raise ProtocolError(f"{operation}: driver returned no integer {name}")
    return value
