import socket
import unittest
from unittest.mock import patch

from shtrih_print_sdk import UdpConfig
from shtrih_print_sdk._udp import UdpSession
from shtrih_print_sdk.errors import (
    CommandRejectedError,
    DeviceError,
    OutcomeUnknownError,
    ProtocolError,
    ResponseTimeoutError,
    TransportError,
)


class UdpTransportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = UdpConfig(
            host="127.0.0.1", port=1111, local_host="127.0.0.1", local_port=2111
        )
        self.session = UdpSession(self.config)
        self.addCleanup(self.session.close)
        factory = self.enterContext(
            patch("shtrih_print_sdk._udp.socket", autospec=True)
        )
        self.socket = factory.return_value
        self.socket.send.side_effect = len

    def test_sends_batch_with_ff_length_and_binds_local_endpoint(self) -> None:
        self.socket.recv.return_value = b"\x02\x04\x55\x00\x00\x00"
        payload = b"0030\x01" + bytes(82)
        result = self.session.exchange(
            "upload_catalog", 0x55, payload, reply_size=2, modifying=True
        )
        self.assertEqual(result, b"\x00\x00")
        self.socket.bind.assert_called_once_with(("127.0.0.1", 2111))
        self.socket.connect.assert_called_once_with(("127.0.0.1", 1111))
        self.socket.send.assert_called_once_with(b"\x02\xff\x55" + payload)

    def test_mutation_timeout_does_not_resend_or_reuse_socket(self) -> None:
        self.socket.recv.side_effect = socket.timeout
        with self.assertRaises(OutcomeUnknownError) as caught:
            self.session.exchange("write_plu", 0x50, reply_size=0, modifying=True)
        self.assertIsInstance(caught.exception.reason, ResponseTimeoutError)
        self.socket.send.assert_called_once()
        self.socket.close.assert_called_once()
        with self.assertRaises(TransportError):
            self.session.exchange("read_plu", 0x51, reply_size=77)
        self.socket.send.assert_called_once()

    def test_malformed_write_acknowledgment_leaves_unknown_outcome(self) -> None:
        self.socket.recv.return_value = b"\x02\x03\x50\x00\x00"
        with self.assertRaises(OutcomeUnknownError) as caught:
            self.session.exchange("write_plu", 0x50, reply_size=0, modifying=True)
        self.assertIsInstance(caught.exception.reason, ProtocolError)

    def test_preserves_device_failure_payload(self) -> None:
        self.socket.recv.return_value = b"\x02\x04\x55\x82\x05\x00"
        with self.assertRaises(DeviceError) as caught:
            self.session.exchange(
                "upload_catalog", 0x55, reply_size=2, error_sizes=(0, 2), modifying=True
            )
        self.assertEqual(caught.exception.code, 130)
        self.assertEqual(caught.exception.data, b"\x05\x00")
        self.socket.close.assert_not_called()

    def test_nak_is_a_rejection(self) -> None:
        self.socket.recv.return_value = b"\x15"
        with self.assertRaises(CommandRejectedError):
            self.session.exchange("write_plu", 0x50, reply_size=0, modifying=True)
        self.socket.close.assert_not_called()
