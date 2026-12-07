import unittest
from dataclasses import dataclass
from typing import Any, cast

from shtrih_print_emulator.scale import Scale
from shtrih_print_emulator.udp import UdpProtocol

from shtrih_print_sdk._catalog_admin import DirectCatalogAdmin, DriverCatalogAdmin
from shtrih_print_sdk._plu import encode_plu
from shtrih_print_sdk._wire import parse_response, request_frame, result_data
from shtrih_print_sdk.errors import (
    DeviceError,
    DriverError,
    OutcomeUnknownError,
    ProtocolError,
    ResponseTimeoutError,
    UnsupportedOperationError,
)
from shtrih_print_sdk.plu import ExtendedPlu


@dataclass(frozen=True)
class Exchange:
    operation: str
    command: int
    payload: bytes
    reply_size: int | None
    error_sizes: tuple[int, ...]
    modifying: bool


class RecordingSession:
    def __init__(
        self,
        replies: list[bytes] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.calls: list[Exchange] = []
        self._replies = list(replies or [])
        self._error = error

    def open(self) -> object:
        return None

    def close(self) -> None:
        pass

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
            Exchange(operation, command, payload, reply_size, error_sizes, modifying)
        )
        if self._error is not None:
            raise self._error
        return self._replies.pop(0) if self._replies else b""


