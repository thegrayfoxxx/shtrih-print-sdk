import socket
import unittest
from collections.abc import Callable
from queue import Empty, Queue
from struct import pack
from threading import Event, Thread
from typing import Any, cast

from shtrih_print_emulator.scale import Scale
from shtrih_print_emulator.udp import UdpProtocol

from shtrih_print_sdk._operator import (
    ADVERTISEMENT_SIZE,
    DISPLAY_CURRENCY_SYMBOL_SIZE,
    LABEL_HEADER_SIZE,
    PRINT_CURRENCY_SYMBOL_SIZE,
    DirectOperator,
    DriverOperator,
    FunctionKey,
    HotkeyFunction,
    HotkeyValue,
)
from shtrih_print_sdk._udp import UdpSession
from shtrih_print_sdk._wire import encode_text
from shtrih_print_sdk.config import UdpConfig
from shtrih_print_sdk.errors import DeviceError, DriverError


class RecordingSession:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.responses: dict[str, bytes] = {}

    def exchange(
        self,
        operation: str,
        command: int,
        payload: bytes = b"",
        *,
        reply_size: int | None,
        error_sizes: tuple[int, ...] = (0,),
        modifying: bool = False,
    ) -> bytes:
        self.calls.append(
            {
                "operation": operation,
                "command": command,
                "payload": payload,
                "reply_size": reply_size,
                "error_sizes": error_sizes,
                "modifying": modifying,
            }
        )
        return self.responses.get(operation, b"")

    def open(self) -> object:
        return None

    def close(self) -> None:
        pass

    def last(self) -> dict[str, object]:
        return self.calls[-1]


def _text(value: str, size: int) -> bytes:
    return encode_text("text", value, size).ljust(size, b"\0")


class DirectOperatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.session = RecordingSession()
        self.operator = DirectOperator(self.session, b"0030", b"ABCD")

    def test_keyboard_commands_use_the_documented_passwords(self) -> None:
        self.operator.emulate_key(0x11)
        call = self.session.last()
        self.assertEqual(call["operation"], "emulate_key")
        self.assertEqual(call["command"], 0x08)
        self.assertEqual(call["payload"], b"ABCD\x11")
        self.assertEqual(call["reply_size"], 0)
        self.assertTrue(call["modifying"])

        self.operator.set_keyboard_lock(True)
        call = self.session.last()
        self.assertEqual(call["operation"], "set_keyboard_lock")
        self.assertEqual(call["command"], 0x09)
        self.assertEqual(call["payload"], b"0030\x01")
        self.assertTrue(call["modifying"])

        self.operator.set_keyboard_lock(False)
        self.assertEqual(self.session.last()["payload"], b"0030\x00")

        with self.assertRaises(ValueError):
            self.operator.set_keyboard_lock(cast(Any, 1))
        with self.assertRaises(ValueError):
            self.operator.emulate_key(256)

    def test_label_headers_are_fixed_width_cp1251_text(self) -> None:
        normal = "Заголовок"
        total = "Итоговая"
        self.session.responses["read_label_header"] = _text(normal, LABEL_HEADER_SIZE)
        self.session.responses["read_total_label_header"] = _text(
            total, LABEL_HEADER_SIZE
        )

        self.assertEqual(self.operator.read_label_header(), normal)
        call = self.session.last()
        self.assertEqual(call["command"], 0x90)
        self.assertEqual(call["payload"], b"0030")
        self.assertEqual(call["reply_size"], LABEL_HEADER_SIZE)

        self.assertEqual(self.operator.read_total_label_header(), total)
        self.assertEqual(self.session.last()["command"], 0x92)

        self.operator.write_label_header(normal)
        call = self.session.last()
        self.assertEqual(call["operation"], "write_label_header")
        self.assertEqual(call["command"], 0x91)
        self.assertEqual(call["payload"], b"0030" + _text(normal, LABEL_HEADER_SIZE))
        self.assertTrue(call["modifying"])

        self.operator.write_total_label_header(total)
        self.assertEqual(self.session.last()["command"], 0x93)

        with self.assertRaises(ValueError):
            self.operator.write_label_header("x" * (LABEL_HEADER_SIZE + 1))
        with self.assertRaises(ValueError):
            self.operator.write_label_header("a\0b")

    def test_advertisement_and_urgent_message(self) -> None:
        advertisement = "Реклама"
        self.session.responses["read_advertisement"] = _text(
            advertisement, ADVERTISEMENT_SIZE
        )

        self.assertEqual(self.operator.read_advertisement(), advertisement)
        call = self.session.last()
        self.assertEqual(call["command"], 0x96)
        self.assertEqual(call["reply_size"], ADVERTISEMENT_SIZE)

        self.operator.write_advertisement(advertisement)
        call = self.session.last()
        self.assertEqual(call["operation"], "write_advertisement")
        self.assertEqual(call["command"], 0x97)
        self.assertEqual(
            call["payload"], b"0030" + _text(advertisement, ADVERTISEMENT_SIZE)
        )

        self.operator.show_urgent_message("Срочно")
        call = self.session.last()
        self.assertEqual(call["operation"], "show_urgent_message")
        self.assertEqual(call["command"], 0x98)
        self.assertEqual(call["payload"], b"0030" + _text("Срочно", ADVERTISEMENT_SIZE))
        self.assertTrue(call["modifying"])

    def test_hotkeys_preserve_the_raw_function_code_and_value(self) -> None:
        self.session.responses["read_hotkey"] = pack(
            "<BI", HotkeyFunction.SET_PRICE, 12345
        )
        hotkey = self.operator.read_hotkey(1)
        self.assertEqual(hotkey, HotkeyValue(number=1, function=0, value=12345))
        self.assertEqual(hotkey.price_minor, 12345)
        self.assertIsNone(hotkey.plu_number)
        call = self.session.last()
        self.assertEqual(call["command"], 0xB0)
        self.assertEqual(call["payload"], b"0030\x01")
        self.assertEqual(call["reply_size"], 5)

        self.session.responses["read_hotkey"] = pack(
            "<BI", HotkeyFunction.SELECT_PLU, 3
        )
        hotkey = self.operator.read_hotkey(2)
        self.assertEqual(hotkey.plu_number, 3)
        self.assertIsNone(hotkey.price_minor)

        self.operator.write_hotkey(2, HotkeyFunction.SELECT_PLU, 3)
        call = self.session.last()
        self.assertEqual(call["operation"], "write_hotkey")
        self.assertEqual(call["command"], 0xB1)
        self.assertEqual(
            call["payload"],
            b"0030\x02" + pack("<BI", HotkeyFunction.SELECT_PLU, 3),
        )
        self.assertTrue(call["modifying"])

        self.session.responses["read_hotkey"] = b"\xff" + bytes(4)
        self.assertEqual(self.operator.read_hotkey(3).function, 0xFF)

        with self.assertRaises(ValueError):
            self.operator.read_hotkey(0)
        with self.assertRaises(ValueError):
            self.operator.write_hotkey(1, 256)
        with self.assertRaises(ValueError):
            self.operator.write_hotkey(1, 0, -1)
        with self.assertRaises(TypeError):
            self.operator.write_hotkey(1, cast(Any, "0"))

    def test_function_key_bytes_keep_unknown_bits(self) -> None:
        self.session.responses["read_function_keys"] = b"\x18"
        flags = self.operator.read_function_keys()
        self.assertEqual(flags, FunctionKey.RECORD | FunctionKey.SUMMATOR)
        call = self.session.last()
        self.assertEqual(call["command"], 0xB2)
        self.assertEqual(call["payload"], b"0030")

        self.operator.write_function_keys(flags)
        call = self.session.last()
        self.assertEqual(call["operation"], "write_function_keys")
        self.assertEqual(call["command"], 0xB3)
        self.assertEqual(call["payload"], b"0030\x18")

        self.session.responses["read_function_keys"] = b"\xa0"
        self.assertEqual(int(self.operator.read_function_keys()), 0xA0)
        self.operator.write_function_keys(0x1F)
        self.assertEqual(self.session.last()["payload"], b"0030\x1f")

        with self.assertRaises(ValueError):
            self.operator.write_function_keys(256)
        with self.assertRaises(TypeError):
            self.operator.write_function_keys(cast(Any, 1.0))

    def test_currency_symbol_uploads_include_the_fixed_size(self) -> None:
        display = bytes(range(DISPLAY_CURRENCY_SYMBOL_SIZE))
        printable = bytes(range(PRINT_CURRENCY_SYMBOL_SIZE))

        self.operator.upload_display_currency_symbol(1, display)
        call = self.session.last()
        self.assertEqual(call["operation"], "upload_display_currency_symbol")
        self.assertEqual(call["command"], 0xC1)
        self.assertEqual(
            call["payload"],
            b"0030" + bytes((1, DISPLAY_CURRENCY_SYMBOL_SIZE)) + display,
        )
        self.assertTrue(call["modifying"])

        self.operator.upload_print_currency_symbol(2, printable)
        call = self.session.last()
        self.assertEqual(call["operation"], "upload_print_currency_symbol")
        self.assertEqual(call["command"], 0xC2)
        self.assertEqual(
            call["payload"],
            b"0030" + bytes((2, PRINT_CURRENCY_SYMBOL_SIZE)) + printable,
        )

        for number in (0, 3):
            with self.subTest(number=number), self.assertRaises(ValueError):
                self.operator.upload_display_currency_symbol(number, display)
        with self.assertRaises(ValueError):
            self.operator.upload_display_currency_symbol(1, display[:-1])
        with self.assertRaises(ValueError):
            self.operator.upload_print_currency_symbol(1, printable[:-1])
        with self.assertRaises(TypeError):
            self.operator.upload_display_currency_symbol(
                1, cast(Any, bytearray(display))
            )


