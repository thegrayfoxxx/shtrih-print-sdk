import os
import select
import socket
import unittest
from datetime import date, time
from struct import pack
from threading import Event, Thread
from typing import Any, cast

from shtrih_print_emulator.scale import Scale
from shtrih_print_emulator.serial_transport import SerialProtocol
from shtrih_print_emulator.udp import UdpProtocol

from shtrih_print_sdk._serial import SerialSession
from shtrih_print_sdk._service import (
    DirectService,
    DriverService,
    ExchangeParameters,
)
from shtrih_print_sdk._status import STATUS_SIZE, decode_status
from shtrih_print_sdk._udp import UdpSession
from shtrih_print_sdk.config import SerialConfig, UdpConfig
from shtrih_print_sdk.errors import (
    DeviceError,
    DriverError,
    OutcomeUnknownError,
    ProtocolError,
    UnsupportedOperationError,
)


class RecordingSession:
    def __init__(self, replies: dict[int, bytes] | None = None) -> None:
        self.replies = replies or {}
        self.calls: list[tuple[str, int, bytes, int | None, tuple[int, ...], bool]] = []
        self.error: BaseException | None = None

    def open(self) -> object:
        return self

    def close(self) -> None:
        return None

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
            (operation, command, payload, reply_size, error_sizes, modifying)
        )
        if self.error is not None:
            raise self.error
        return self.replies.get(command, b"")

    def one_call(
        self,
    ) -> tuple[str, int, bytes, int | None, tuple[int, ...], bool]:
        assert len(self.calls) == 1
        return self.calls[0]


class RecordingDriverCall:
    def __init__(self, results: dict[str, object] | None = None) -> None:
        self.results = results or {}
        self.calls: list[tuple[str, bool, dict[str, object]]] = []
        self.error: BaseException | None = None
        self.code = 0

    def __call__(
        self, operation: str, *, modifying: bool = False, **fields: object
    ) -> tuple[int, dict[str, Any]]:
        self.calls.append((operation, modifying, fields))
        if self.error is not None:
            raise self.error
        return self.code, cast(dict[str, Any], self.results.get(operation, {}))