class RecordingCall:
    def __init__(
        self,
        replies: list[tuple[int, dict[str, Any]]] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.calls: list[tuple[str, bool, dict[str, object]]] = []
        self._replies = list(replies or [])
        self._error = error

    def __call__(
        self, operation: str, *, modifying: bool = False, **fields: object
    ) -> tuple[int, dict[str, Any]]:
        self.calls.append((operation, modifying, fields))
        if self._error is not None:
            raise self._error
        return self._replies.pop(0) if self._replies else (0, {})


class DirectCatalogAdminWireTests(unittest.TestCase):
    def test_all_commands_have_exact_payloads_and_reply_sizes(self) -> None:
        session = RecordingSession(
            replies=[
                b"",
                b"",
                b"",
                b"\x03\x00",
                b"\x04\x00",
                b"\xac\x58",
                b"\x00\x00",
                b"\x04",
                b"\x02",
                b"",
                b"",
            ]
        )
        admin = DirectCatalogAdmin(session, b"0030")

        admin.clear_goods_db()
        admin.delete_plu(258)
        admin.set_fast_load(True)
        self.assertEqual(admin.find_plu_by_item_code(0x12345), 3)
        self.assertEqual(admin.find_empty_plu(), 4)
        self.assertEqual(admin.read_plu_capacity(), 22700)
        self.assertEqual(admin.read_message_capacity(), 0)
        self.assertEqual(admin.read_message_line_count(), 4)
        self.assertEqual(admin.read_name_line_count(), 2)
        admin.write_name_line_count(1)
        admin.write_db_structure(5)

        self.assertEqual(
            session.calls,
            [
                Exchange("clear_goods_db", 0x18, b"0030", 0, (0,), True),
                Exchange("delete_plu", 0x54, b"0030\x02\x01", 0, (0,), True),
                Exchange("set_fast_load", 0x56, b"0030\x01", 0, (0,), True),
                Exchange(
                    "find_plu_by_item_code",
                    0x5A,
                    b"0030\x45\x23\x01\x00",
                    2,
                    (0,),
                    False,
                ),
                Exchange("find_empty_plu", 0x5B, b"0030", 2, (0,), False),
                Exchange("read_plu_capacity", 0xD0, b"0030", 2, (0,), False),
                Exchange("read_message_capacity", 0xD1, b"0030", 2, (0,), False),
                Exchange("read_message_line_count", 0xD2, b"0030", 1, (0,), False),
                Exchange("read_name_line_count", 0xD3, b"0030", 1, (0,), False),
                Exchange("write_name_line_count", 0xD4, b"0030\x01", 0, (0,), True),
                Exchange("write_db_structure", 0xD5, b"0030\x05", 0, (0,), True),
            ],
        )

    def test_invalid_admin_and_arguments_send_nothing(self) -> None:
        cases = [
            ("admin length", lambda s: DirectCatalogAdmin(s, b"030")),
            ("admin digits", lambda s: DirectCatalogAdmin(s, b"00a0")),
            ("admin type", lambda s: DirectCatalogAdmin(s, cast(Any, "0030"))),
            ("delete zero", lambda s: DirectCatalogAdmin(s, b"0030").delete_plu(0)),
            (
                "delete too large",
                lambda s: DirectCatalogAdmin(s, b"0030").delete_plu(65536),
            ),
            (
                "delete bool",
                lambda s: DirectCatalogAdmin(s, b"0030").delete_plu(True),  # type: ignore[arg-type]
            ),
            (
                "fast load integer",
                lambda s: DirectCatalogAdmin(s, b"0030").set_fast_load(cast(Any, 1)),
            ),
            (
                "item code zero",
                lambda s: DirectCatalogAdmin(s, b"0030").find_plu_by_item_code(0),
            ),
            (
                "item code too large",
                lambda s: DirectCatalogAdmin(s, b"0030").find_plu_by_item_code(1000000),
            ),
            (
                "name lines negative",
                lambda s: DirectCatalogAdmin(s, b"0030").write_name_line_count(-1),
            ),
            (
                "name lines too large",
                lambda s: DirectCatalogAdmin(s, b"0030").write_name_line_count(3),
            ),
            (
                "structure negative",
                lambda s: DirectCatalogAdmin(s, b"0030").write_db_structure(-1),
            ),
            (
                "structure too large",
                lambda s: DirectCatalogAdmin(s, b"0030").write_db_structure(6),
            ),
        ]
        for name, action in cases:
            with self.subTest(name=name):
                session = RecordingSession()
                with self.assertRaises(ValueError):
                    action(session)
                self.assertEqual(session.calls, [])

    def test_invalid_replies_are_protocol_errors(self) -> None:
        cases = [
            (
                "empty PLU zero",
                lambda admin: admin.find_empty_plu(),
                b"\x00\x00",
            ),
            (
                "found PLU zero",
                lambda admin: admin.find_plu_by_item_code(1),
                b"\x00\x00",
            ),
            (
                "short PLU reply",
                lambda admin: admin.find_empty_plu(),
                b"\x01",
            ),
            (
                "bad message lines",
                lambda admin: admin.read_message_line_count(),
                b"\x07",
            ),
            (
                "bad name lines",
                lambda admin: admin.read_name_line_count(),
                b"\x03",
            ),
        ]
        for name, action, reply in cases:
            with self.subTest(name=name):
                admin = DirectCatalogAdmin(RecordingSession([reply]), b"0030")
                with self.assertRaises(ProtocolError):
                    action(admin)

    def test_unknown_write_outcome_is_not_swallowed(self) -> None:
        error = OutcomeUnknownError("delete_plu", ResponseTimeoutError("reply lost"))
        session = RecordingSession(error=error)
        admin = DirectCatalogAdmin(session, b"0030")
        with self.assertRaises(OutcomeUnknownError) as caught:
            admin.delete_plu(1)
        self.assertIs(caught.exception, error)
        self.assertTrue(session.calls[0].modifying)


class DriverCatalogAdminTests(unittest.TestCase):
    def test_all_calls_have_documented_driver_names_and_fields(self) -> None:
        call = RecordingCall(
            replies=[
                (0, {}),
                (0, {}),
                (0, {}),
                (0, {"PLUNumber": 3}),
                (0, {"PLUNumber": 4}),
                (0, {"PLUCount": 22700}),
                (0, {"MessagesCount": 0}),
                (0, {"StringsCountInMessage": 4}),
                (0, {"StringsCountInName": 2}),
                (0, {}),
                (0, {}),
            ]
        )
        admin = DriverCatalogAdmin(call)

        admin.clear_goods_db()
        admin.delete_plu(258)
        admin.set_fast_load(True)
        self.assertEqual(admin.find_plu_by_item_code(0x12345), 3)
        self.assertEqual(admin.find_empty_plu(), 4)
        self.assertEqual(admin.read_plu_capacity(), 22700)
        self.assertEqual(admin.read_message_capacity(), 0)
        self.assertEqual(admin.read_message_line_count(), 4)
        self.assertEqual(admin.read_name_line_count(), 2)
        admin.write_name_line_count(1)
        admin.write_db_structure(5)

        self.assertEqual(
            call.calls,
            [
                ("clear_goods_db", True, {}),
                ("delete_plu", True, {"number": 258}),
                ("set_fast_load", True, {"enabled": True}),
                (
                    "find_plu_by_item_code",
                    False,
                    {"item_code": 0x12345},
                ),
                ("find_empty_plu", False, {}),
                ("read_plu_capacity", False, {}),
                ("read_message_capacity", False, {}),
                ("read_message_line_count", False, {}),
                ("read_name_line_count", False, {}),
                ("write_name_line_count", True, {"count": 1}),
                ("write_db_structure", True, {"structure": 5}),
            ],
        )

    def test_invalid_arguments_do_not_reach_the_driver(self) -> None:
        cases = [
            ("delete zero", lambda a: a.delete_plu(0)),
            ("delete too large", lambda a: a.delete_plu(65536)),
            ("fast load integer", lambda a: a.set_fast_load(cast(Any, 1))),
            ("item code zero", lambda a: a.find_plu_by_item_code(0)),
            ("item code too large", lambda a: a.find_plu_by_item_code(1000000)),
            ("name lines negative", lambda a: a.write_name_line_count(-1)),
            ("name lines too large", lambda a: a.write_name_line_count(3)),
            ("structure negative", lambda a: a.write_db_structure(-1)),
            ("structure too large", lambda a: a.write_db_structure(6)),
        ]
        for name, action in cases:
            with self.subTest(name=name):
                call = RecordingCall()
                with self.assertRaises(ValueError):
                    action(DriverCatalogAdmin(call))
                self.assertEqual(call.calls, [])

    def test_missing_driver_method_is_explicitly_unsupported(self) -> None:
        for error in (AttributeError("missing"), KeyError("missing")):
            with self.subTest(error=type(error).__name__):
                admin = DriverCatalogAdmin(RecordingCall(error=error))
                with self.assertRaises(UnsupportedOperationError):
                    admin.clear_goods_db()

    def test_unknown_write_outcome_is_not_swallowed(self) -> None:
        error = OutcomeUnknownError(
            "write_db_structure", ResponseTimeoutError("reply lost")
        )
        admin = DriverCatalogAdmin(RecordingCall(error=error))
        with self.assertRaises(OutcomeUnknownError) as caught:
            admin.write_db_structure(1)
        self.assertIs(caught.exception, error)

    def test_missing_invalid_and_out_of_range_values_are_reported(self) -> None:
        cases = [
            (
                "missing field",
                (0, {}),
                lambda a: a.find_empty_plu(),
                DriverError,
            ),
            (
                "text field",
                (0, {"PLUNumber": "3"}),
                lambda a: a.find_empty_plu(),
                DriverError,
            ),
            (
                "nonzero code",
                (156, {}),
                lambda a: a.find_empty_plu(),
                DriverError,
            ),
            (
                "zero PLU",
                (0, {"PLUNumber": 0}),
                lambda a: a.find_empty_plu(),
                ProtocolError,
            ),
            (
                "bad message lines",
                (0, {"StringsCountInMessage": 7}),
                lambda a: a.read_message_line_count(),
                ProtocolError,
            ),
            (
                "bad name lines",
                (0, {"StringsCountInName": 3}),
                lambda a: a.read_name_line_count(),
                ProtocolError,
            ),
        ]
        for name, reply, action, expected in cases:
            with self.subTest(name=name):
                admin = DriverCatalogAdmin(RecordingCall([reply]))
                with self.assertRaises(expected):
                    action(admin)


class EmulatorClock:
    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


class EmulatorSession:
    """A DirectSession that frames requests through the published emulator."""

    def __init__(self, scale: Scale) -> None:
        self._protocol = UdpProtocol(scale)

    def open(self) -> object:
        return None

    def close(self) -> None:
        pass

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
        reply = self._protocol.reply(
            request_frame(command, payload), ("127.0.0.1", 12345)
        )
        if reply is None:
            raise AssertionError(f"{operation}: emulator returned no reply")
        response = parse_response(operation, command, reply, reply_size, error_sizes)
        return result_data(operation, response)


class EmulatorCatalogAdminTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = EmulatorClock()
        self.scale = Scale(clock=self.clock)
        self.addCleanup(self.scale.close)
        self.admin = DirectCatalogAdmin(EmulatorSession(self.scale), b"0030")

    def write_plu(self, number: int, item_code: int) -> None:
        encoded = encode_plu(
            ExtendedPlu(
                number=number,
                item_code=item_code,
                name=f"Товар {number}",
                price_minor=100,
            )
        )
        code, data = self.scale.execute(
            0x57, bytes((0x57,)) + b"0030" + encoded.address + encoded.data
        )
        self.assertEqual((code, data), (0, b""))

    def test_lookup_delete_and_empty_search_side_effects(self) -> None:
        self.assertEqual(self.admin.find_empty_plu(), 1)
        self.write_plu(1, 111)
        self.write_plu(3, 333)

        self.assertEqual(self.admin.find_empty_plu(), 2)
        self.assertEqual(self.admin.find_plu_by_item_code(333), 3)

        self.admin.delete_plu(3)
        self.assertIsNone(self.scale.catalog.read_product(3))
        with self.assertRaises(DeviceError) as caught:
            self.admin.find_plu_by_item_code(333)
        self.assertEqual(caught.exception.code, 156)
        self.assertEqual(self.admin.find_empty_plu(), 2)

    def test_layout_and_name_line_side_effects(self) -> None:
        self.assertEqual(
            (
                self.admin.read_plu_capacity(),
                self.admin.read_message_capacity(),
                self.admin.read_message_line_count(),
            ),
            (22700, 0, 0),
        )
        self.assertEqual(self.admin.read_name_line_count(), 2)
        self.admin.write_name_line_count(1)
        self.assertEqual(self.admin.read_name_line_count(), 1)
        self.assertEqual(self.scale.catalog.get_setting("name_lines"), 1)

        self.admin.write_db_structure(1)
        self.assertEqual(
            (
                self.admin.read_plu_capacity(),
                self.admin.read_message_capacity(),
                self.admin.read_message_line_count(),
            ),
            (13700, 4000, 4),
        )

    def test_layout_change_requires_empty_tables(self) -> None:
        self.write_plu(1, 111)
        with self.assertRaises(DeviceError) as caught:
            self.admin.write_db_structure(2)
        self.assertEqual(caught.exception.code, 155)
        self.assertEqual(self.scale.catalog.capacity, (22700, 0, 0))

    def test_clear_removes_products_and_messages_and_starts_asynchronously(
        self,
    ) -> None:
        self.write_plu(1, 111)
        with self.scale.catalog.db:
            self.scale.catalog.write_message(1, 1, b"hello")
        self.assertEqual(self.scale.catalog.read_message(1, 1), b"hello")

        self.admin.clear_goods_db()

        self.assertIsNone(self.scale.catalog.read_product(1))
        self.assertEqual(self.scale.catalog.read_message(1, 1), b" " * 50)
        self.assertEqual(self.scale.catalog.get_setting("products_cleared"), 1)
        self.assertEqual(self.scale.clear_submode, 1)
        self.assertGreater(self.scale.clear_until, self.clock.value)

    def test_fast_load_toggles_the_documented_mode(self) -> None:
        self.admin.set_fast_load(True)
        self.assertTrue(self.scale.fast_load)
        self.admin.set_fast_load(False)
        self.assertFalse(self.scale.fast_load)


if __name__ == "__main__":
    unittest.main()
