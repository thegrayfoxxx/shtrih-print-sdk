"""Adapt AddIn.DrvLP results to the SDK's shared models."""

from collections.abc import Iterable
from dataclasses import asdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from ._bridge import DriverBridge
from ._catalog_admin import DriverCatalogAdmin
from ._messages import EncodedMessage, encode_message, message_address, upload_messages
from ._operator import DriverOperator
from ._plu import decode_basic, decode_extended, encode_number, encode_plu
from ._printing import DRIVER_PRINT_OPERATIONS, DriverPrinter
from ._service import DriverService
from ._settings import DriverSettings
from ._upload import catalog_chunks, prepare_catalog
from ._weighing import DISPLAY_SIZE, DISPLAY_WARNINGS, boolean_byte, decode_display
from ._wire import BLOCK_REJECTION_CODES, driver_wire_data, wire_integer
from .catalog import CatalogEntryResult, CatalogEntryStatus, CatalogUploadResult
from .config import BAUD_RATES, DriverConfig, DriverSerialConfig
from .errors import (
    DeviceError,
    DriverError,
    OutcomeUnknownError,
    ResponseTimeoutError,
)
from .messages import MessageLine, MessageUploadResult
from .plu import BasicPlu, ExtendedPlu, PluDate
from .status import DeviceIdentification, ScaleMode, ScaleStatus
from .weighing import (
    GoodsType,
    PluSalesTotals,
    SalesTotals,
    Summator,
    WeighingData,
    WeighingState,
)