class DirectServiceFrameTests(unittest.TestCase):
    def test_float_exchange_rate_uses_the_decimal_point_in_both_frames(self) -> None:
        session = RecordingSession()
        DirectService(session, b"0030", rate_places=lambda: 2).set_exchange_rate(1234)
        self.assertEqual(session.one_call()[2], b"0030" + pack("<f", 12.34))
        status = bytearray(STATUS_SIZE)
        status[:2] = b"45"
        status[30] = 2
        status[54:58] = session.one_call()[2][4:]
        self.assertEqual(
            decode_status(
                bytes(status), 0, float_exchange_rate=True
            ).exchange_rate_units,
            1234,
        )

    def test_beep_has_no_password_reply_or_mutation_flag(self) -> None:
        session = RecordingSession()
        DirectService(session, b"0030").beep()
        self.assertEqual(
            session.one_call(),
            ("beep", 0x13, b"", 0, (0,), False),
        )

    def test_read_exchange_parameters_decodes_rate_and_timeout(self) -> None:
        session = RecordingSession(replies={0x15: bytes((3, 100))})
        service = DirectService(session, b"0030", serial=True)
        self.assertEqual(
            service.read_exchange_parameters(),
            ExchangeParameters(baud_rate=19200, timeout=100),
        )
        self.assertEqual(
            session.one_call(),
            ("read_exchange_parameters", 0x15, b"0030\x00", 2, (0,), False),
        )

    def test_read_exchange_parameters_rejects_unknown_baud_code(self) -> None:
        session = RecordingSession(replies={0x15: bytes((7, 100))})
        service = DirectService(session, b"0030", serial=True)
        with self.assertRaises(ProtocolError):
            service.read_exchange_parameters()

    def test_set_exchange_parameters_encodes_port_baud_code_and_timeout(self) -> None:
        session = RecordingSession()
        DirectService(session, b"0030", serial=True).set_exchange_parameters(19200, 250)
        self.assertEqual(
            session.one_call(),
            (
                "set_exchange_parameters",
                0x14,
                b"0030\x00\x03\xfa",
                0,
                (0,),
                True,
            ),
        )

    def test_exchange_parameter_command_validation_happens_before_sending(self) -> None:
        for baud_rate, timeout in ((12345, 100), (9600, -1), (9600, 256)):
            with self.subTest(baud_rate=baud_rate, timeout=timeout):
                session = RecordingSession()
                service = DirectService(session, b"0030", serial=True)
                with self.assertRaises(ValueError):
                    service.set_exchange_parameters(baud_rate, timeout)
                self.assertEqual(session.calls, [])

    def test_password_change_updates_the_service_password_on_success(self) -> None:
        session = RecordingSession(replies={0x1A: pack("<H", 4321)})
        service = DirectService(session, b"0030")
        service.change_admin_password("0123")
        self.assertEqual(service.admin_password, b"0123")
        self.assertEqual(
            session.calls[0],
            ("change_admin_password", 0x16, b"00300123", 0, (0,), True),
        )
        self.assertEqual(service.read_serial_number(), 4321)
        self.assertEqual(
            session.calls[1],
            ("read_serial_number", 0x1A, b"0123", 2, (0,), False),
        )

    def test_failed_password_change_keeps_the_old_password(self) -> None:
        session = RecordingSession(replies={0x1A: pack("<H", 1)})
        service = DirectService(session, b"0030")
        session.error = OutcomeUnknownError(
            "change_admin_password", ProtocolError("lost reply")
        )
        with self.assertRaises(OutcomeUnknownError):
            service.change_admin_password("0123")
        self.assertEqual(service.admin_password, b"0030")
        session.error = None
        service.read_serial_number()
        self.assertEqual(session.calls[-1][2], b"0030")
        self.assertEqual(len(session.calls), 2)

    def test_restore_defaults_resets_the_service_password(self) -> None:
        session = RecordingSession(replies={0x1A: pack("<H", 1)})
        service = DirectService(session, b"1234", serial=True)
        service.restore_defaults()
        self.assertEqual(service.admin_password, b"0030")
        self.assertEqual(
            session.calls[0],
            ("restore_defaults", 0x17, b"1234", 0, (0,), True),
        )
        service.read_serial_number()
        self.assertEqual(session.calls[1][2], b"0030")

    def test_rs_only_commands_are_rejected_before_any_write(self) -> None:
        for operation in (
            "read_exchange_parameters",
            "set_exchange_parameters",
            "restore_defaults",
        ):
            with self.subTest(operation=operation):
                session = RecordingSession()
                service = DirectService(session, b"0030")
                with self.assertRaises(UnsupportedOperationError):
                    if operation == "read_exchange_parameters":
                        service.read_exchange_parameters()
                    elif operation == "set_exchange_parameters":
                        service.set_exchange_parameters(9600, 100)
                    else:
                        service.restore_defaults()
                self.assertEqual(session.calls, [])

    def test_read_serial_number_uses_admin_password(self) -> None:
        session = RecordingSession(replies={0x1A: pack("<H", 65535)})
        self.assertEqual(DirectService(session, b"0030").read_serial_number(), 65535)
        self.assertEqual(
            session.one_call(),
            ("read_serial_number", 0x1A, b"0030", 2, (0,), False),
        )

    def test_settings_commands_encode_exact_payloads(self) -> None:
        cases = [
            ("set_decimal_places", (0,), 0x20, b"0030\x00"),
            ("set_decimal_places", (2,), 0x20, b"0030\x02"),
            ("set_time", (time(23, 59, 58),), 0x21, b"0030\x17\x3b\x3a"),
            ("set_date", (date(2026, 12, 6),), 0x22, b"0030\x06\x0c\x1a"),
            ("set_scale_number", (99,), 0x25, b"0030\x63"),
            ("set_sound", (True,), 0x2A, b"0030\x01"),
            ("set_sound", (False,), 0x2A, b"0030\x00"),
            ("set_exchange_rate", (999999,), 0x2B, b"0030\x3f\x42\x0f\x00"),
        ]
        for method_name, args, command, payload in cases:
            with self.subTest(method=method_name, args=args):
                session = RecordingSession()
                service = DirectService(session, b"0030")
                getattr(service, method_name)(*args)
                self.assertEqual(
                    session.one_call(),
                    (method_name, command, payload, 0, (0,), True),
                )

    def test_setting_validation_happens_before_sending(self) -> None:
        cases = [
            ("set_decimal_places", (1,)),
            ("set_decimal_places", (3,)),
            ("set_scale_number", (0,)),
            ("set_scale_number", (100,)),
            ("set_sound", (1,)),
            ("set_exchange_rate", (-1,)),
            ("set_exchange_rate", (1_000_000,)),
            ("set_time", (time(1, 2, 3, microsecond=1),)),
            ("set_date", (date(1999, 12, 31),)),
            ("set_date", (date(2100, 1, 1),)),
        ]
        for method_name, args in cases:
            with self.subTest(method=method_name, args=args):
                session = RecordingSession()
                service = DirectService(session, b"0030")
                with self.assertRaises(ValueError):
                    getattr(service, method_name)(*args)
                self.assertEqual(session.calls, [])

    def test_constructor_and_password_validation(self) -> None:
        for admin in (b"030", b"00a0", b"00 0", b"\xb0\xb0\xb0\xb0"):
            with self.subTest(admin=admin), self.assertRaises(ValueError):
                DirectService(RecordingSession(), admin)
        with self.assertRaises(TypeError):
            DirectService(RecordingSession(), cast(Any, "0030"))
        service = DirectService(RecordingSession(), b"0030")
        for password in ("", "123", "12345", "12a4", "１２３４"):
            with self.subTest(password=password), self.assertRaises(ValueError):
                service.change_admin_password(password)
        with self.assertRaises(TypeError):
            service.change_admin_password(cast(Any, 1234))