class RecordingDriverCall:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.responses: dict[str, tuple[int, dict[str, object]]] = {}

    def __call__(
        self, operation: str, *, modifying: bool = False, **fields: object
    ) -> tuple[int, dict[str, object]]:
        self.calls.append(
            {"operation": operation, "modifying": modifying, "fields": fields}
        )
        return self.responses.get(operation, (0, {}))

    def last(self) -> dict[str, object]:
        return self.calls[-1]


def _wire_output(command: int, data: bytes) -> dict[str, object]:
    frame = bytes((0x02, len(data) + 2, command, 0)) + data
    return {"Output": frame.hex()}


class DriverOperatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.call = RecordingDriverCall()
        self.operator = DriverOperator(self.call)

    def test_keyboard_operations_use_com_documented_fields(self) -> None:
        self.operator.emulate_key(0x11)
        call = self.call.last()
        self.assertEqual(call["operation"], "emulate_key")
        self.assertTrue(call["modifying"])
        self.assertEqual(call["fields"], {"key": 0x11})

        self.operator.set_keyboard_lock(True)
        call = self.call.last()
        self.assertEqual(call["operation"], "set_keyboard_lock")
        self.assertEqual(call["fields"], {"locked": True})

        with self.assertRaises(ValueError):
            self.operator.set_keyboard_lock(cast(Any, 1))

    def test_text_reads_use_the_wire_output(self) -> None:
        normal = "Заголовок"
        self.call.responses["read_label_header"] = (
            0,
            _wire_output(0x90, _text(normal, LABEL_HEADER_SIZE)),
        )
        self.assertEqual(self.operator.read_label_header(), normal)

        self.call.responses["read_total_label_header"] = (
            0,
            _wire_output(0x92, _text("Итог", LABEL_HEADER_SIZE)),
        )
        self.assertEqual(self.operator.read_total_label_header(), "Итог")

        self.call.responses["read_advertisement"] = (
            0,
            _wire_output(0x96, _text("Реклама", ADVERTISEMENT_SIZE)),
        )
        self.assertEqual(self.operator.read_advertisement(), "Реклама")

        self.call.responses["read_label_header"] = (
            0,
            {"LabelTitle": "Свойство\0                  "},
        )
        self.assertEqual(self.operator.read_label_header(), "Свойство")

        self.call.responses["read_advertisement"] = (
            0,
            {"ReclameString": "Из свойства"},
        )
        self.assertEqual(self.operator.read_advertisement(), "Из свойства")

        self.call.responses["read_advertisement"] = (0, {})
        with self.assertRaises(DriverError):
            self.operator.read_advertisement()

    def test_text_writes_pass_byte_arrays_to_the_bridge(self) -> None:
        self.operator.write_label_header("Заголовок")
        call = self.call.last()
        self.assertEqual(call["operation"], "write_label_header")
        self.assertTrue(call["modifying"])
        self.assertEqual(
            call["fields"],
            {"data": list(_text("Заголовок", LABEL_HEADER_SIZE))},
        )

        self.operator.write_total_label_header("Итог")
        self.assertEqual(self.call.last()["operation"], "write_total_label_header")

        self.operator.write_advertisement("Реклама")
        self.assertEqual(self.call.last()["operation"], "write_advertisement")

        self.operator.show_urgent_message("Срочно")
        call = self.call.last()
        self.assertEqual(call["operation"], "show_urgent_message")
        self.assertTrue(call["modifying"])
        self.assertEqual(
            call["fields"], {"data": list(_text("Срочно", ADVERTISEMENT_SIZE))}
        )

        with self.assertRaises(ValueError):
            self.operator.write_label_header("x" * (LABEL_HEADER_SIZE + 1))

    def test_hotkey_price_and_plu_fields_match_drv_lp(self) -> None:
        self.call.responses["read_hotkey"] = (
            0,
            {
                "HotkeyType": 0,
                "Price": "123.45",
                "DriverPointPosition": 2,
                "PLUNumber": 7,
                "HotkeyValue": 0,
            },
        )
        hotkey = self.operator.read_hotkey(1)
        self.assertEqual(hotkey, HotkeyValue(number=1, function=0, value=12345))
        self.assertEqual(hotkey.price_minor, 12345)

        self.call.responses["read_hotkey"] = (
            0,
            {
                "HotkeyType": 1,
                "Price": 0,
                "DriverPointPosition": 2,
                "PLUNumber": 7,
                "HotkeyValue": 99,
            },
        )
        self.assertEqual(self.operator.read_hotkey(2).plu_number, 7)

        self.call.responses["read_hotkey"] = (
            0,
            {
                "HotkeyType": int(HotkeyFunction.SET_PRINT_MODE),
                "Price": 0,
                "DriverPointPosition": 2,
                "PLUNumber": 7,
                "HotkeyValue": 2,
            },
        )
        self.assertEqual(self.operator.read_hotkey(3).value, 2)

        self.operator.write_hotkey(4, HotkeyFunction.SET_PRICE, 12345)
        call = self.call.last()
        self.assertEqual(call["operation"], "write_hotkey")
        self.assertTrue(call["modifying"])
        self.assertEqual(
            call["fields"],
            {"number": 4, "function": 0, "value": 12345},
        )

        self.call.responses["read_hotkey"] = (0, {"HotkeyType": 0})
        with self.assertRaises(DriverError):
            self.operator.read_hotkey(1)

    def test_function_keys_and_currency_symbols(self) -> None:
        self.call.responses["read_function_keys"] = (
            0,
            {"FuncKeyValue": 0x18},
        )
        self.assertEqual(
            self.operator.read_function_keys(),
            FunctionKey.RECORD | FunctionKey.SUMMATOR,
        )

        self.operator.write_function_keys(0x1F)
        call = self.call.last()
        self.assertEqual(call["operation"], "write_function_keys")
        self.assertEqual(call["fields"], {"value": 0x1F})

        self.call.responses["read_function_keys"] = (0, {})
        with self.assertRaises(DriverError):
            self.operator.read_function_keys()

        display = bytes(range(DISPLAY_CURRENCY_SYMBOL_SIZE))
        printable = bytes(range(PRINT_CURRENCY_SYMBOL_SIZE))

        self.operator.upload_display_currency_symbol(1, display)
        call = self.call.last()
        self.assertEqual(call["operation"], "upload_display_currency_symbol")
        self.assertEqual(
            call["fields"],
            {
                "symbol_number": 1,
                "size": DISPLAY_CURRENCY_SYMBOL_SIZE,
                "data": list(display),
            },
        )

        self.operator.upload_print_currency_symbol(2, printable)
        self.assertEqual(
            self.call.last()["fields"],
            {
                "symbol_number": 2,
                "size": PRINT_CURRENCY_SYMBOL_SIZE,
                "data": list(printable),
            },
        )

        with self.assertRaises(ValueError):
            self.operator.upload_display_currency_symbol(3, display)
        with self.assertRaises(ValueError):
            self.operator.upload_display_currency_symbol(1, display[:-1])


