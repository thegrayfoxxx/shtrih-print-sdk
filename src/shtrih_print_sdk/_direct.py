"""Direct backend for UDP and RS-232C."""

from collections.abc import Iterable
from struct import pack, unpack

from ._catalog_admin import DirectCatalogAdmin
from ._messages import (
    MESSAGE_WIDTH,
    EncodedMessage,
    decode_message,
    encode_message,
    message_address,
    upload_messages,
)
from ._operator import DirectOperator
from ._plu import (
    BASIC_SIZE,
    EXTENDED_SIZE,
    EncodedPlu,
    decode_basic,
    decode_extended,
    encode_number,
    encode_plu,
)
from ._printing import DirectPrinter
from ._serial import SerialSession
from ._service import DirectService
from ._settings import DirectSettings
from ._status import STATUS_SIZE, decode_identification, decode_status
from ._udp import UdpSession
from ._upload import prepare_catalog, upload_catalog
from ._weighing import DISPLAY_SIZE, DISPLAY_WARNINGS, boolean_byte, decode_display
from ._wire import DirectSession, wire_integer
from .catalog import CatalogUploadResult
from .config import ExchangeRateEncoding, SerialConfig, UdpConfig
from .errors import DeviceError
from .messages import MessageLine, MessageUploadResult
from .plu import BasicPlu, ExtendedPlu
from .status import DeviceIdentification, ScaleMode, ScaleStatus
from .weighing import (
    GoodsType,
    PluSalesTotals,
    SalesTotals,
    Summator,
    WeighingData,
    WeighingState,
)