class DriverServiceTests(unittest.TestCase):
    def test_beep_and_serial_number(self) -> None:
        call = RecordingDriverCall({"read_serial_number": {"SerialNumberProp": 65000}})
        service = DriverService(call)
        service.beep()
        self.assertEqual(service.read_serial_number(), 65000)
        self.assertEqual(
            call.calls,
            [
                ("beep", False, {}),
                ("read_serial_number", False, {}),
            ],
        )

    def test_read_exchange_parameters_converts_driver_baud_code(self) -> None:
        call = RecordingDriverCall(
            {"read_exchange_parameters": {"BaudRate": 3, "TimeOut": 200}}
        )
        service = DriverService(call, serial=True)
        self.assertEqual(
            service.read_exchange_parameters(),
            ExchangeParameters(baud_rate=19200, timeout=200),
        )
        self.assertEqual(
            call.calls,
            [("read_exchange_parameters", False, {"port": 0})],
        )

    def test_set_exchange_parameters_uses_driver_baud_code(self) -> None:
        call = RecordingDriverCall()
        DriverService(call, serial=True).set_exchange_parameters(38400, 250)
        self.assertEqual(
            call.calls,
            [
                (
                    "set_exchange_parameters",
                    True,
                    {"port": 0, "baud_code": 4, "timeout": 250},
                )
            ],
        )

    def test_password_change_uses_integer_driver_property(self) -> None:
        call = RecordingDriverCall()
        DriverService(call).change_admin_password("0123")
        self.assertEqual(
            call.calls,
            [("change_admin_password", True, {"new_password": 123})],
        )

    def test_restore_defaults_requires_serial_driver_session(self) -> None:
        call = RecordingDriverCall()
        with self.assertRaises(UnsupportedOperationError):
            DriverService(call).restore_defaults()
        self.assertEqual(call.calls, [])

        DriverService(call, serial=True).restore_defaults()
        self.assertEqual(call.calls, [("restore_defaults", True, {})])

    def test_settings_operations_use_documented_driver_fields(self) -> None:
        call = RecordingDriverCall()
        service = DriverService(call)
        service.set_decimal_places(2)
        service.set_time(time(23, 59, 58))
        service.set_date(date(2026, 12, 6))
        service.set_scale_number(9)
        service.set_sound(False)
        service.set_exchange_rate(12345)
        self.assertEqual(
            call.calls,
            [
                ("set_decimal_places", True, {"position": 2}),
                ("set_time", True, {"time": "23:59:58"}),
                ("set_date", True, {"date": "2026-12-06"}),
                ("set_scale_number", True, {"number": 9}),
                ("set_sound", True, {"enabled": 0}),
                ("set_exchange_rate", True, {"rate_units": 12345}),
            ],
        )

    def test_nonzero_driver_code_is_a_device_error(self) -> None:
        call = RecordingDriverCall()
        call.code = 122
        with self.assertRaises(DeviceError) as caught:
            DriverService(call).read_serial_number()
        self.assertEqual(caught.exception.code, 122)

    def test_missing_or_invalid_driver_values_are_protocol_errors(self) -> None:
        cases = [
            ("read_serial_number", {}),
            ("read_serial_number", {"SerialNumberProp": "1"}),
            ("read_serial_number", {"SerialNumberProp": 65536}),
            ("read_exchange_parameters", {"BaudRate": 7, "TimeOut": 100}),
            ("read_exchange_parameters", {"BaudRate": 2, "TimeOut": 256}),
            ("read_exchange_parameters", {"BaudRate": 2}),
        ]
        for operation, values in cases:
            with self.subTest(operation=operation, values=values):
                call = RecordingDriverCall({operation: values})
                service = DriverService(call, serial=True)
                with self.assertRaises(ProtocolError):
                    if operation == "read_serial_number":
                        service.read_serial_number()
                    else:
                        service.read_exchange_parameters()

    def test_invalid_value_validation_happens_before_driver_call(self) -> None:
        cases = [
            ("set_exchange_parameters", (12345, 100)),
            ("set_exchange_parameters", (9600, 256)),
            ("set_decimal_places", (1,)),
            ("set_scale_number", (0,)),
            ("set_sound", (1,)),
            ("set_exchange_rate", (1_000_000,)),
            ("set_time", (time(1, 2, 3, microsecond=1),)),
            ("set_date", (date(1999, 1, 1),)),
        ]
        for method_name, args in cases:
            with self.subTest(method=method_name, args=args):
                call = RecordingDriverCall()
                service = DriverService(call, serial=True)
                with self.assertRaises(ValueError):
                    getattr(service, method_name)(*args)
                self.assertEqual(call.calls, [])

    def test_mutating_failure_is_not_retried(self) -> None:
        call = RecordingDriverCall()
        call.error = OutcomeUnknownError(
            "set_sound", ProtocolError("driver connection lost")
        )
        with self.assertRaises(OutcomeUnknownError):
            DriverService(call).set_sound(True)
        self.assertEqual(len(call.calls), 1)

    def test_bridge_without_values_raises_driver_error(self) -> None:
        call = RecordingDriverCall()
        call.results["read_exchange_parameters"] = None
        with self.assertRaises(DriverError):
            DriverService(call, serial=True).read_exchange_parameters()


class DirectUdpIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.stopping = Event()
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.settimeout(0.1)
        self.addCleanup(self.listener.close)
        self.port = self.listener.getsockname()[1]

        def serve() -> None:
            scale = Scale()
            try:
                protocol = UdpProtocol(scale)
                while not self.stopping.is_set():
                    try:
                        request, sender = self.listener.recvfrom(1024)
                    except TimeoutError:
                        continue
                    reply = protocol.reply(request, sender)
                    if reply is not None:
                        self.listener.sendto(reply, sender)
            finally:
                scale.close()

        self.worker = Thread(target=serve, daemon=True)
        self.worker.start()
        self.addCleanup(self._stop)
        self.session = UdpSession(
            UdpConfig(host="127.0.0.1", port=self.port, timeout=0.5)
        )
        self.addCleanup(self.session.close)
        self.service = DirectService(self.session, b"0030")

    def _stop(self) -> None:
        self.stopping.set()
        self.worker.join(timeout=2)

    def test_common_service_commands_through_emulator(self) -> None:
        self.service.beep()
        self.assertEqual(self.service.read_serial_number(), 1)

        self.service.set_decimal_places(0)
        self.service.set_time(time(12, 34, 56))
        self.service.set_date(date(2026, 12, 6))
        self.service.set_scale_number(7)
        self.service.set_sound(False)
        self.service.set_exchange_rate(12345)

        status = self._read_status()
        self.assertEqual(status.decimal_places, 0)
        self.assertEqual(status.current_time, (12, 34, 56))
        self.assertEqual(status.current_date, (6, 12, 26))
        self.assertEqual(status.scale_number, 7)
        self.assertFalse(status.sound_enabled)
        self.assertEqual(status.exchange_rate_units, 12345)

        self.service.change_admin_password("0123")
        self.assertEqual(self.service.read_serial_number(), 1)

    def _read_status(self):
        data = self.session.exchange(
            "read_status",
            0x11,
            reply_size=STATUS_SIZE,
            error_sizes=(0, STATUS_SIZE),
        )
        return decode_status(data, 0)


