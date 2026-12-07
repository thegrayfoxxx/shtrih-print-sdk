"""Connection configuration for the direct protocol."""

from dataclasses import dataclass, field
from enum import StrEnum
from math import isfinite


class ExchangeRateEncoding(StrEnum):
    """Representation of the exchange rate in direct 11h/2Bh frames."""

    SCALED_INTEGER = "scaled_integer"
    FLOAT32 = "float32"


BAUD_RATES = (2400, 4800, 9600, 19200, 38400, 57600, 115200)


def _validate_protocol_settings(timeout: float, admin: str, special: str) -> None:
    if not isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be a positive finite number of seconds")
    if len(admin) != 4 or not admin.isascii() or not admin.isdecimal():
        raise ValueError("admin_password must contain four ASCII digits")
    if len(special) != 4 or not special.isascii():
        raise ValueError("special_password must contain four ASCII characters")


def _validate_attempts(attempts: int) -> None:
    if type(attempts) is not int or attempts < 1:
        raise ValueError("recovery_attempts must be a positive integer")


@dataclass(frozen=True, slots=True, kw_only=True)
class UdpConfig:
    """Direct UDP settings.

    A local port of zero requests a free port from the OS. Synchronization
    uses STE only for commands that support it.
    """

    host: str
    port: int = 1111
    local_host: str = "0.0.0.0"
    local_port: int = 0
    timeout: float = 1.0
    admin_password: str = field(default="0030", repr=False)
    special_password: str = field(default="0000", repr=False)
    synchronize: bool = False
    recovery_attempts: int = 3
    exchange_rate_encoding: ExchangeRateEncoding = ExchangeRateEncoding.SCALED_INTEGER

    def __post_init__(self) -> None:
        if not self.host.strip() or not self.local_host.strip():
            raise ValueError("host and local_host must be nonempty")
        if not 1 <= self.port <= 65535:
            raise ValueError("port must be between 1 and 65535")
        if not 0 <= self.local_port <= 65535:
            raise ValueError("local_port must be between 0 and 65535")
        _validate_protocol_settings(
            self.timeout, self.admin_password, self.special_password
        )
        _validate_attempts(self.recovery_attempts)
        if not isinstance(self.exchange_rate_encoding, ExchangeRateEncoding):
            raise TypeError("exchange_rate_encoding must be an ExchangeRateEncoding")


@dataclass(frozen=True, slots=True, kw_only=True)
class SerialConfig:
    """Direct RS-232C port using 8N1 with no flow control."""

    port: str
    baudrate: int = 9600
    timeout: float = 1.0
    recovery_attempts: int = 3
    admin_password: str = field(default="0030", repr=False)
    special_password: str = field(default="0000", repr=False)
    exchange_rate_encoding: ExchangeRateEncoding = ExchangeRateEncoding.SCALED_INTEGER

    def __post_init__(self) -> None:
        if not self.port.strip():
            raise ValueError("port must be nonempty")
        if self.baudrate not in BAUD_RATES:
            raise ValueError("unsupported RS-232C baud rate")
        _validate_protocol_settings(
            self.timeout, self.admin_password, self.special_password
        )
        if self.timeout < 1:
            raise ValueError("RS-232C timeout must be at least one second")
        _validate_attempts(self.recovery_attempts)
        if not isinstance(self.exchange_rate_encoding, ExchangeRateEncoding):
            raise TypeError("exchange_rate_encoding must be an ExchangeRateEncoding")


@dataclass(frozen=True, slots=True, kw_only=True)
class DriverConfig:
    """Ethernet connection through the installed 32-bit Windows driver."""

    host: str
    port: int = 1111
    local_port: int = 0
    timeout: float = 1.0
    bridge_timeout: float = 10.0
    admin_password: str = field(default="0030", repr=False)
    special_password: str = field(default="0000", repr=False)

    def __post_init__(self) -> None:
        UdpConfig(
            host=self.host,
            port=self.port,
            local_port=self.local_port,
            timeout=self.timeout,
            admin_password=self.admin_password,
            special_password=self.special_password,
        )
        if not 0.001 <= self.timeout <= 65.535:
            raise ValueError("driver timeout must be between 0.001 and 65.535 seconds")
        if not isfinite(self.bridge_timeout) or self.bridge_timeout <= self.timeout:
            raise ValueError("bridge_timeout must be finite and greater than timeout")


@dataclass(frozen=True, slots=True, kw_only=True)
class DriverSerialConfig:
    """RS-232C through the installed 32-bit Windows driver."""

    com_number: int
    baudrate: int = 9600
    timeout_ms: int = 0
    bridge_timeout: float = 10.0
    admin_password: str = field(default="0030", repr=False)
    special_password: str = field(default="0000", repr=False)

    def __post_init__(self) -> None:
        if type(self.com_number) is not int or not 1 <= self.com_number <= 255:
            raise ValueError("com_number must be an integer from 1 to 255")
        if type(self.baudrate) is not int or self.baudrate not in BAUD_RATES:
            raise ValueError("unsupported RS-232C baud rate")
        if type(self.timeout_ms) is not int or not 0 <= self.timeout_ms <= 255:
            raise ValueError(
                "timeout_ms must be an integer from 0 to 255 (0 means 256 ms)"
            )
        timeout = (self.timeout_ms or 256) / 1000
        _validate_protocol_settings(timeout, self.admin_password, self.special_password)
        if not isfinite(self.bridge_timeout) or self.bridge_timeout <= timeout:
            raise ValueError(
                "bridge_timeout must be finite and greater than the serial timeout"
            )