class _UdpEmulator:
    def __init__(self) -> None:
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.settimeout(0.1)
        self.stopping = Event()
        self.ready = Event()
        self.scale: Scale | None = None
        self.commands: Queue[Callable[[], None]] = Queue()
        self.worker = Thread(target=self._serve, daemon=True)

    @property
    def port(self) -> int:
        return self.listener.getsockname()[1]

    def start(self) -> None:
        self.worker.start()
        if not self.ready.wait(2):
            self.close()
            raise RuntimeError("emulator did not start")

    def close(self) -> None:
        self.stopping.set()
        self.worker.join(timeout=2)
        self.listener.close()

    def inspect(self, function: Callable[[Scale], Any]) -> Any:
        """Run a function on the emulator thread, where its SQLite handle lives."""
        done = Event()
        result: dict[str, Any] = {}

        def task() -> None:
            try:
                result["value"] = function(cast(Scale, self.scale))
            except Exception as exc:  # noqa: BLE001 - report worker failures
                result["error"] = exc
            finally:
                done.set()

        self.commands.put(task)
        if not done.wait(2):
            raise RuntimeError("emulator inspection timed out")
        if "error" in result:
            raise result["error"]
        return result["value"]

    def _serve(self) -> None:
        scale = Scale()
        self.scale = scale
        protocol = UdpProtocol(scale)
        self.ready.set()
        try:
            while not self.stopping.is_set():
                try:
                    task = self.commands.get_nowait()
                except Empty:
                    task = None
                if task is not None:
                    task()
                    continue
                try:
                    request, sender = self.listener.recvfrom(1024)
                except TimeoutError:
                    continue
                reply = protocol.reply(request, sender)
                if reply is not None:
                    self.listener.sendto(reply, sender)
        finally:
            scale.close()