class DirectSerialIntegrationTests(unittest.TestCase):
    def test_rs_only_commands_through_virtual_port(self) -> None:
        if os.name != "posix":
            self.skipTest("requires a POSIX pseudo-terminal")
            return
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        stopping = Event()

        def serve() -> None:
            scale = Scale()
            try:
                protocol = SerialProtocol(scale)
                while not stopping.is_set():
                    ready, _, _ = select.select([master], [], [], 0.005)
                    received = os.read(master, 1024) if ready else b""
                    for response in protocol.step(received):
                        os.write(master, response)
                        if response.startswith(b"\x02"):
                            protocol.response_transmitted()
            finally:
                scale.close()

        session = SerialSession(SerialConfig(port=os.ttyname(slave), timeout=1.0))
        session.open()
        self.addCleanup(session.close)
        worker = Thread(target=serve, daemon=True)
        worker.start()
        try:
            service = DirectService(session, b"0030", serial=True)
            service.beep()
            service.set_exchange_parameters(9600, 200)
            self.assertEqual(
                service.read_exchange_parameters(),
                ExchangeParameters(baud_rate=9600, timeout=200),
            )

            service.set_decimal_places(0)
            service.set_scale_number(9)
            service.set_sound(False)
            service.change_admin_password("1234")
            self.assertEqual(service.read_serial_number(), 1)

            service.restore_defaults()
            self.assertEqual(
                service.read_exchange_parameters(),
                ExchangeParameters(baud_rate=9600, timeout=100),
            )
            self.assertEqual(service.read_serial_number(), 1)
            status = self._read_status(session)
            self.assertEqual(status.decimal_places, 2)
            self.assertEqual(status.scale_number, 1)
            self.assertTrue(status.sound_enabled)
        finally:
            stopping.set()
            worker.join(timeout=2)
        self.assertFalse(worker.is_alive())

    def _read_status(self, session: SerialSession):
        data = session.exchange(
            "read_status",
            0x11,
            reply_size=STATUS_SIZE,
            error_sizes=(0, STATUS_SIZE),
        )
        return decode_status(data, 0)


if __name__ == "__main__":
    unittest.main()
