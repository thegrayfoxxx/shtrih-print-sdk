from unittest import TestCase
from unittest.mock import patch

from shtrih_print_sdk import (
    DeviceError,
    DriverConfig,
    DriverError,
    DriverSerialConfig,
    ExchangeParameters,
    ExtendedPlu,
    PluDate,
    ScaleClient,
    ScaleError,
    UdpConfig,
)
from shtrih_print_sdk._wire import driver_wire_data, lrc


class UdpConfigTests(TestCase):
    def test_default_ports_distinguish_local_and_remote(self) -> None:
        config = UdpConfig(host="127.0.0.1")

        self.assertEqual(config.port, 1111)
        self.assertEqual(config.local_port, 0)

    def test_credentials_keep_leading_zeroes_and_stay_out_of_repr(self) -> None:
        config = UdpConfig(
            host="127.0.0.1",
            admin_password="0123",
            special_password="ABCD",
        )

        self.assertEqual(config.admin_password, "0123")
        self.assertNotIn("0123", repr(config))
        self.assertNotIn("ABCD", repr(config))

    def test_rejects_invalid_endpoints_timeouts_and_passwords(self) -> None:
        for port in (0, 65536):
            with self.subTest(port=port), self.assertRaises(ValueError):
                UdpConfig(host="127.0.0.1", port=port)

        for port in (-1, 65536):
            with self.subTest(local_port=port), self.assertRaises(ValueError):
                UdpConfig(host="127.0.0.1", local_port=port)

        for timeout in (0, -1, float("inf"), float("nan")):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                UdpConfig(host="127.0.0.1", timeout=timeout)

        for password in ("30", "123A", "٠٠٣٠"):
            with self.subTest(admin_password=password), self.assertRaises(ValueError):
                UdpConfig(host="127.0.0.1", admin_password=password)

        for password in ("", "АБВГ"):
            with self.subTest(special_password=password), self.assertRaises(ValueError):
                UdpConfig(host="127.0.0.1", special_password=password)

        with self.assertRaises(ValueError):
            UdpConfig(host=" ")

        with self.assertRaises(ValueError):
            UdpConfig(host="127.0.0.1", local_host="")


class DeviceErrorTests(TestCase):
    def test_preserves_device_result_for_callers(self) -> None:
        error = DeviceError("read_plu", 140, "PLU not found")

        self.assertIsInstance(error, ScaleError)
        self.assertEqual(error.code, 140)
        self.assertEqual(error.operation, "read_plu")
        self.assertIn("PLU not found", str(error))


class DriverConfigTests(TestCase):
    def test_driver_serial_settings_and_service_dispatch(self) -> None:
        config = DriverSerialConfig(com_number=12, baudrate=19200, timeout_ms=100)
        with (
            patch("shtrih_print_sdk._driver.DriverBridge.start"),
            patch(
                "shtrih_print_sdk._driver.DriverBridge.request",
                side_effect=(
                    {"code": 0, "values": {}},
                    {"code": 0, "values": {"BaudRate": 3, "TimeOut": 100}},
                ),
            ) as request,
            ScaleClient(config) as client,
        ):
            self.assertEqual(
                client.read_exchange_parameters(), ExchangeParameters(19200, 100)
            )
            self.assertEqual(request.call_args_list[0].args, ("open",))
            self.assertEqual(request.call_args_list[0].kwargs["com_number"], 12)
            self.assertEqual(request.call_args_list[0].kwargs["baud_code"], 3)
            request.assert_called_with("read_exchange_parameters", port=0)

    def test_driver_serial_log_requires_valid_lrc_if_present(self) -> None:
        frame = b"\x02\x03\x46\x00\x05"
        self.assertEqual(driver_wire_data(frame.hex(), 0x46, 0, 1), b"\x05")
        serialized = frame + bytes((lrc(frame),))
        self.assertEqual(driver_wire_data(serialized.hex(), 0x46, 0, 1), b"\x05")
        wrong = frame + bytes((lrc(frame) ^ 1,))
        self.assertIsNone(driver_wire_data(wrong.hex(), 0x46, 0, 1))

    def test_driver_timeout_and_credentials(self) -> None:
        config = DriverConfig(host="127.0.0.1", admin_password="0123")
        self.assertNotIn("0123", repr(config))
        with self.assertRaises(ValueError):
            DriverConfig(host="127.0.0.1", timeout=1, bridge_timeout=1)
        with self.assertRaises(ValueError):
            DriverConfig(host="127.0.0.1", timeout=65.536, bridge_timeout=80)

    def test_driver_failure_does_not_open_direct_udp(self) -> None:
        with (
            patch(
                "shtrih_print_sdk._driver.DriverBridge.start",
                side_effect=DriverError("missing"),
            ),
            patch("shtrih_print_sdk._udp.UdpSession.open") as udp_open,
            self.assertRaisesRegex(DriverError, "missing"),
            ScaleClient(DriverConfig(host="127.0.0.1")),
        ):
            self.fail("connection should have failed")
        udp_open.assert_not_called()

    def test_driver_rejects_reserved_expiry_before_opening(self) -> None:
        record = ExtendedPlu(
            number=1,
            item_code=1,
            name="Test",
            price_minor=123,
            expiry_date=PluDate(day=1, month=1, year=1),
        )
        client = ScaleClient(DriverConfig(host="127.0.0.1"))
        with patch("shtrih_print_sdk._driver.DriverBridge.start") as start:
            with self.assertRaises(ValueError):
                client.upload_catalog([record])
            start.assert_not_called()
