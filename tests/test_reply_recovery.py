import socket
import unittest
from unittest.mock import call, patch

from shtrih_print_sdk import (
    DeviceError,
    OutcomeUnknownError,
    ScaleClient,
    SerialConfig,
    SessionBusyError,
    TransportError,
    UdpConfig,
)


class SynchronizedUdpTests(unittest.TestCase):
    def setUp(self) -> None:
        factory = self.enterContext(
            patch("shtrih_print_sdk._udp.socket", autospec=True)
        )
        self.socket = factory.return_value
        self.socket.send.side_effect = len
        self.sleep = self.enterContext(patch("shtrih_print_sdk._udp.sleep"))
        self.client = self.enterContext(
            ScaleClient(UdpConfig(host="127.0.0.1", synchronize=True))
        )

    def test_recovers_lost_response_and_confirmation_without_repeating_tare(
        self,
    ) -> None:
        response = bytes.fromhex("03 02 31 00")
        self.socket.recv.side_effect = [
            b"\x06",
            socket.timeout,
            b"\x15",
            response,
            b"\x15",
            response,
            b"\x06",
        ]
        self.client.tare_current()
        self.assertEqual(
            self.socket.send.call_args_list,
            [
                call(b"\x05"),
                call(b"\x03\x05\x31" + b"0000"),
                call(b"\x05"),
                call(b"\x05"),
                call(b"\x06"),
                call(b"\x05"),
                call(b"\x05"),
                call(b"\x06"),
                call(b"\x05"),
            ],
        )
        self.assertEqual(self.sleep.call_args_list, [call(1.0), call(1.0)])

    def test_device_error_is_acknowledged_and_plain_commands_stay_plain(self) -> None:
        self.socket.recv.side_effect = [
            b"\x06",
            bytes.fromhex("03 02 30 96"),
            b"\x06",
            bytes.fromhex("02 04 38 00 e2 04"),
        ]
        with self.assertRaises(DeviceError) as caught:
            self.client.zero()
        self.assertEqual(caught.exception.code, 150)
        self.assertEqual(self.client.read_weight(), 1250)
        self.assertEqual(
            self.socket.send.call_args_list[-3:],
            [
                call(b"\x06"),
                call(b"\x05"),
                call(b"\x02\x05\x38" + b"0030"),
            ],
        )

    def test_busy_before_command_is_not_an_unknown_write(self) -> None:
        self.socket.recv.return_value = b"\x0b" + bytes(6)
        with self.assertRaises(SessionBusyError):
            self.client.tare_current()
        self.socket.send.assert_called_once_with(b"\x05")

    def test_no_saved_reply_never_resends_modifying_command(self) -> None:
        self.socket.recv.side_effect = [b"\x06", socket.timeout, b"\x06"]
        with self.assertRaises(OutcomeUnknownError):
            self.client.tare_current()
        self.assertEqual(
            self.socket.send.call_args_list,
            [
                call(b"\x05"),
                call(b"\x03\x05\x31" + b"0000"),
                call(b"\x05"),
            ],
        )

    def test_known_response_survives_confirmation_failure(self) -> None:
        self.socket.recv.side_effect = [
            b"\x06",
            bytes.fromhex("03 02 31 00"),
            socket.timeout,
            socket.timeout,
            socket.timeout,
        ]
        self.client.tare_current()
        with self.assertRaises(TransportError):
            self.client.read_weight()


class SerialRecoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        factory = self.enterContext(patch("serial.Serial", autospec=True))
        self.port = factory.return_value
        self.port.write.side_effect = len
        self.client = self.enterContext(ScaleClient(SerialConfig(port="COM3")))

    def test_corrupted_response_is_rejected_and_replayed(self) -> None:
        self.port.read.side_effect = [
            b"\x15",
            b"\x06",
            b"\x06",
            b"\x02\x02",
            b"\x31\x00\x00",
            b"\x06",
            b"\x02\x02",
            b"\x31\x00\x33",
        ]
        self.client.tare_current()
        self.assertEqual(
            self.port.write.call_args_list,
            [
                call(b"\x05"),
                call(b"\x02\x05\x31" + b"0000" + b"\x34"),
                call(b"\x05"),
                call(b"\x15"),
                call(b"\x05"),
                call(b"\x06"),
            ],
        )

    def test_recovers_response_when_command_ack_was_lost(self) -> None:
        self.port.read.side_effect = [
            b"\x15",
            b"",
            b"\x06",
            b"\x02\x02",
            b"\x31\x00\x33",
        ]
        self.client.tare_current()
        self.assertEqual(
            self.port.write.call_args_list,
            [
                call(b"\x05"),
                call(b"\x02\x05\x31" + b"0000" + b"\x34"),
                call(b"\x05"),
                call(b"\x06"),
            ],
        )

    def test_pending_reply_prevents_starting_a_new_command(self) -> None:
        self.port.read.return_value = b"\x06"
        with self.assertRaises(SessionBusyError):
            self.client.tare_current()
        self.port.write.assert_called_once_with(b"\x05")

    def test_no_reply_after_command_keeps_outcome_unknown(self) -> None:
        self.port.read.side_effect = [b"\x15", b"\x06", b"", b"", b""]
        with self.assertRaises(OutcomeUnknownError):
            self.client.tare_current()
        self.port.close.assert_called_once()
