import unittest
from unittest.mock import patch

from shtrih_print_sdk import (
    CatalogEntryStatus,
    MessageLine,
    OutcomeUnknownError,
    ScaleClient,
    UdpConfig,
)


class MessageProtocolTests(unittest.TestCase):
    def setUp(self) -> None:
        factory = self.enterContext(
            patch("shtrih_print_sdk._udp.socket", autospec=True)
        )
        self.socket = factory.return_value
        self.socket.send.side_effect = len
        self.client = self.enterContext(ScaleClient(UdpConfig(host="127.0.0.1")))

    def test_batch_timeout_preserves_unknown_outcome_without_retry(self) -> None:
        record = MessageLine(message_number=257, line_number=3, text="Я")
        self.socket.recv.side_effect = TimeoutError
        result = self.client.upload_messages([record])
        self.assertEqual(result.entries[0].status, CatalogEntryStatus.UNKNOWN)
        self.assertIsInstance(result.entries[0].error, OutcomeUnknownError)
        self.socket.send.assert_called_once_with(
            b"\x02\xff\x59" + b"0030" + b"\x01\x01\x01\x03\xdf" + b" " * 49
        )

    def test_duplicate_and_invalid_text_are_rejected_before_writing(self) -> None:
        first = MessageLine(message_number=1, line_number=1, text="Я" * 50)
        invalid_lines = [
            first,
            MessageLine(message_number=1, line_number=2, text="Я" * 51),
            MessageLine(message_number=1, line_number=2, text="🍏"),
            MessageLine(message_number=1, line_number=2, text="Some\0text"),
        ]
        for invalid in invalid_lines:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.client.upload_messages([first, invalid])
        self.socket.send.assert_not_called()

    def test_batch_acknowledgment_only_continues_to_next_block(self) -> None:
        lines = [
            MessageLine(message_number=1, line_number=number, text="Я")
            for number in range(1, 10)
        ]
        self.socket.recv.return_value = b"\x02\x05\x59\x00\x00\x00\x00"
        result = self.client.upload_messages(lines, verify=False)
        self.assertEqual(
            [entry.status for entry in result.entries],
            [CatalogEntryStatus.ACKNOWLEDGED] * 9,
        )
        self.assertEqual(
            [call.args[0][2] for call in self.socket.send.call_args_list], [0x59, 0x59]
        )
