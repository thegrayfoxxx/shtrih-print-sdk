"""Device identification and status returned by a scale."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, kw_only=True)
class DeviceIdentification:
    """Device metrics; ``raw_name`` is populated by the direct wire protocol."""

    device_type: int
    device_subtype: int
    protocol_major: int
    protocol_minor: int
    model: int
    language: int
    raw_name: bytes
    unicode_name: str | None = None

    @property
    def name(self) -> str:
        """Display name from the driver or decoded from CP1251 in direct mode."""
        if self.unicode_name is not None:
            return self.unicode_name
        return (
            self.raw_name.split(b"\0", 1)[0]
            .rstrip(b" ")
            .decode("cp1251", errors="replace")
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class ScaleMode:
    """Flags available even while the scale is clearing its tables."""

    mode_flags: int
    submode_flags: int

    @property
    def sales_clearing(self) -> bool:
        return bool(self.submode_flags & 0x02)

    @property
    def sales_clear_failed(self) -> bool:
        return bool(self.submode_flags & 0x10)


@dataclass(frozen=True, slots=True, kw_only=True)
class ScaleStatus:
    """Status snapshot. Dates are (day, month, two-digit year); time is (h, m, s).

    Codes 165 and 168 carry status data. The current date and time are ``None``
    on clock failure (165); the three catalog sizes are ``None`` on a catalog
    structure error (168). Other fields remain available.
    """

    result_code: int
    firmware_version: str
    hardware_variant: int
    firmware_date: tuple[int, int, int]
    plu_capacity: int | None
    message_capacity: int | None
    lines_per_message: int | None
    maximum_kg: int
    division_flags: int
    scale_number: int
    label_number: int
    mode_flags: int
    submode_flags: int
    keyboard_flags: int
    current_date: tuple[int, int, int] | None
    current_time: tuple[int, int, int] | None
    date_format: int
    time_format: int
    decimal_places: int
    prepack_enabled: bool
    sound_enabled: bool
    print_mode: int
    autoprint_threshold_grams: int
    printer_flags: int
    weighing_flags: int
    amount: int
    tare_grams: int
    price_minor: int
    cost_minor: int
    selected_plu: int
    goods_type: int
    currency_enabled: bool
    exchange_rate_units: int
    currency_equivalent_minor: int
    accumulated_cost_minor: int
    accumulated_amount: int
    purchase_count: int
    ethernet_collisions: int
    ethernet_late_collisions: int
    display_type: int

    @property
    def weight_grams(self) -> int | None:
        return self.amount if self.goods_type == 0 else None

    @property
    def quantity(self) -> int | None:
        return self.amount if self.goods_type == 1 else None

    @property
    def weight_fixed(self) -> bool:
        return bool(self.weighing_flags & 0x01)

    @property
    def weight_stable(self) -> bool:
        return bool(self.weighing_flags & 0x10)