class OperatorEmulatorTests(unittest.TestCase):
    def test_operator_commands_against_emulator(self) -> None:
        server = _UdpEmulator()
        server.start()
        self.addCleanup(server.close)
        config = UdpConfig(host="127.0.0.1", port=server.port)
        session = UdpSession(config)
        self.addCleanup(session.close)
        operator = DirectOperator(
            session,
            config.admin_password.encode("ascii"),
            config.special_password.encode("ascii"),
        )

        operator.write_label_header("Заголовок")
        self.assertEqual(operator.read_label_header(), "Заголовок")
        operator.write_total_label_header("Итоговая")
        self.assertEqual(operator.read_total_label_header(), "Итоговая")
        operator.write_advertisement("Реклама")
        self.assertEqual(operator.read_advertisement(), "Реклама")

        operator.show_urgent_message("Срочно")
        scale = server.scale
        assert scale is not None
        self.assertEqual(scale.display.urgent, "Срочно")
        operator.emulate_key(0x09)
        self.assertEqual(scale.display.urgent, "")

        operator.emulate_key(0x09)
        self.assertTrue(scale.keyboard.upper)
        operator.emulate_key(0x09)
        self.assertFalse(scale.keyboard.upper)

        operator.set_keyboard_lock(True)
        self.assertTrue(scale.keyboard_locked)
        with self.assertRaises(DeviceError) as caught:
            operator.emulate_key(0x09)
        self.assertEqual(caught.exception.code, 123)
        operator.set_keyboard_lock(False)
        self.assertFalse(scale.keyboard_locked)

        operator.write_hotkey(1, HotkeyFunction.SET_PRICE, 12345)
        self.assertEqual(
            operator.read_hotkey(1),
            HotkeyValue(number=1, function=0, value=12345),
        )
        operator.write_hotkey(2, HotkeyFunction.SELECT_PLU, 3)
        self.assertEqual(operator.read_hotkey(2).plu_number, 3)

        flags = FunctionKey.RECORD | FunctionKey.SUMMATOR
        operator.write_function_keys(flags)
        self.assertEqual(operator.read_function_keys(), flags)

        display_symbol = bytes(range(DISPLAY_CURRENCY_SYMBOL_SIZE))
        print_symbol = bytes(range(PRINT_CURRENCY_SYMBOL_SIZE))
        operator.upload_display_currency_symbol(1, display_symbol)
        operator.upload_print_currency_symbol(2, print_symbol)
        self.assertEqual(
            server.inspect(lambda scale: scale.catalog.label_data("screen-currency-1")),
            display_symbol,
        )
        self.assertEqual(
            server.inspect(lambda scale: scale.catalog.label_data("print-currency-2")),
            print_symbol,
        )