class DriverBackend:
    def __init__(self, config: DriverConfig | DriverSerialConfig) -> None:
        self._config = config
        self._bridge = DriverBridge(config.bridge_timeout)
        self._opened = False
        self._closed = False
        self.printer = DriverPrinter(self._call_connected)
        self.settings = DriverSettings(self._call_connected)
        self.catalog_admin = DriverCatalogAdmin(self._call_connected)
        self.operator = DriverOperator(self._call_connected)
        self.service = DriverService(
            self._call_connected, serial=isinstance(config, DriverSerialConfig)
        )

    def _call_connected(
        self, operation: str, *, modifying: bool = False, **fields: object
    ) -> tuple[int, dict[str, Any]]:
        self.open()
        return self._call(operation, modifying=modifying, **fields)

    def open(self) -> None:
        if self._closed:
            raise DriverError("driver session is closed")
        if self._opened:
            return
        config = self._config
        fields: dict[str, object]
        if isinstance(config, DriverSerialConfig):
            fields = {
                "com_number": config.com_number,
                "baud_code": BAUD_RATES.index(config.baudrate),
                "timeout_ms": config.timeout_ms,
            }
        else:
            fields = {
                "host": config.host,
                "port": config.port,
                "local_port": config.local_port,
                "timeout_ms": round(config.timeout * 1000),
            }
        self._bridge.start()
        try:
            self._call(
                "open",
                modifying=False,
                password=int(config.admin_password),
                special_password=config.special_password,
                **fields,
            )
        except BaseException:
            self._bridge.close()
            raise
        self._opened = True

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        disconnected = False
        try:
            if self._opened and self._bridge.running:
                self._call("close")
                disconnected = True
        finally:
            self._bridge.close(graceful=disconnected)

    def _call(
        self, operation: str, *, modifying: bool = False, **fields: object
    ) -> tuple[int, dict[str, Any]]:
        try:
            reply = self._bridge.request(operation, **fields)
            code = reply["code"]
            if reply.get("before_write"):
                modifying = False
            if "fault" in reply:
                raise DriverError(f"{operation}: {reply['fault']}", code=code)
            if code < 0:
                if code == -1:
                    self._bridge.close()
                elif code in (-20, -19, -18, -15, -13, -9):
                    modifying = False
                raise DriverError(
                    f"{operation}: driver result {code} ({reply.get('description', '')})",
                    code=code,
                )
            warning = (
                operation == "read_status"
                and code in (165, 168)
                or operation == "read_weighing"
                and code in DISPLAY_WARNINGS
                or operation in DRIVER_PRINT_OPERATIONS
                and code == 9
            )
            if code and not warning:
                data = b""
                if operation == "upload_messages":
                    data = (
                        driver_wire_data(reply.get("wire_response"), 0x59, code, 3)
                        or b""
                    )
                elif operation == "upload_catalog_block":
                    data = (
                        driver_wire_data(reply.get("wire_response"), 0x55, code, 2)
                        or b""
                    )
                raise DeviceError(operation, code, reply.get("description"), data=data)
            values = reply.get("values")
            if not isinstance(values, dict):
                raise DriverError(
                    f"{operation}: driver bridge omitted the result fields"
                )
            return code, values
        except (DriverError, ResponseTimeoutError) as exc:
            if not self._bridge.running:
                self._closed = True
            if modifying:
                self._bridge.close()
                self._closed = True
                raise OutcomeUnknownError(operation, exc) from exc
            raise

    def identify(self) -> DeviceIdentification:
        self.open()
        _, values = self._call("identify")
        return DeviceIdentification(
            device_type=values["UMajorType"],
            device_subtype=values["UMinorType"],
            protocol_major=values["UMajorProtocolVersion"],
            protocol_minor=values["UMinorProtocolVersion"],
            model=values["UModel"],
            language=values["UCodePage"],
            raw_name=b"",
            unicode_name=values["UDescription"],
        )

    def read_weight(self) -> int:
        self.open()
        _, values = self._call("read_weight")
        return _scaled(values["Weight"], 3)

    def read_mode(self) -> ScaleMode:
        self.open()
        _, v = self._call("read_mode")
        return ScaleMode(mode_flags=v["Mode"], submode_flags=v["AdvancedMode"])

    def zero(self) -> None:
        self._modify("zero")

    def tare_current(self) -> None:
        self._modify("tare_current")

    def set_tare(self, grams: int) -> None:
        self._modify("set_tare", grams=wire_integer("tare grams", grams, 32767))

    def set_price(self, price_minor: int) -> None:
        self._modify(
            "set_price", price_minor=wire_integer("price_minor", price_minor, 999999)
        )

    def set_quantity(self, quantity: int) -> None:
        self._modify("set_quantity", quantity=wire_integer("quantity", quantity, 99))

    def set_goods_type(self, goods_type: GoodsType) -> None:
        if not isinstance(goods_type, GoodsType):
            raise TypeError("goods_type must be a GoodsType")
        self._modify("set_goods_type", goods_type=int(goods_type))

    def set_currency_equivalent(self, enabled: bool) -> None:
        self._modify(
            "set_currency_equivalent", enabled=boolean_byte("enabled", enabled)
        )

    def select_plu(self, number: int) -> None:
        self._modify("select_plu", number=wire_integer("number", number, 65535))

    def read_weighing(self) -> WeighingData:
        self.open()
        code, v = self._call("read_weighing")
        if code:
            data = driver_wire_data(v.get("Output"), 0x39, code, DISPLAY_SIZE)
            if data is None:
                raise DeviceError("read_weighing", code)
            return decode_display(data, code)
        point = v["DriverPointPosition"]
        return WeighingData(
            goods_type=v["GoodsType"],
            amount=v["Quantity"] if v["GoodsType"] else _scaled(v["Weight"], 3),
            price_minor=_scaled(v["Price"], point),
            cost_minor=_scaled(v["Cost"], point),
            result_code=0,
        )

    def read_weighing_state(self) -> WeighingState:
        self.open()
        _, v = self._call("read_weighing_state")
        return WeighingState(
            goods_type=v["GoodsType"],
            amount=v["Quantity"] if v["GoodsType"] else _scaled(v["Weight"], 3),
            tare_grams=_scaled(v["Tare"], 3),
            flags=v["WeightDeviceMode"],
        )

    def set_prepack(self, enabled: bool) -> None:
        self._modify("set_prepack", enabled=boolean_byte("enabled", enabled))

    def read_summator(self) -> Summator:
        self.open()
        _, v = self._call("read_summator")
        return Summator(
            total_minor=_scaled(v["sSum"], v["DriverPointPosition"]),
            amount=v["sWeight"],
            operations=v["sSalesCount"],
        )

    def add_to_summator(self) -> None:
        self._modify("add_to_summator")

    def undo_summator(self) -> None:
        self._modify("undo_summator")

    def clear_summator(self) -> None:
        self._modify("clear_summator")

    def read_plu_sales_totals(self, number: int) -> PluSalesTotals:
        wire_integer("number", number, 65535, minimum=1)
        self.open()
        _, v = self._call("read_plu_sales_totals", number=number)
        return PluSalesTotals(
            plu_number=number,
            total_minor=_scaled(v["TotalSum"], v["DriverPointPosition"]),
            amount=v["TotalWeight"],
            sales_count=v["TotalSalesCount"],
        )

    def read_sales_totals(self) -> SalesTotals:
        self.open()
        _, v = self._call("read_sales_totals")
        point = v["DriverPointPosition"]
        return SalesTotals(
            unlisted_weight_minor=_scaled(v["TotalSumWeightGoods"], point),
            unlisted_piece_minor=_scaled(v["TotalSumPieceGoods"], point),
            catalog_minor=_scaled(v["TotalSumAllPLU"], point),
        )

    def clear_sales_totals(self) -> None:
        self._modify("clear_sales_totals")

    def _modify(self, operation: str, **fields: object) -> None:
        self.open()
        self._call(operation, modifying=True, **fields)

    def read_status(self) -> ScaleStatus:
        self.open()
        code, v = self._call("read_status")
        point = v["PointPosition"]
        clock = datetime.fromisoformat(v["Time"]) if code != 165 else None
        return ScaleStatus(
            result_code=code,
            firmware_version=v["VersionLP"],
            hardware_variant=v["Embodiment"],
            firmware_date=_date_fields(v["DateLP"]),
            plu_capacity=v["PLUCount"] if code != 168 else None,
            message_capacity=v["MessagesCount"] if code != 168 else None,
            lines_per_message=v["StringsCountInMessage"] if code != 168 else None,
            maximum_kg=v["WeightLimit"],
            division_flags=v["Discreteness"],
            scale_number=v["ScalesNumber"],
            label_number=v["LabelNumber"],
            mode_flags=v["Mode"],
            submode_flags=v["AdvancedMode"],
            keyboard_flags=v["KeyboardMode"],
            current_date=_date_fields(v["Date"]) if code != 165 else None,
            current_time=(clock.hour, clock.minute, clock.second) if clock else None,
            date_format=v["DateFormat"],
            time_format=v["TimeFormat"],
            decimal_places=point,
            prepack_enabled=bool(v["PackagingON"]),
            sound_enabled=bool(v["SoundON"]),
            print_mode=v["PrintMode"],
            autoprint_threshold_grams=_scaled(v["AutoprintWeight"], 3),
            printer_flags=v["PrinterMode"],
            weighing_flags=v["WeightDeviceMode"],
            amount=v["Quantity"] if v["GoodsType"] else _scaled(v["Weight"], 3),
            tare_grams=_scaled(v["Tare"], 3),
            price_minor=_scaled(v["Price"], point),
            cost_minor=_scaled(v["Cost"], point),
            selected_plu=v["CurPLU"],
            goods_type=v["GoodsType"],
            currency_enabled=bool(v["CurrEquivOn"]),
            exchange_rate_units=_scaled(v["CurrencyCourse"], point),
            currency_equivalent_minor=_scaled(v["CurrEquiv"], point),
            accumulated_cost_minor=_scaled(v["sSum"], point),
            accumulated_amount=v["sWeight"],
            purchase_count=v["sSalesCount"],
            ethernet_collisions=v["Collision"],
            ethernet_late_collisions=v["LateCollision"],
            display_type=0,
        )

    def read_plu(self, number: int) -> BasicPlu:
        encode_number(number)
        self.open()
        _, values = self._call("read_plu", number=number)
        return BasicPlu(
            **_plu_fields(number, values), image_number=values["PictureNumber"]
        )

    def read_extended_plu(self, number: int) -> ExtendedPlu:
        encode_number(number)
        self.open()
        _, values = self._call("read_extended_plu", number=number)
        return ExtendedPlu(
            **_plu_fields(number, values),
            image_mask=values["PictureNumber"],
            label_format=values["LabelFormat"],
            barcode_format=values["BCFormat"],
            prefix_type=values["PrefixBCType"],
            piece_goods=bool(values["GoodsType"]),
            expiry_date=_plu_date(values["ExpiryDate"]),
        )

    def write_plu(self, plu: BasicPlu) -> None:
        if not isinstance(plu, BasicPlu):
            raise TypeError("write_plu requires a BasicPlu")
        encode_plu(plu)
        self._write_plu(plu)

    def read_message_line(self, message_number: int, line_number: int) -> MessageLine:
        message_address(message_number, line_number)
        self.open()
        _, values = self._call(
            "read_message_line",
            message_number=message_number,
            line_number=line_number,
        )
        text = values.get("MessageString")
        if text is not None and not isinstance(text, str):
            raise DriverError("read_message_line: invalid driver text")
        return MessageLine(
            message_number=message_number,
            line_number=line_number,
            text=(text or "").split("\0", 1)[0].rstrip(" "),
        )

    def write_message_line(self, line: MessageLine) -> None:
        encode_message(line)
        self.open()
        self._call("write_message_line", modifying=True, line=asdict(line))

    def upload_messages(
        self, lines: Iterable[MessageLine], *, verify: bool = True
    ) -> MessageUploadResult:
        return upload_messages(
            lines, self._write_message_block, self.read_message_line if verify else None
        )

    def _write_message_block(self, chunk: list[EncodedMessage]) -> None:
        self.open()
        self._call(
            "upload_messages",
            modifying=True,
            lines=[asdict(record.line) for record in chunk],
        )

    def write_extended_plu(self, plu: ExtendedPlu) -> None:
        if not isinstance(plu, ExtendedPlu):
            raise TypeError("write_extended_plu requires an ExtendedPlu")
        _check_expiry_date(plu)
        encode_plu(plu)
        self._write_plu(plu)

    def _write_plu(self, plu: BasicPlu | ExtendedPlu) -> None:
        self.open()
        operation = (
            "write_extended_plu" if isinstance(plu, ExtendedPlu) else "write_plu"
        )
        self._call(operation, modifying=True, record=asdict(plu))

    def upload_catalog(
        self, records: Iterable[BasicPlu | ExtendedPlu], *, verify: bool = True
    ) -> CatalogUploadResult:
        entries = list(records)
        for record in entries:
            if isinstance(record, ExtendedPlu):
                _check_expiry_date(record)
        prepared = [encode_plu(record) for record in entries]
        if len({record.number for record in prepared}) != len(prepared):
            raise ValueError("catalog contains duplicate PLU numbers")
        results: list[CatalogEntryResult] = []
        success = (
            CatalogEntryStatus.VERIFIED if verify else CatalogEntryStatus.ACKNOWLEDGED
        )
        for plu, encoded in zip(entries, prepared, strict=True):
            decode = decode_extended if encoded.extended else decode_basic
            expected = decode(encoded.number, encoded.data) if verify else None
            result = self._upload_entry(plu, expected)
            results.append(result)
            if result.status is not success:
                results.extend(
                    CatalogEntryResult(item.number, CatalogEntryStatus.NOT_SENT)
                    for item in entries[len(results) :]
                )
                break
        return CatalogUploadResult(tuple(results))

    def _upload_entry(
        self, plu: BasicPlu | ExtendedPlu, expected: BasicPlu | ExtendedPlu | None
    ) -> CatalogEntryResult:
        try:
            self._write_plu(plu)
        except OutcomeUnknownError as exc:
            return CatalogEntryResult(plu.number, CatalogEntryStatus.UNKNOWN, exc)
        except DeviceError as exc:
            return CatalogEntryResult(plu.number, CatalogEntryStatus.REJECTED, exc)
        except (DriverError, ResponseTimeoutError) as exc:
            return CatalogEntryResult(plu.number, CatalogEntryStatus.NOT_SENT, exc)
        if expected is None:
            return CatalogEntryResult(plu.number, CatalogEntryStatus.ACKNOWLEDGED)
        return self._verify_entry(expected)

    def upload_catalog_blocks(
        self, entries: list[ExtendedPlu], *, verify: bool = True
    ) -> CatalogUploadResult:
        for record in entries:
            _check_expiry_date(record)
        prepared = prepare_catalog(entries)
        by_number = {record.number: record for record in entries}
        results: list[CatalogEntryResult] = []
        success = (
            CatalogEntryStatus.VERIFIED if verify else CatalogEntryStatus.ACKNOWLEDGED
        )
        for chunk in catalog_chunks(prepared):
            records = [by_number[record.number] for record in chunk]
            remaining: list[CatalogEntryResult] = []
            accepted = len(chunk)
            try:
                self.open()
                self._call(
                    "upload_catalog_block",
                    modifying=True,
                    records=[asdict(record) for record in records],
                )
            except OutcomeUnknownError as exc:
                accepted = 0
                remaining = [
                    CatalogEntryResult(record.number, CatalogEntryStatus.UNKNOWN, exc)
                    for record in records
                ]
            except (DriverError, ResponseTimeoutError) as exc:
                accepted = 0
                remaining = [
                    CatalogEntryResult(record.number, CatalogEntryStatus.NOT_SENT, exc)
                    for record in records
                ]
            except DeviceError as exc:
                failed_at = next(
                    (
                        index
                        for index, record in enumerate(chunk)
                        if record.address == exc.data
                    ),
                    None,
                )
                if failed_at is None:
                    accepted = 0
                    status = (
                        CatalogEntryStatus.REJECTED
                        if exc.data in (b"", b"\0\0")
                        and exc.code in BLOCK_REJECTION_CODES
                        else CatalogEntryStatus.UNKNOWN
                    )
                    remaining = [
                        CatalogEntryResult(record.number, status, exc)
                        for record in records
                    ]
                else:
                    accepted = failed_at
                    remaining = [
                        CatalogEntryResult(
                            records[failed_at].number, CatalogEntryStatus.REJECTED, exc
                        )
                    ]
                    remaining.extend(
                        CatalogEntryResult(record.number, CatalogEntryStatus.SKIPPED)
                        for record in records[failed_at + 1 :]
                    )
            if verify:
                written = [
                    self._verify_entry(decode_extended(record.number, record.data))
                    for record in chunk[:accepted]
                ]
            else:
                written = [
                    CatalogEntryResult(record.number, CatalogEntryStatus.ACKNOWLEDGED)
                    for record in chunk[:accepted]
                ]
            results.extend(written)
            results.extend(remaining)
            if remaining or any(result.status is not success for result in written):
                results.extend(
                    CatalogEntryResult(record.number, CatalogEntryStatus.NOT_SENT)
                    for record in entries[len(results) :]
                )
                break
        return CatalogUploadResult(tuple(results))

    def _verify_entry(self, expected: BasicPlu | ExtendedPlu) -> CatalogEntryResult:
        number = expected.number
        try:
            actual = (
                self.read_extended_plu(number)
                if isinstance(expected, ExtendedPlu)
                else self.read_plu(number)
            )
        except DeviceError as exc:
            return CatalogEntryResult(
                number, CatalogEntryStatus.VERIFICATION_FAILED, exc
            )
        except (DriverError, ResponseTimeoutError) as exc:
            return CatalogEntryResult(number, CatalogEntryStatus.ACKNOWLEDGED, exc)
        status = (
            CatalogEntryStatus.VERIFIED
            if actual == expected
            else CatalogEntryStatus.VERIFICATION_FAILED
        )
        return CatalogEntryResult(number, status)


