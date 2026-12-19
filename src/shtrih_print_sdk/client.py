"""Synchronous high-level interface for a scale."""

from collections.abc import Iterable
from datetime import date, time
from threading import Lock
from types import TracebackType
from typing import Self

from ._direct import DirectBackend
from ._driver import DriverBackend
from ._operator import FunctionKey, HotkeyFunction, HotkeyValue
from ._service import ExchangeParameters
from .catalog import BroadcastCounts, CatalogUploadResult
from .config import DriverConfig, DriverSerialConfig, SerialConfig, UdpConfig
from .errors import ScaleError
from .messages import MessageLine, MessageUploadResult
from .plu import BasicPlu, ExtendedPlu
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
    PrintableField,
    PrintedLabel,
    PrinterStatus,
    PrintResult,
)
from .settings import ScaleSetting
from .status import DeviceIdentification, ScaleMode, ScaleStatus
from .weighing import (
    GoodsType,
    PluSalesTotals,
    SalesTotals,
    Summator,
    WeighingData,
    WeighingState,
)


class ScaleClient:
    """A session using the explicitly selected connection configuration."""

    def __init__(
        self, config: UdpConfig | SerialConfig | DriverConfig | DriverSerialConfig
    ) -> None:
        self._backend: DirectBackend | DriverBackend
        if isinstance(config, (UdpConfig, SerialConfig)):
            self._backend = DirectBackend(config)
        elif isinstance(config, (DriverConfig, DriverSerialConfig)):
            self._backend = DriverBackend(config)
        else:
            raise TypeError(
                "ScaleClient requires a UdpConfig, SerialConfig, DriverConfig, or DriverSerialConfig"
            )
        self._lock = Lock()

    def __enter__(self) -> Self:
        with self._lock:
            self._backend.open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        try:
            self.close()
        except ScaleError as cleanup_error:
            if exc_value is None:
                raise
            exc_value.add_note(
                f"Closing the scale session also failed: {cleanup_error}"
            )

    def close(self) -> None:
        """Close the current session permanently."""
        with self._lock:
            self._backend.close()

    def identify(self) -> DeviceIdentification:
        """Read the device type, model, name, and protocol version."""
        with self._lock:
            return self._backend.identify()

    def read_status(self) -> ScaleStatus:
        """Read status, including valid fields from documented warning replies."""
        with self._lock:
            return self._backend.read_status()

    def read_setting(self, setting: ScaleSetting) -> int:
        """Read a documented setting's parameter code."""
        if not isinstance(setting, ScaleSetting):
            raise TypeError("setting must be a ScaleSetting")
        with self._lock:
            return self._backend.settings.read(setting)

    def write_setting(self, setting: ScaleSetting, value: int) -> None:
        """Replace a documented setting with its parameter code."""
        if not isinstance(setting, ScaleSetting):
            raise TypeError("setting must be a ScaleSetting")
        with self._lock:
            self._backend.settings.write(setting, value)

    def read_mode(self) -> ScaleMode:
        """Read mode and submode, including while sales totals are clearing."""
        with self._lock:
            return self._backend.read_mode()

    def beep(self) -> None:
        with self._lock:
            self._backend.service.beep()

    def enable_broadcast(self) -> None:
        """Enable reception of Ethernet broadcast commands on this device."""
        with self._lock:
            self._backend.service.enable_broadcast()

    def finish_broadcast(self) -> BroadcastCounts:
        """Disable broadcast reception and read the device's counters."""
        with self._lock:
            return self._backend.service.finish_broadcast()

    def emulate_key(self, key: int) -> None:
        """Send a key code for the connected scale's keyboard model."""
        with self._lock:
            self._backend.operator.emulate_key(key)

    def set_keyboard_lock(self, locked: bool) -> None:
        with self._lock:
            self._backend.operator.set_keyboard_lock(locked)

    def read_label_header(self) -> str:
        with self._lock:
            return self._backend.operator.read_label_header()

    def write_label_header(self, text: str) -> None:
        with self._lock:
            self._backend.operator.write_label_header(text)

    def read_total_label_header(self) -> str:
        with self._lock:
            return self._backend.operator.read_total_label_header()

    def write_total_label_header(self, text: str) -> None:
        with self._lock:
            self._backend.operator.write_total_label_header(text)

    def read_advertisement(self) -> str:
        with self._lock:
            return self._backend.operator.read_advertisement()

    def write_advertisement(self, text: str) -> None:
        with self._lock:
            self._backend.operator.write_advertisement(text)

    def show_urgent_message(self, text: str) -> None:
        with self._lock:
            self._backend.operator.show_urgent_message(text)

    def read_hotkey(self, number: int) -> HotkeyValue:
        with self._lock:
            return self._backend.operator.read_hotkey(number)

    def write_hotkey(
        self, number: int, function: HotkeyFunction | int, value: int = 0
    ) -> None:
        with self._lock:
            self._backend.operator.write_hotkey(number, function, value)

    def read_function_keys(self) -> FunctionKey:
        with self._lock:
            return self._backend.operator.read_function_keys()

    def write_function_keys(self, flags: FunctionKey | int) -> None:
        with self._lock:
            self._backend.operator.write_function_keys(flags)

    def upload_display_currency_symbol(self, number: int, data: bytes) -> None:
        """Upload a packed 7-byte display currency symbol to slot 1 or 2."""
        with self._lock:
            self._backend.operator.upload_display_currency_symbol(number, data)

    def upload_print_currency_symbol(self, number: int, data: bytes) -> None:
        """Upload a packed 48-byte label currency symbol to slot 1 or 2."""
        with self._lock:
            self._backend.operator.upload_print_currency_symbol(number, data)

    def read_exchange_parameters(self) -> ExchangeParameters:
        """Read the device's RS-232C rate and receive-byte timeout."""
        with self._lock:
            return self._backend.service.read_exchange_parameters()

    def set_exchange_parameters(self, baud_rate: int, timeout: int) -> None:
        """Set RS-232C parameters and close the session after acknowledgment."""
        with self._lock:
            self._backend.service.set_exchange_parameters(baud_rate, timeout)
            self._backend.close()

    def change_admin_password(self, new_password: str) -> None:
        """Change the administrator password and close the current session."""
        with self._lock:
            self._backend.service.change_admin_password(new_password)
            self._backend.close()

    def restore_defaults(self) -> None:
        """Restore device parameters over RS-232C and close the session."""
        with self._lock:
            self._backend.service.restore_defaults()
            self._backend.close()

    def read_serial_number(self) -> int:
        """Read the factory serial number."""
        with self._lock:
            return self._backend.service.read_serial_number()

    def set_decimal_places(self, places: int) -> None:
        with self._lock:
            self._backend.service.set_decimal_places(places)

    def set_time(self, value: time) -> None:
        with self._lock:
            self._backend.service.set_time(value)

    def set_date(self, value: date) -> None:
        with self._lock:
            self._backend.service.set_date(value)

    def set_scale_number(self, number: int) -> None:
        """Set the logical scale number, from 1 to 99."""
        with self._lock:
            self._backend.service.set_scale_number(number)

    def set_sound(self, enabled: bool) -> None:
        with self._lock:
            self._backend.service.set_sound(enabled)

    def set_exchange_rate(self, rate_units: int) -> None:
        """Set the currency rate in units scaled by the decimal point setting."""
        with self._lock:
            self._backend.service.set_exchange_rate(rate_units)

    def read_weight(self) -> int:
        """Read the fixed net weight in grams; an unfixed weight is a device error."""
        with self._lock:
            return self._backend.read_weight()

    def zero(self) -> None:
        """Set the scale's zero point."""
        with self._lock:
            self._backend.zero()

    def tare_current(self) -> None:
        """Set tare by weighing the current load."""
        with self._lock:
            self._backend.tare_current()

    def set_tare(self, grams: int) -> None:
        """Set tare to an exact number of grams."""
        with self._lock:
            self._backend.set_tare(grams)

    def set_price(self, price_minor: int) -> None:
        """Set the current price in minor units without updating the PLU database."""
        with self._lock:
            self._backend.set_price(price_minor)

    def set_quantity(self, quantity: int) -> None:
        with self._lock:
            self._backend.set_quantity(quantity)

    def set_goods_type(self, goods_type: GoodsType) -> None:
        with self._lock:
            self._backend.set_goods_type(goods_type)

    def set_currency_equivalent(self, enabled: bool) -> None:
        with self._lock:
            self._backend.set_currency_equivalent(enabled)

    def select_plu(self, number: int) -> None:
        """Select a product, or pass zero to clear the selection."""
        with self._lock:
            self._backend.select_plu(number)

    def read_weighing(self) -> WeighingData:
        """Read amount, price, and cost. Cost is unavailable after 152/153."""
        with self._lock:
            return self._backend.read_weighing()

    def read_weighing_state(self) -> WeighingState:
        """Read the current amount, tare and weighing flags."""
        with self._lock:
            return self._backend.read_weighing_state()

    def set_prepack(self, enabled: bool) -> None:
        """Toggle the prepacking mode."""
        with self._lock:
            self._backend.set_prepack(enabled)

    def read_summator(self) -> Summator:
        with self._lock:
            return self._backend.read_summator()

    def add_to_summator(self) -> None:
        with self._lock:
            self._backend.add_to_summator()

    def undo_summator(self) -> None:
        """Undo only the last addition."""
        with self._lock:
            self._backend.undo_summator()

    def clear_summator(self) -> None:
        with self._lock:
            self._backend.clear_summator()

    def read_plu_sales_totals(self, number: int) -> PluSalesTotals:
        with self._lock:
            return self._backend.read_plu_sales_totals(number)

    def read_sales_totals(self) -> SalesTotals:
        with self._lock:
            return self._backend.read_sales_totals()

    def clear_sales_totals(self) -> None:
        """Request clearing all sales totals. Use read_mode to track completion."""
        with self._lock:
            self._backend.clear_sales_totals()

    def read_printer_status(self) -> PrinterStatus:
        with self._lock:
            return self._backend.printer.read_printer_status()

    def set_print_mode(self, mode: int) -> None:
        """Set printing to disabled (0), enabled (1), or automatic (2)."""
        with self._lock:
            self._backend.printer.set_print_mode(mode)

    def set_autoprint_threshold(self, grams: int) -> None:
        """Set the automatic printing threshold in grams."""
        with self._lock:
            self._backend.printer.set_autoprint_threshold(grams)

    def set_date_format(self, number: int) -> None:
        """Select DD-MM-YY (0), YY-MM-DD (1), or MM-DD-YY (2)."""
        with self._lock:
            self._backend.printer.set_date_format(number)

    def set_time_format(self, number: int) -> None:
        """Select the 12-hour (0) or 24-hour (1) format."""
        with self._lock:
            self._backend.printer.set_time_format(number)

    def read_print_stock(self) -> int:
        """Read the selected stock: labels (0) or continuous ribbon (1)."""
        with self._lock:
            return self._backend.printer.read_print_stock()

    def set_print_stock(self, mode: int) -> None:
        """Select labels (0) or continuous ribbon (1)."""
        with self._lock:
            self._backend.printer.set_print_stock(mode)

    def read_label_sensor_mode(self) -> int:
        with self._lock:
            return self._backend.printer.read_label_sensor_mode()

    def set_label_sensor_mode(self, mode: int) -> None:
        """Disable checks (0), check each label (1), or check selectively (2)."""
        with self._lock:
            self._backend.printer.set_label_sensor_mode(mode)

    def read_printable_fields(self) -> PrintableField:
        with self._lock:
            return PrintableField(self._backend.printer.read_printable_fields())

    def set_printable_fields(self, fields: PrintableField) -> None:
        """Replace the mask of fields enabled for printing."""
        if not isinstance(fields, PrintableField):
            raise TypeError("fields must be a PrintableField mask")
        with self._lock:
            self._backend.printer.set_printable_fields(fields.value)

    def read_shop_name_line(self, number: int) -> str:
        """Read one of the two shop name lines."""
        with self._lock:
            return self._backend.printer.read_shop_name_line(number)

    def write_shop_name_line(self, number: int, text: str) -> None:
        """Write up to 28 CP1251 bytes to shop name line 1 or 2."""
        with self._lock:
            self._backend.printer.write_shop_name_line(number, text)

    def feed_label(self) -> None:
        """Advance the paper or position the next label."""
        with self._lock:
            self._backend.printer.feed_label()

    def print_label(self) -> PrintedLabel:
        """Print the current product. The device does not log a sale for this command."""
        with self._lock:
            return self._backend.printer.print_label()

    def print_total_label(self) -> PrintResult:
        """Print the current summator as a total label."""
        with self._lock:
            return self._backend.printer.print_total_label()

    def print_test_label(self) -> PrintResult:
        with self._lock:
            return self._backend.printer.print_test_label()

    def print_sales_report(self, number: int = 0) -> PrintResult:
        """Print a general sales report (zero) or a report for a specific PLU."""
        with self._lock:
            return self._backend.printer.print_sales_report(number)

    def read_label_format(self) -> int:
        """Read the globally selected label format."""
        with self._lock:
            return self._backend.printer.read_label_format()

    def set_label_format(self, number: int) -> None:
        with self._lock:
            self._backend.printer.set_label_format(number)

    def read_label_layout(self, number: int) -> LabelLayout:
        """Read the complete basic geometry of format 0 through 14."""
        with self._lock:
            return self._backend.printer.read_label_layout(number)

    def write_label_layout(self, layout: LabelLayout) -> None:
        """Replace the basic geometry of writable format 10 through 14."""
        with self._lock:
            self._backend.printer.write_label_layout(layout)

    def read_extra_label_layout(self, number: int) -> ExtraLabelLayout:
        """Read additional coordinates and the barcode test-line flag."""
        with self._lock:
            return self._backend.printer.read_extra_label_layout(number)

    def write_extra_label_layout(self, layout: ExtraLabelLayout) -> None:
        """Replace the additional coordinates of a user format (10–14)."""
        with self._lock:
            self._backend.printer.write_extra_label_layout(layout)

    def read_label_fonts(self, number: int) -> LabelFonts:
        with self._lock:
            return self._backend.printer.read_label_fonts(number)

    def write_label_fonts(self, fonts: LabelFonts) -> None:
        """Replace all text-element fonts of a user format (10–14)."""
        with self._lock:
            self._backend.printer.write_label_fonts(fonts)

    def read_available_label_fonts(self) -> frozenset[int]:
        with self._lock:
            return self._backend.printer.read_available_label_fonts()

    def read_label_field_lengths(self) -> dict[LabelElement | ExtraLabelElement, int]:
        """Read the fixed-width label fields' lengths in characters."""
        with self._lock:
            return self._backend.printer.read_label_field_lengths()

    def read_label_text(self, number: int) -> str:
        """Read user text from one of the scale's five shared text slots."""
        with self._lock:
            return self._backend.printer.read_label_text(number)

    def write_label_text(self, number: int, text: str) -> None:
        """Write up to 30 CP1251 bytes to a shared text slot (1–5)."""
        with self._lock:
            self._backend.printer.write_label_text(number, text)

    def read_label_image_size(self, number: int) -> LabelImageSize:
        with self._lock:
            return self._backend.printer.read_label_image_size(number)

    def read_label_image_position(self, number: int) -> LabelPosition:
        with self._lock:
            return self._backend.printer.read_label_image_position(number)

    def write_label_image_position(self, number: int, position: LabelPosition) -> None:
        """Set a format-independent position; (0, 0) clears the override."""
        with self._lock:
            self._backend.printer.write_label_image_position(number, position)

    def upload_label_image(
        self, number: int, size: LabelImageSize, pixels: bytes
    ) -> None:
        """Upload packed 1-bit rows, MSB first, at 8 pixels/mm; 1 means black.

        A successful return acknowledges every block. The protocol cannot
        read back image pixels. If a reply is lost, the upload stops.
        """
        with self._lock:
            self._backend.printer.upload_label_image(number, size, pixels)

    def read_barcode_format(self) -> int:
        """Read the global barcode structure number (zero disables the barcode)."""
        with self._lock:
            return self._backend.printer.read_barcode_format()

    def set_barcode_format(self, number: int) -> None:
        with self._lock:
            self._backend.printer.set_barcode_format(number)

    def read_barcode_prefix_type(self) -> int:
        with self._lock:
            return self._backend.printer.read_barcode_prefix_type()

    def set_barcode_prefix_type(self, number: int) -> None:
        """Select global prefix source: scale (0), group (1), goods kind (2), GS1 (3)."""
        with self._lock:
            self._backend.printer.set_barcode_prefix_type(number)

    def read_barcode_prefixes(self) -> BarcodePrefixes:
        with self._lock:
            return self._backend.printer.read_barcode_prefixes()

    def set_barcode_prefix(self, kind: BarcodePrefixKind, value: int) -> None:
        with self._lock:
            self._backend.printer.set_barcode_prefix(kind, value)

    def read_gs1_prefix(self) -> int:
        with self._lock:
            return self._backend.printer.read_gs1_prefix()

    def set_gs1_prefix(self, value: int) -> None:
        with self._lock:
            self._backend.printer.set_gs1_prefix(value)

    def read_gs1_company(self) -> int:
        with self._lock:
            return self._backend.printer.read_gs1_company()

    def set_gs1_company(self, value: int) -> None:
        with self._lock:
            self._backend.printer.set_gs1_company(value)

    def read_ean5_mode(self) -> int:
        with self._lock:
            return self._backend.printer.read_ean5_mode()

    def set_ean5_mode(self, value: int) -> None:
        """Set the EAN-5 add-on: disabled (0), expiry date (1), or weight (2)."""
        with self._lock:
            self._backend.printer.set_ean5_mode(value)

    def read_plu(self, number: int) -> BasicPlu:
        """Read the basic view of a PLU; extended fields are omitted."""
        with self._lock:
            return self._backend.read_plu(number)

    def read_extended_plu(self, number: int) -> ExtendedPlu:
        """Read a PLU in the extended format."""
        with self._lock:
            return self._backend.read_extended_plu(number)

    def write_plu(self, plu: BasicPlu) -> None:
        """Write a basic PLU, which can reset existing extended-only fields."""
        with self._lock:
            self._backend.write_plu(plu)

    def write_extended_plu(self, plu: ExtendedPlu) -> None:
        """Write an extended PLU and require a device acknowledgment."""
        with self._lock:
            self._backend.write_extended_plu(plu)

    def clear_goods_db(self) -> None:
        """Start clearing all PLUs and messages. Poll read_mode for completion."""
        with self._lock:
            self._backend.catalog_admin.clear_goods_db()

    def delete_plu(self, number: int) -> None:
        """Delete a single PLU by number."""
        with self._lock:
            self._backend.catalog_admin.delete_plu(number)

    def set_fast_load(self, enabled: bool) -> None:
        """Toggle the fast loading mode; weighing is suspended while active."""
        with self._lock:
            self._backend.catalog_admin.set_fast_load(enabled)

    def find_plu_by_item_code(self, item_code: int) -> int:
        with self._lock:
            return self._backend.catalog_admin.find_plu_by_item_code(item_code)

    def find_empty_plu(self) -> int:
        with self._lock:
            return self._backend.catalog_admin.find_empty_plu()

    def read_plu_capacity(self) -> int:
        with self._lock:
            return self._backend.catalog_admin.read_plu_capacity()

    def read_message_capacity(self) -> int:
        with self._lock:
            return self._backend.catalog_admin.read_message_capacity()

    def read_message_line_count(self) -> int:
        with self._lock:
            return self._backend.catalog_admin.read_message_line_count()

    def read_name_line_count(self) -> int:
        with self._lock:
            return self._backend.catalog_admin.read_name_line_count()

    def write_name_line_count(self, count: int) -> None:
        with self._lock:
            self._backend.catalog_admin.write_name_line_count(count)

    def write_db_structure(self, structure: int) -> None:
        """Set the layout of an empty catalog without clearing tables or totals."""
        with self._lock:
            self._backend.catalog_admin.write_db_structure(structure)

    def upload_catalog_blocks(
        self, records: Iterable[ExtendedPlu], *, verify: bool = True
    ) -> CatalogUploadResult:
        """Upload extended PLUs in native blocks; read them back by default."""
        entries = list(records)
        if any(not isinstance(record, ExtendedPlu) for record in entries):
            raise TypeError("upload_catalog_blocks requires ExtendedPlu records")
        with self._lock:
            if isinstance(self._backend, DriverBackend):
                return self._backend.upload_catalog_blocks(entries, verify=verify)
            return self._backend.upload_catalog(entries, verify=verify)

    def upload_catalog(
        self, records: Iterable[BasicPlu | ExtendedPlu], *, verify: bool = True
    ) -> CatalogUploadResult:
        """Write and read back distinct PLUs, stopping at the first failed group."""
        entries = list(records)
        with self._lock:
            return self._backend.upload_catalog(entries, verify=verify)

    def read_message_line(self, message_number: int, line_number: int) -> MessageLine:
        """Read one message line by its 1-based message and line numbers."""
        with self._lock:
            return self._backend.read_message_line(message_number, line_number)

    def write_message_line(self, line: MessageLine) -> None:
        """Write one message line; an empty string clears its text."""
        with self._lock:
            self._backend.write_message_line(line)

    def upload_messages(
        self, lines: Iterable[MessageLine], *, verify: bool = True
    ) -> MessageUploadResult:
        """Write distinct lines in blocks of up to eight; read them back by default."""
        entries = list(lines)
        with self._lock:
            return self._backend.upload_messages(entries, verify=verify)
