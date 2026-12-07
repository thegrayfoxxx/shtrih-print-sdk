"""Settings with a single-byte response and write payload."""

from collections.abc import Callable
from typing import Any

from ._wire import DirectSession, driver_wire_data, wire_integer
from .errors import DriverError, ProtocolError, UnsupportedOperationError
from .settings import ScaleSetting

_CODES: dict[ScaleSetting, tuple[int, int, int]] = {
    ScaleSetting.PLU_ACCESS: (0x2C, 0x2F, 1),
    ScaleSetting.ROTATE_PRINT: (0x3E, 0x3F, 1),
    ScaleSetting.PRINT_OFFSET: (0x46, 0x47, 15),
    ScaleSetting.PRINT_CONTRAST: (0x48, 0x49, 15),
    ScaleSetting.PRINT_ON_ADD: (0x78, 0x79, 1),
    ScaleSetting.LEGACY_PRINT_ON_SELECTION: (0x78, 0x79, 1),
    ScaleSetting.CHANGE_PLU_PRICE: (0x80, 0x81, 1),
    ScaleSetting.SAVE_PLU_PRICE: (0x82, 0x83, 1),
    ScaleSetting.RESET_PLU_AFTER_PRINT: (0x84, 0x85, 1),
    ScaleSetting.RECORD_PLU_SALES: (0x86, 0x87, 1),
    ScaleSetting.FORBID_FREE_PRICE: (0x88, 0x89, 1),
    ScaleSetting.PRINT_ON_PLU_SELECTION: (0x8A, 0x8B, 1),
    ScaleSetting.GROUP_CODE_AS_MANUFACTURE_DATE: (0x8C, 0x8D, 1),
    ScaleSetting.RESET_PLU_TIMEOUT: (0x8E, 0x8F, 7),
}


def _read_value(setting: ScaleSetting, value: int, maximum: int) -> int:
    if value > maximum:
        raise ProtocolError(f"{setting.value}: invalid parameter code {value}")
    return value


class DirectSettings:
    def __init__(self, session: DirectSession, admin: bytes) -> None:
        self._session = session
        self._admin = admin

    def read(self, setting: ScaleSetting) -> int:
        command, _, maximum = _CODES[setting]
        data = self._session.exchange(
            f"read_{setting.value}", command, self._admin, reply_size=1
        )
        return _read_value(setting, data[0], maximum)

    def write(self, setting: ScaleSetting, value: int) -> None:
        _, command, maximum = _CODES[setting]
        data = bytes((wire_integer("value", value, maximum),))
        self._session.exchange(
            f"write_{setting.value}",
            command,
            self._admin + data,
            reply_size=0,
            modifying=True,
        )


class DriverSettings:
    def __init__(self, call: Callable[..., tuple[int, dict[str, Any]]]) -> None:
        self._call = call

    def read(self, setting: ScaleSetting) -> int:
        command, _, maximum = _CODES[setting]
        code, values = self._call("read_setting", setting=setting.value)
        data = driver_wire_data(values.get("Output"), command, code, 1)
        if data is None:
            raise DriverError(
                f"{setting.value}: driver omitted a valid {command:02X}h reply"
            )
        return _read_value(setting, data[0], maximum)

    def write(self, setting: ScaleSetting, value: int) -> None:
        _, _, maximum = _CODES[setting]
        value = wire_integer("value", value, maximum)
        if setting is ScaleSetting.PRINT_OFFSET and value > 8:
            raise UnsupportedOperationError(
                "positive print offsets require the direct protocol"
            )
        self._call(
            "write_setting",
            modifying=True,
            setting=setting.value,
            value=value,
        )