class DirectBackend:
    def __init__(self, config: UdpConfig | SerialConfig) -> None:
        self._session: DirectSession = (
            UdpSession(config)
            if isinstance(config, UdpConfig)
            else SerialSession(config)
        )
        self._admin_password = config.admin_password.encode("ascii")
        self._special_password = config.special_password.encode("ascii")
        self._float_exchange_rate = (
            config.exchange_rate_encoding is ExchangeRateEncoding.FLOAT32
        )
        self.printer = DirectPrinter(
            self._session, self._admin_password, self._special_password
        )
        self.settings = DirectSettings(self._session, self._admin_password)
        self.catalog_admin = DirectCatalogAdmin(self._session, self._admin_password)
        self.operator = DirectOperator(
            self._session, self._admin_password, self._special_password
        )
        self.service = DirectService(
            self._session,
            self._admin_password,
            serial=isinstance(config, SerialConfig),
            rate_places=self._read_rate_places if self._float_exchange_rate else None,
        )

    def _read_rate_places(self) -> int:
        return self.read_status().decimal_places

    def open(self) -> None:
        self._session.open()

    def close(self) -> None:
        """Close the current session permanently."""
        self._session.close()

    def identify(self) -> DeviceIdentification:
        """Read the device type, model, name, and protocol version."""
        data = self._session.exchange("identify", 0xFC, reply_size=None)
        return decode_identification(data)

    def read_status(self) -> ScaleStatus:
        """Read status without a password, including documented warning replies."""
        try:
            data = self._session.exchange(
                "read_status",
                0x11,
                reply_size=STATUS_SIZE,
                error_sizes=(0, STATUS_SIZE),
            )
        except DeviceError as exc:
            if exc.code not in (165, 168) or len(exc.data) != STATUS_SIZE:
                raise
            return decode_status(
                exc.data, exc.code, float_exchange_rate=self._float_exchange_rate
            )
        return decode_status(data, 0, float_exchange_rate=self._float_exchange_rate)

    def read_mode(self) -> ScaleMode:
        data = self._session.exchange("read_mode", 0x12, reply_size=3)
        mode, submode = unpack("<HB", data)
        return ScaleMode(mode_flags=mode, submode_flags=submode)

    def read_weight(self) -> int:
        """Read the fixed net weight in grams; an unfixed weight is a device error."""
        data = self._session.exchange(
            "read_weight", 0x38, self._admin_password, reply_size=2
        )
        (grams,) = unpack("<h", data)
        return grams

    def zero(self) -> None:
        self._session.exchange(
            "zero", 0x30, self._special_password, reply_size=0, modifying=True
        )

    def tare_current(self) -> None:
        self._session.exchange(
            "tare_current", 0x31, self._special_password, reply_size=0, modifying=True
        )

    def set_tare(self, grams: int) -> None:
        wire_integer("tare grams", grams, 32767)
        self._session.exchange(
            "set_tare",
            0x32,
            self._special_password + pack("<h", grams),
            reply_size=0,
            modifying=True,
        )

    def set_price(self, price_minor: int) -> None:
        price = wire_integer("price_minor", price_minor, 999999)
        self._modify("set_price", 0x33, pack("<I", price))

    def set_quantity(self, quantity: int) -> None:
        self._modify(
            "set_quantity", 0x34, bytes((wire_integer("quantity", quantity, 99),))
        )

    def set_goods_type(self, goods_type: GoodsType) -> None:
        if not isinstance(goods_type, GoodsType):
            raise TypeError("goods_type must be a GoodsType")
        self._modify("set_goods_type", 0x35, bytes((goods_type,)))

    def set_currency_equivalent(self, enabled: bool) -> None:
        self._modify(
            "set_currency_equivalent", 0x36, bytes((boolean_byte("enabled", enabled),))
        )

    def select_plu(self, number: int) -> None:
        payload = pack("<H", wire_integer("number", number, 65535))
        self._session.exchange(
            "select_plu",
            0x37,
            self._special_password + payload,
            reply_size=0,
            modifying=True,
        )

    def read_weighing(self) -> WeighingData:
        try:
            data = self._session.exchange(
                "read_weighing",
                0x39,
                self._admin_password,
                reply_size=DISPLAY_SIZE,
                error_sizes=(0, DISPLAY_SIZE),
            )
        except DeviceError as exc:
            if exc.code not in DISPLAY_WARNINGS or len(exc.data) != DISPLAY_SIZE:
                raise
            return decode_display(exc.data, exc.code)
        return decode_display(data, 0)

    def read_weighing_state(self) -> WeighingState:
        data = self._session.exchange(
            "read_weighing_state", 0x3A, self._admin_password, reply_size=6
        )
        flags, amount, tare, goods_type = unpack("<BhhB", data)
        return WeighingState(
            flags=flags, amount=amount, tare_grams=tare, goods_type=goods_type
        )

    def set_prepack(self, enabled: bool) -> None:
        self._modify("set_prepack", 0x29, bytes((boolean_byte("enabled", enabled),)))

    def read_summator(self) -> Summator:
        data = self._session.exchange(
            "read_summator", 0xE0, self._admin_password, reply_size=7
        )
        total, amount, operations = unpack("<IHB", data)
        return Summator(total_minor=total, amount=amount, operations=operations)

    def add_to_summator(self) -> None:
        self._modify("add_to_summator", 0xE1)

    def undo_summator(self) -> None:
        self._modify("undo_summator", 0xE2)

    def clear_summator(self) -> None:
        self._modify("clear_summator", 0xE3)

    def read_plu_sales_totals(self, number: int) -> PluSalesTotals:
        data = self._session.exchange(
            "read_plu_sales_totals",
            0x60,
            self._admin_password + encode_number(number),
            reply_size=10,
        )
        total, amount, count = unpack("<IIH", data)
        return PluSalesTotals(
            plu_number=number, total_minor=total, amount=amount, sales_count=count
        )

    def read_sales_totals(self) -> SalesTotals:
        data = self._session.exchange(
            "read_sales_totals", 0x61, self._admin_password, reply_size=12
        )
        weight, piece, catalog = unpack("<III", data)
        return SalesTotals(
            unlisted_weight_minor=weight,
            unlisted_piece_minor=piece,
            catalog_minor=catalog,
        )

    def clear_sales_totals(self) -> None:
        self._modify("clear_sales_totals", 0x19)

    def _modify(self, operation: str, command: int, payload: bytes = b"") -> None:
        self._session.exchange(
            operation,
            command,
            self._admin_password + payload,
            reply_size=0,
            modifying=True,
        )

    def read_plu(self, number: int) -> BasicPlu:
        """Read the basic view of a PLU; extended fields are omitted."""
        address = encode_number(number)
        data = self._session.exchange(
            "read_plu", 0x51, self._admin_password + address, reply_size=BASIC_SIZE
        )
        return decode_basic(number, data)

    def read_extended_plu(self, number: int) -> ExtendedPlu:
        """Read a PLU in the extended format."""
        address = encode_number(number)
        data = self._session.exchange(
            "read_extended_plu",
            0x58,
            self._admin_password + address,
            reply_size=EXTENDED_SIZE,
        )
        return decode_extended(number, data)

    def write_plu(self, plu: BasicPlu) -> None:
        """Write via 50h, which can reset any existing extended-only fields."""
        if not isinstance(plu, BasicPlu):
            raise TypeError("write_plu requires a BasicPlu")
        self._write("write_plu", 0x50, encode_plu(plu))

    def read_message_line(self, message_number: int, line_number: int) -> MessageLine:
        address = message_address(message_number, line_number)
        payload = self._session.exchange(
            "read_message_line",
            0x53,
            self._admin_password + address,
            reply_size=MESSAGE_WIDTH,
        )
        return decode_message(message_number, line_number, payload)

    def write_message_line(self, line: MessageLine) -> None:
        encoded = encode_message(line)
        self._session.exchange(
            "write_message_line",
            0x52,
            self._admin_password + encoded.address + encoded.data,
            reply_size=0,
            modifying=True,
        )

    def upload_messages(
        self, lines: Iterable[MessageLine], *, verify: bool = True
    ) -> MessageUploadResult:
        return upload_messages(
            lines, self._write_message_block, self.read_message_line if verify else None
        )

    def _write_message_block(self, chunk: list[EncodedMessage]) -> None:
        payload = b"".join(record.address + record.data for record in chunk)
        self._session.exchange(
            "upload_messages",
            0x59,
            self._admin_password + bytes((len(chunk),)) + payload,
            reply_size=3,
            error_sizes=(0, 3),
            modifying=True,
        )

    def write_extended_plu(self, plu: ExtendedPlu) -> None:
        """Write an extended PLU and require a device acknowledgment."""
        if not isinstance(plu, ExtendedPlu):
            raise TypeError("write_extended_plu requires an ExtendedPlu")
        self._write("write_extended_plu", 0x57, encode_plu(plu))

    def _write(self, operation: str, command: int, record: EncodedPlu) -> None:
        self._session.exchange(
            operation,
            command,
            self._admin_password + record.address + record.data,
            reply_size=0,
            modifying=True,
        )

    def upload_catalog(
        self, records: Iterable[BasicPlu | ExtendedPlu], *, verify: bool = True
    ) -> CatalogUploadResult:
        """Write and read back distinct PLUs in input order.

        All records are validated before sending. Consecutive extended records are
        written in blocks of up to six. No subsequent block is sent after a failed
        write or read-back; the result includes an outcome for every input record.
        Basic records are written via 50h and can reset extended-only fields.
        """
        return upload_catalog(
            self._session, self._admin_password, prepare_catalog(records), verify=verify
        )