def _scaled(value: object, places: int) -> int:
    return int(
        Decimal(str(value)).scaleb(places).to_integral_value(rounding=ROUND_HALF_UP)
    )


def _date_fields(value: str) -> tuple[int, int, int]:
    date = datetime.fromisoformat(value)
    return date.day, date.month, date.year % 100


def _plu_date(value: str | None) -> PluDate | None:
    if value is None:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.year < 1900 or (parsed.day, parsed.month, parsed.year % 100) == (1, 1, 1):
        return None
    return PluDate(day=parsed.day, month=parsed.month, year=parsed.year % 100)


def _check_expiry_date(plu: ExtendedPlu) -> None:
    if plu.expiry_date == PluDate(day=1, month=1, year=1):
        raise ValueError("the driver reserves expiry date 01.01.01 to mean no date")


def _plu_fields(number: int, v: dict[str, Any]) -> dict[str, Any]:
    group = v["GroupCode"]
    if v["UseGroupCodeAsProp"] == 1:
        date = _plu_date(v["ManufacturedDate"])
        group = date.packed if date is not None else 0
    return {
        "number": number,
        "item_code": v["ItemCode"],
        "name": (v["NameFirst"] or "").split("\0", 1)[0].rstrip(" "),
        "second_name": (v["NameSecond"] or "").split("\0", 1)[0].rstrip(" "),
        "price_minor": _scaled(v["Price"], v["DriverPointPosition"]),
        "tare_grams": _scaled(v["Tare"], 3),
        "shelf_life_days": v["ShelfLife"],
        "message_number": v["MessageNumber"],
        "group_code_or_date": group,
        "rostest": (v["ROSTEST"] or "").split("\0", 1)[0].rstrip(" "),
    }
