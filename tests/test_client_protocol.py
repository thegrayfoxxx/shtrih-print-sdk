import unittest
from unittest.mock import patch

from shtrih_print_sdk import (
    CatalogEntryStatus,
    DeviceError,
    ExtendedPlu,
    OutcomeUnknownError,
    PluDate,
    ScaleClient,
    UdpConfig,
)


class ClientProtocolTests(unittest.TestCase):
    def setUp(self) -> None:
        factory = self.enterContext(
            patch("shtrih_print_sdk._udp.socket", autospec=True)
        )
        self.socket = factory.return_value
        self.socket.send.side_effect = len
        self.client = self.enterContext(ScaleClient(UdpConfig(host="127.0.0.1")))

    def test_status_warnings_keep_unaffected_data(self) -> None:
        payload = bytearray(72)
        payload[:2] = b"45"
        payload[7:12] = b"\xac\x58\x01\x00\x02"
        payload[21:27] = b"\x1d\x02\x1c\x13\x2d\x03"
        payload[38:40] = b"\xf6\xff"
        self.socket.recv.return_value = b"\x02\x4a\x11\xa5" + payload
        result = self.client.read_status()
        self.assertEqual(result.result_code, 165)
        self.assertEqual(result.weight_grams, -10)
        self.assertEqual(result.plu_capacity, 22700)
        self.assertIsNone(result.current_date)
        self.assertIsNone(result.current_time)

        self.socket.recv.return_value = b"\x02\x4a\x11\xa8" + payload
        result = self.client.read_status()
        self.assertEqual(result.result_code, 168)
        self.assertEqual(result.weight_grams, -10)
        self.assertEqual(result.current_date, (29, 2, 28))
        self.assertEqual(result.current_time, (19, 45, 3))
        self.assertIsNone(result.plu_capacity)
        self.assertIsNone(result.message_capacity)
        self.assertIsNone(result.lines_per_message)

    def test_unfixed_weight_keeps_device_error_code(self) -> None:
        self.socket.recv.return_value = b"\x02\x02\x38\x98"
        with self.assertRaises(DeviceError) as caught:
            self.client.read_weight()
        self.assertEqual(caught.exception.code, 152)
        self.socket.send.assert_called_once_with(b"\x02\x05\x380030")

    def test_extended_plu_exact_wire_fields(self) -> None:
        self.socket.recv.return_value = b"\x02\x02\x57\x00"
        self.client.write_extended_plu(
            ExtendedPlu(
                number=257,
                item_code=0x12345,
                name="Я",
                price_minor=0xABC12,
                label_format=9,
                barcode_format=12,
                prefix_type=4,
                image_mask=5,
                piece_goods=True,
                rostest="ABCD",
                expiry_date=PluDate(day=29, month=2, year=28),
            )
        )
        expected = (
            b"\x02\x57\x57"
            + b"0030"
            + b"\x01\x01"
            + b"\x45\x23\x01\x00"
            + b"\xdf"
            + bytes(55)
            + b"\x12\xbc\x0a\xc9"
            + bytes(8)
            + b"\xc5ABCD\x1d\x02\x1c"
        )
        self.socket.send.assert_called_once_with(expected)

    def test_upload_lost_reply_keeps_current_block_unknown(self) -> None:
        records = [
            ExtendedPlu(number=number, item_code=number, name="Я", price_minor=100)
            for number in range(1, 8)
        ]
        self.socket.recv.side_effect = TimeoutError
        result = self.client.upload_catalog(records)
        self.assertEqual(
            [entry.status for entry in result.entries],
            [CatalogEntryStatus.UNKNOWN] * 6 + [CatalogEntryStatus.NOT_SENT],
        )
        self.assertIsInstance(result.entries[0].error, OutcomeUnknownError)
        self.socket.send.assert_called_once()

    def test_batch_error_without_record_can_be_an_explicit_rejection(self) -> None:
        record = ExtendedPlu(number=1, item_code=2, name="Я", price_minor=100)
        for reply, status in (
            (b"\x02\x02\x55\x7a", CatalogEntryStatus.REJECTED),  # Invalid password.
            (b"\x02\x04\x55\x7c\0\0", CatalogEntryStatus.REJECTED),  # Bad count.
            (b"\x02\x02\x55\x82", CatalogEntryStatus.UNKNOWN),  # Missing failed PLU.
        ):
            with self.subTest(reply=reply):
                self.socket.recv.return_value = reply
                result = self.client.upload_catalog([record])
                self.assertEqual(result.entries[0].status, status)
                self.assertIsInstance(result.entries[0].error, DeviceError)

    def test_upload_acknowledgment_without_readback_is_not_verification(self) -> None:
        record = ExtendedPlu(number=1, item_code=2, name="Я", price_minor=100)
        self.socket.recv.side_effect = [b"\x02\x04\x55\x00\x00\x00", TimeoutError]
        result = self.client.upload_catalog([record])
        self.assertFalse(result.all_verified)
        self.assertEqual(result.entries[0].status, CatalogEntryStatus.ACKNOWLEDGED)

    def test_upload_mismatching_readback_is_reported(self) -> None:
        record = ExtendedPlu(number=1, item_code=2, name="Я", price_minor=100)
        self.socket.recv.side_effect = [
            b"\x02\x04\x55\x00\x00\x00",
            b"\x02\x52\x58\x00" + bytes(80),
        ]
        result = self.client.upload_catalog([record])
        self.assertFalse(result.all_verified)
        self.assertEqual(
            result.entries[0].status, CatalogEntryStatus.VERIFICATION_FAILED
        )

    def test_batch_acknowledgment_only_continues_to_next_block(self) -> None:
        records = [
            ExtendedPlu(number=number, item_code=number, name="Я", price_minor=100)
            for number in range(1, 8)
        ]
        self.socket.recv.return_value = b"\x02\x04\x55\x00\x00\x00"
        result = self.client.upload_catalog_blocks(records, verify=False)
        self.assertEqual(
            [entry.status for entry in result.entries],
            [CatalogEntryStatus.ACKNOWLEDGED] * 7,
        )
        self.assertEqual(
            [call.args[0][2] for call in self.socket.send.call_args_list], [0x55, 0x55]
        )
