import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from datetime import date
from datetime import time as wall_time
from pathlib import Path
from threading import Thread

from shtrih_print_sdk import (
    BarcodePrefixKind,
    BasicPlu,
    BroadcastCounts,
    CatalogEntryStatus,
    DeviceError,
    DriverConfig,
    DriverError,
    ExtendedPlu,
    ExtraLabelElement,
    FunctionKey,
    GoodsType,
    HotkeyFunction,
    LabelElement,
    LabelImageSize,
    LabelPosition,
    MessageLine,
    OutcomeUnknownError,
    PluDate,
    PrintableField,
    ScaleClient,
    ScaleSetting,
    UdpConfig,
    UnsupportedOperationError,
)


class EmulatorTestCase(unittest.TestCase):
    enable_console = False
    store_database = False
    scale_model = "standard"

    def setUp(self) -> None:
        host = "127.0.0.1"
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reservation:
            reservation.bind((host, 0))
            port = reservation.getsockname()[1]
        log = self.enterContext(tempfile.TemporaryFile())
        self.database = None
        if self.store_database:
            self.database = (
                Path(self.enterContext(tempfile.TemporaryDirectory())) / "scale.db"
            )
        process = subprocess.Popen(
            [
                sys.executable,
                "-X",
                "utf8",
                "-m",
                "shtrih_print_emulator",
                "--host",
                host,
                "--port",
                str(port),
                "--mass",
                "1250",
                "--model",
                self.scale_model,
                *(
                    ["--database", str(self.database)]
                    if self.database is not None
                    else []
                ),
                *(["--console"] if self.enable_console else []),
            ],
            stdin=subprocess.PIPE if self.enable_console else None,
            stdout=log,
            stderr=log,
        )
        self.console = process.stdin
        if self.console is not None:
            self.addCleanup(self.console.close)
        self.addCleanup(self._stop, process)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.settimeout(0.1)
            probe.connect((host, port))
            deadline = time.monotonic() + 5.0
            while process.poll() is None and time.monotonic() < deadline:
                try:
                    probe.send(b"\x05")
                    if probe.recv(16) == b"\x06":
                        break
                except (TimeoutError, ConnectionError):
                    continue
            else:
                self._stop(process)
                log.seek(0)
                self.fail(log.read().decode("utf-8", errors="replace"))
        self.host = host
        self.port = port

    @staticmethod
    def _stop(process: subprocess.Popen[bytes]) -> None:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)

    def enable_messages(self) -> None:
        # A fresh emulator database can switch layouts without clearing user data.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as control:
            control.settimeout(1)
            control.connect((self.host, self.port))
            control.send(b"\x02\x06\xd5" + b"0030\x01")
            self.assertEqual(control.recv(16), b"\x02\x02\xd5\x00")

    def check_message_operations(self, client: ScaleClient) -> None:
        record = MessageLine(message_number=1, line_number=2, text="Состав: яблоки")
        self.assertEqual(client.read_status().lines_per_message, 4)
        self.assertEqual(client.read_message_line(1, 2).text, "")
        client.write_message_line(record)
        self.assertEqual(client.read_message_line(1, 2), record)
        lines = [
            MessageLine(
                message_number=index // 4 + 1,
                line_number=index % 4 + 1,
                text=f"{index}: " + "Я" * 47,
            )
            for index in range(9)
        ]
        result = client.upload_messages(lines)
        self.assertTrue(result.all_verified, result)
        self.assertEqual(client.read_message_line(3, 1), lines[-1])
        client.write_message_line(MessageLine(message_number=1, line_number=2, text=""))
        self.assertEqual(client.read_message_line(1, 2).text, "")

    def check_partial_message_batch(self, client: ScaleClient) -> None:
        first = MessageLine(message_number=1, line_number=1, text="Принята")
        invalid = MessageLine(message_number=1, line_number=5, text="Нет строки")
        later = [
            MessageLine(message_number=index, line_number=1, text="Пропущена")
            for index in range(2, 9)
        ]
        result = client.upload_messages([first, invalid, *later])
        self.assertEqual(
            [entry.status for entry in result.entries],
            [CatalogEntryStatus.VERIFIED, CatalogEntryStatus.REJECTED]
            + [CatalogEntryStatus.SKIPPED] * 6
            + [CatalogEntryStatus.NOT_SENT],
        )
        error = result.entries[1].error
        self.assertIsInstance(error, DeviceError)
        assert isinstance(error, DeviceError)
        self.assertEqual((error.code, error.data), (129, b"\x01\0\x05"))
        self.assertEqual(client.read_message_line(1, 1), first)
        self.assertEqual(client.read_message_line(2, 1).text, "")

    def check_weighing_and_sales(self, client: ScaleClient) -> None:
        record = BasicPlu(number=1, item_code=1, name="Яблоки", price_minor=800)
        client.write_plu(record)
        client.select_plu(1)
        client.set_tare(250)
        state = client.read_weighing_state()
        self.assertEqual((state.weight_grams, state.tare_grams), (1000, 250))
        self.assertTrue(state.weight_fixed)
        self.assertEqual(client.read_weighing().cost_minor, 800)
        client.set_price(900)
        self.assertEqual(client.read_weighing().cost_minor, 900)
        self.assertEqual(client.read_plu(1).price_minor, 800)
        client.set_currency_equivalent(True)
        self.assertTrue(client.read_status().currency_enabled)
        client.set_currency_equivalent(False)
        with self.assertRaises(DeviceError) as zero_error:
            client.zero()
        self.assertEqual(zero_error.exception.code, 150)
        client.tare_current()
        display = client.read_weighing()
        self.assertEqual(
            (display.result_code, display.weight_grams, display.cost_minor),
            (152, 0, None),
        )
        client.set_tare(0)
        client.select_plu(0)
        client.set_goods_type(GoodsType.PIECE)
        client.set_quantity(3)
        client.set_price(250)
        display = client.read_weighing()
        self.assertEqual((display.quantity, display.cost_minor), (3, 750))
        client.set_price(999999)
        display = client.read_weighing()
        self.assertEqual(
            (display.result_code, display.quantity, display.cost_minor), (153, 3, None)
        )
        client.select_plu(1)
        client.set_prepack(True)
        client.add_to_summator()
        summator = client.read_summator()
        self.assertEqual(
            (summator.total_minor, summator.amount, summator.operations),
            (1000, 1250, 1),
        )
        client.undo_summator()
        self.assertEqual(client.read_summator().operations, 0)
        client.add_to_summator()
        client.clear_summator()
        client.set_prepack(False)
        self.assertEqual(client.read_plu_sales_totals(1).sales_count, 0)
        # A host addition is not a recorded sale. Generate an operator sale in the emulator.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as control:
            control.settimeout(1)
            control.connect((self.host, self.port))
            control.send(b"\x02\x06\x87" + b"0030\x01")
            self.assertEqual(control.recv(16), b"\x02\x02\x87\x00")
            control.send(b"\x02\x06\x08" + b"0000\x15")
            self.assertEqual(control.recv(16), b"\x02\x02\x08\x00")
        totals = client.read_plu_sales_totals(1)
        self.assertEqual(
            (totals.total_minor, totals.amount, totals.sales_count), (1000, 1250, 1)
        )
        self.assertEqual(client.read_sales_totals().catalog_minor, 1000)
        client.clear_sales_totals()
        deadline = time.monotonic() + 3
        mode = client.read_mode()
        while mode.sales_clearing and time.monotonic() < deadline:
            time.sleep(0.02)
            mode = client.read_mode()
        self.assertFalse(mode.sales_clearing)
        self.assertFalse(mode.sales_clear_failed)
        self.assertEqual(client.read_sales_totals().catalog_minor, 0)
        self.assertEqual(client.read_plu_sales_totals(1).sales_count, 0)
        self.assertEqual(client.read_plu(1), record)

    def check_printing_and_label_layout(self, client: ScaleClient) -> None:
        self.assertTrue(client.read_printer_status().paper_present)
        client.feed_label()
        builtin = client.read_label_layout(0)
        with self.assertRaises(ValueError):
            client.write_label_layout(builtin)
        positions = dict(builtin.positions)
        positions[LabelElement.BARCODE] = LabelPosition(x_mm=4, y_mm=6)
        positions[LabelElement.FRAME_START] = LabelPosition(x_mm=1, y_mm=1)
        positions[LabelElement.FRAME_END] = LabelPosition(x_mm=49, y_mm=40)
        layout = replace(
            builtin,
            format_number=10,
            length_mm=45,
            positions=positions,
            barcode_height_mm=8,
        )
        client.write_label_layout(layout)
        self.assertEqual(client.read_label_layout(10), layout)
        client.set_label_format(10)
        self.assertEqual(client.read_label_format(), 10)
        client.set_barcode_format(6)
        self.assertEqual(client.read_barcode_format(), 6)
        client.set_barcode_prefix_type(2)
        self.assertEqual(client.read_barcode_prefix_type(), 2)
        client.set_barcode_prefix(BarcodePrefixKind.WEIGHT, 23)
        client.set_barcode_prefix(BarcodePrefixKind.PIECE, 24)
        client.set_barcode_prefix(BarcodePrefixKind.TOTAL, 29)
        prefixes = client.read_barcode_prefixes()
        self.assertEqual(
            (prefixes.weight, prefixes.piece, prefixes.total), (23, 24, 29)
        )
        client.set_gs1_prefix(460)
        self.assertEqual(client.read_gs1_prefix(), 460)
        client.set_gs1_company(1234567)
        self.assertEqual(client.read_gs1_company(), 1234567)
        client.set_ean5_mode(2)
        self.assertEqual(client.read_ean5_mode(), 2)
        client.write_plu(
            BasicPlu(number=1, item_code=1, name="Яблоки", price_minor=800)
        )
        client.select_plu(1)
        first_number = client.read_status().label_number
        receipt = client.print_label()
        self.assertEqual(
            (receipt.cost_minor, receipt.amount, receipt.goods_type), (1000, 1250, 0)
        )
        self.assertFalse(receipt.partial)
        self.assertTrue(client.read_printer_status().label_present)
        self.assertEqual(client.read_plu_sales_totals(1).sales_count, 0)
        client.add_to_summator()
        self.assertFalse(client.print_total_label().partial)
        self.assertEqual(client.read_summator().operations, 0)
        self.assertFalse(client.print_test_label().partial)
        self.assertFalse(client.print_sales_report().partial)
        self.assertFalse(client.print_sales_report(1).partial)
        self.assertEqual(client.read_status().label_number, first_number + 5)


class UdpIntegrationTests(EmulatorTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.client = self.enterContext(
            ScaleClient(UdpConfig(host=self.host, port=self.port))
        )

    def test_identification_status_and_fixed_weight(self) -> None:
        identity = self.client.identify()
        self.assertIn("ШТРИХ-ПРИНТ", identity.name)
        self.assertEqual((identity.protocol_major, identity.protocol_minor), (1, 6))
        status = self.client.read_status()
        self.assertEqual(status.firmware_version, "4.5")
        self.assertEqual(status.plu_capacity, 22700)
        self.assertEqual(status.weight_grams, 1250)
        self.assertIsNone(status.quantity)
        self.assertTrue(status.weight_fixed)
        self.assertEqual(self.client.read_weight(), 1250)

    def test_round_trip_basic_and_extended_plu(self) -> None:
        basic = BasicPlu(
            number=1,
            item_code=1234,
            name="Яблоки",
            second_name="Красные",
            price_minor=12990,
            shelf_life_days=182,
            tare_grams=200,
            image_number=2,
            group_code_or_date=123,
            rostest="AB12",
        )
        self.client.write_plu(basic)
        self.assertEqual(self.client.read_plu(basic.number), basic)
        extended = ExtendedPlu(
            number=2,
            item_code=4321,
            name="Яблоки",
            price_minor=876543,
            label_format=10,
            barcode_format=12,
            prefix_type=4,
            image_mask=5,
            piece_goods=True,
            expiry_date=PluDate(day=29, month=2, year=28),
        )
        self.client.write_extended_plu(extended)
        self.assertEqual(self.client.read_extended_plu(extended.number), extended)

    def test_upload_more_than_one_block_and_verify_every_record(self) -> None:
        basic = BasicPlu(number=8, item_code=108, name="Морковь", price_minor=5000)
        extended = [
            ExtendedPlu(
                number=n, item_code=100 + n, name="Яблоки", price_minor=1000 + n
            )
            for n in range(1, 8)
        ]
        result = self.client.upload_catalog([*extended, basic])
        self.assertTrue(result.all_verified)
        self.assertEqual(
            [entry.plu_number for entry in result.entries], list(range(1, 9))
        )
        self.assertEqual(self.client.read_extended_plu(7), extended[-1])
        self.assertEqual(self.client.read_plu(8), basic)

    def test_partial_batch_reports_prefix_failure_and_skipped_records(self) -> None:
        capacity = self.client.read_status().plu_capacity
        assert capacity is not None
        prefix = ExtendedPlu(number=1, item_code=101, name="Первая", price_minor=100)
        invalid = ExtendedPlu(
            number=capacity + 1, item_code=102, name="Вне базы", price_minor=101
        )
        suffix = ExtendedPlu(
            number=2, item_code=103, name="Не отправлена", price_minor=102
        )
        later = BasicPlu(number=3, item_code=104, name="Не отправлена", price_minor=103)
        result = self.client.upload_catalog([prefix, invalid, suffix, later])
        self.assertFalse(result.all_verified)
        self.assertEqual(
            [entry.status for entry in result.entries],
            [
                CatalogEntryStatus.VERIFIED,
                CatalogEntryStatus.REJECTED,
                CatalogEntryStatus.SKIPPED,
                CatalogEntryStatus.NOT_SENT,
            ],
        )
        self.assertEqual(self.client.read_extended_plu(1), prefix)
        with self.assertRaises(DeviceError):
            self.client.read_extended_plu(2)
        with self.assertRaises(DeviceError):
            self.client.read_plu(3)

    def test_upload_prevalidates_input_before_first_write(self) -> None:
        first = BasicPlu(number=1, item_code=101, name="Первая", price_minor=100)
        invalid = BasicPlu(number=2, item_code=102, name="🍏", price_minor=101)
        with self.assertRaises(ValueError):
            self.client.upload_catalog([first, invalid])
        with self.assertRaises(ValueError):
            self.client.upload_catalog([first, first])
        with self.assertRaises(DeviceError):
            self.client.read_plu(first.number)

    def test_message_line_operations_and_block_upload(self) -> None:
        self.enable_messages()
        self.check_message_operations(self.client)

    def test_partial_message_upload_keeps_preceding_lines(self) -> None:
        self.enable_messages()
        self.check_partial_message_batch(self.client)

    def test_weighing_prepack_and_sales(self) -> None:
        self.check_weighing_and_sales(self.client)

    def test_printing_templates_and_barcodes(self) -> None:
        self.check_printing_and_label_layout(self.client)


@unittest.skipUnless(
    sys.platform == "win32" and os.environ.get("SHTRIH_TEST_DRIVER") == "1",
    "requires Windows with AddIn.DrvLP and SHTRIH_TEST_DRIVER=1",
)
class DriverIntegrationTests(EmulatorTestCase):
    def test_driver_controls_broadcast_reception(self) -> None:
        with ScaleClient(DriverConfig(host=self.host, port=self.port)) as driver:
            driver.enable_broadcast()
            self.assertEqual(
                driver.finish_broadcast(), BroadcastCounts(received=0, succeeded=0)
            )

    def test_driver_service_commands_match_udp(self) -> None:
        with ScaleClient(UdpConfig(host=self.host, port=self.port)) as direct:
            expected_serial = direct.read_serial_number()
        with ScaleClient(DriverConfig(host=self.host, port=self.port)) as driver:
            self.assertEqual(driver.read_serial_number(), expected_serial)
            driver.beep()
            driver.set_decimal_places(0)
            # Zero has the same wire representation in DrvLP and the emulator.
            driver.set_exchange_rate(0)
            driver.set_date(date(2026, 11, 25))
            driver.set_time(wall_time(13, 42))
            driver.set_scale_number(7)
            driver.set_sound(False)
            driver.change_admin_password("1423")
        with ScaleClient(
            UdpConfig(host=self.host, port=self.port, admin_password="1423")
        ) as direct:
            self.assertEqual(direct.read_serial_number(), expected_serial)
            status = direct.read_status()
            self.assertEqual(status.decimal_places, 0)
            self.assertEqual(status.exchange_rate_units, 0)
            self.assertEqual(status.current_date, (25, 11, 26))
            self.assertIsNotNone(status.current_time)
            self.assertEqual((status.current_time or ())[:2], (13, 42))
            self.assertEqual(status.scale_number, 7)
            self.assertFalse(status.sound_enabled)

    def test_driver_catalog_administration(self) -> None:
        with ScaleClient(DriverConfig(host=self.host, port=self.port)) as driver:
            self.assertEqual(driver.read_plu_capacity(), 22700)
            self.assertEqual(driver.read_message_capacity(), 0)
            self.assertEqual(driver.read_message_line_count(), 0)
            self.assertEqual(driver.find_empty_plu(), 1)
            driver.write_name_line_count(2)
            self.assertEqual(driver.read_name_line_count(), 2)
            driver.set_fast_load(True)
            driver.set_fast_load(False)
            driver.write_plu(
                BasicPlu(number=1, item_code=567, name="Груши", price_minor=100)
            )
            self.assertEqual(driver.find_plu_by_item_code(567), 1)
            with self.assertRaises(DeviceError) as nonempty:
                driver.write_db_structure(1)
            self.assertEqual(nonempty.exception.code, 155)
            driver.delete_plu(1)
            self.assertEqual(driver.find_empty_plu(), 1)
            driver.write_db_structure(1)
            driver.clear_goods_db()
            deadline = time.monotonic() + 3
            while driver.read_mode().mode_flags:
                if time.monotonic() >= deadline:
                    self.fail("catalog clearing did not complete")
                time.sleep(0.01)
            self.assertEqual(driver.read_plu_capacity(), 13700)
            self.assertEqual(driver.read_message_capacity(), 4000)
            self.assertEqual(driver.read_message_line_count(), 4)

    def test_driver_native_catalog_blocks(self) -> None:
        records = [
            ExtendedPlu(
                number=number,
                item_code=number + 100,
                name="Яблоки",
                price_minor=number * 101,
                image_mask=1,
                label_format=10,
                barcode_format=5,
                prefix_type=2,
            )
            for number in range(1, 9)
        ]
        with ScaleClient(DriverConfig(host=self.host, port=self.port)) as driver:
            result = driver.upload_catalog_blocks(records)
            self.assertTrue(result.all_verified, result)
        with ScaleClient(UdpConfig(host=self.host, port=self.port)) as direct:
            self.assertEqual(
                [direct.read_extended_plu(record.number) for record in records], records
            )

    def test_driver_native_catalog_block_stops_at_failed_record(self) -> None:
        records = [
            ExtendedPlu(
                number=number,
                item_code=number,
                name="Тест",
                price_minor=250,
                message_number=int(number == 2),
            )
            for number in range(1, 8)
        ]
        with ScaleClient(DriverConfig(host=self.host, port=self.port)) as driver:
            result = driver.upload_catalog_blocks(records)
            self.assertEqual(
                [entry.status for entry in result.entries],
                [
                    CatalogEntryStatus.VERIFIED,
                    CatalogEntryStatus.REJECTED,
                    *([CatalogEntryStatus.SKIPPED] * 4),
                    CatalogEntryStatus.NOT_SENT,
                ],
            )

    def test_driver_printing_templates_and_barcodes(self) -> None:
        with ScaleClient(DriverConfig(host=self.host, port=self.port)) as driver:
            self.check_printing_and_label_layout(driver)
            layout = driver.read_label_layout(10)
            positions = {
                **layout.positions,
                LabelElement.BARCODE: LabelPosition(x_mm=4, y_mm=26),
            }
            with self.assertRaisesRegex(ValueError, "encoded exactly"):
                driver.write_label_layout(replace(layout, positions=positions))
        with ScaleClient(UdpConfig(host=self.host, port=self.port)) as direct:
            self.assertEqual(direct.read_label_layout(10).length_mm, 45)
            self.assertEqual(
                direct.read_label_layout(10).positions[LabelElement.BARCODE].y_mm, 6
            )
            self.assertEqual(direct.read_barcode_prefixes().total, 29)

    def test_driver_weighing_prepack_and_sales(self) -> None:
        with ScaleClient(DriverConfig(host=self.host, port=self.port)) as driver:
            self.check_weighing_and_sales(driver)

    def test_driver_message_line_operations_and_block_upload(self) -> None:
        self.enable_messages()
        with ScaleClient(DriverConfig(host=self.host, port=self.port)) as driver:
            self.check_message_operations(driver)
        with ScaleClient(UdpConfig(host=self.host, port=self.port)) as direct:
            self.assertEqual(direct.read_message_line(3, 1).text, "8: " + "Я" * 47)

    def test_driver_partial_message_upload_keeps_preceding_lines(self) -> None:
        self.enable_messages()
        with ScaleClient(DriverConfig(host=self.host, port=self.port)) as driver:
            self.check_partial_message_batch(driver)

    def test_driver_roundtrip_matches_direct_udp(self) -> None:
        basic = BasicPlu(
            number=1,
            item_code=1234,
            name="Яблоки",
            price_minor=12990,
            tare_grams=200,
            image_number=2,
            group_code_or_date=123,
            rostest="ABCD",
        )
        item = ExtendedPlu(
            number=2,
            item_code=555555,
            name="Груши",
            price_minor=987654,
            tare_grams=205,
            image_mask=5,
            barcode_format=12,
            label_format=9,
            prefix_type=4,
            piece_goods=True,
            expiry_date=PluDate(day=29, month=2, year=28),
        )
        empty_date = ExtendedPlu(number=3, item_code=47, name="Без даты", price_minor=2)
        with (
            ScaleClient(DriverConfig(host=self.host, port=self.port)) as driver,
            ScaleClient(UdpConfig(host=self.host, port=self.port)) as udp,
        ):
            self.assertEqual(driver.identify().name, udp.identify().name)
            self.assertEqual(driver.read_status().weight_grams, 1250)
            self.assertEqual(
                driver.read_status().plu_capacity, udp.read_status().plu_capacity
            )
            self.assertEqual(driver.read_weight(), 1250)
            driver.write_plu(basic)
            self.assertEqual(driver.read_plu(1), basic)
            self.assertEqual(udp.read_plu(1), basic)
            driver.write_extended_plu(item)
            self.assertEqual(driver.read_extended_plu(2), item)
            self.assertEqual(udp.read_extended_plu(2), item)
            result = driver.upload_catalog([basic, item, empty_date])
            self.assertTrue(result.all_verified, result)
            self.assertEqual(udp.read_extended_plu(3), empty_date)
            with self.assertRaises(DeviceError) as caught:
                driver.read_plu(4)
            self.assertEqual(caught.exception.code, 140)

    def test_driver_roundtrip_with_manufacture_dates(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as control:
            control.settimeout(1)
            control.connect((self.host, self.port))
            control.send(b"\x02\x06\x8d" + b"0030\x01")
            self.assertEqual(control.recv(16), b"\x02\x02\x8d\x00")
            control.send(b"\x02\x06\x20" + b"0030\x00")
            self.assertEqual(control.recv(16), b"\x02\x02\x20\x00")
        dated = ExtendedPlu(
            number=1,
            item_code=1,
            name="Датированный",
            price_minor=251,
            group_code_or_date=PluDate(day=10, month=4, year=26).packed,
        )
        undated = ExtendedPlu(number=2, item_code=2, name="Без даты", price_minor=123)
        basic_dated = BasicPlu(
            number=3,
            item_code=3,
            name="Обычный ПЛУ",
            price_minor=87,
            group_code_or_date=PluDate(day=6, month=7, year=27).packed,
        )
        basic_undated = BasicPlu(number=4, item_code=4, name="Без даты", price_minor=99)
        with (
            ScaleClient(DriverConfig(host=self.host, port=self.port)) as driver,
            ScaleClient(UdpConfig(host=self.host, port=self.port)) as udp,
        ):
            self.assertEqual(driver.read_status().decimal_places, 0)
            result = driver.upload_catalog([dated, undated, basic_dated, basic_undated])
            self.assertTrue(result.all_verified, result)
            self.assertEqual(udp.read_extended_plu(1), dated)
            self.assertEqual(udp.read_extended_plu(2), undated)
            self.assertEqual(udp.read_plu(3), basic_dated)
            self.assertEqual(udp.read_plu(4), basic_undated)

    def test_driver_lost_reply_is_unknown_and_closes_session(self) -> None:
        with (
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as front,
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as back,
        ):
            front.bind((self.host, 0))
            front.settimeout(5)
            back.connect((self.host, self.port))
            back.settimeout(1)

            def relay_through_write() -> None:
                try:
                    while True:
                        request, sender = front.recvfrom(1024)
                        back.send(request)
                        reply = back.recv(1024)
                        if request[2:3] == b"\x50":
                            return
                        front.sendto(reply, sender)
                except OSError:
                    return

            relay = Thread(target=relay_through_write, daemon=True)
            relay.start()
            with ScaleClient(
                DriverConfig(host=self.host, port=front.getsockname()[1], timeout=0.2)
            ) as driver:
                record = BasicPlu(number=1, item_code=1, name="Test", price_minor=123)
                with self.assertRaises(OutcomeUnknownError):
                    driver.write_plu(record)
                with self.assertRaises(DriverError):
                    driver.identify()
            relay.join(timeout=1)
            self.assertFalse(relay.is_alive())
        with ScaleClient(UdpConfig(host=self.host, port=self.port)) as udp:
            self.assertEqual(udp.read_plu(1), record)


class OperatorCommandsTests(EmulatorTestCase):
    store_database = True

    @unittest.skipUnless(
        sys.platform == "win32" and os.environ.get("SHTRIH_TEST_DRIVER") == "1",
        "requires Windows with AddIn.DrvLP and SHTRIH_TEST_DRIVER=1",
    )
    def test_operator_commands_through_driver(self) -> None:
        display_symbol = bytes(range(128, 135))
        print_symbol = bytes(range(208, 256))
        keys = FunctionKey.RECORD | FunctionKey.SUMMATOR
        with ScaleClient(DriverConfig(host=self.host, port=self.port)) as driver:
            driver.write_label_header("Заголовок")
            self.assertEqual(driver.read_label_header(), "Заголовок")
            driver.write_total_label_header("Итоги")
            self.assertEqual(driver.read_total_label_header(), "Итоги")
            driver.write_advertisement("Реклама")
            self.assertEqual(driver.read_advertisement(), "Реклама")
            driver.show_urgent_message("Срочно")
            driver.emulate_key(0x09)
            driver.set_keyboard_lock(True)
            with self.assertRaises(DeviceError) as locked:
                driver.emulate_key(0x09)
            self.assertEqual(locked.exception.code, 123)
            driver.set_keyboard_lock(False)
            driver.write_hotkey(1, HotkeyFunction.SET_PRICE, 12345)
            self.assertEqual(driver.read_hotkey(1).price_minor, 12345)
            driver.write_hotkey(2, HotkeyFunction.SELECT_PLU, 3)
            self.assertEqual(driver.read_hotkey(2).plu_number, 3)
            driver.write_function_keys(keys)
            self.assertEqual(driver.read_function_keys(), keys)
            driver.upload_display_currency_symbol(1, display_symbol)
            driver.upload_print_currency_symbol(2, print_symbol)
        with ScaleClient(UdpConfig(host=self.host, port=self.port)) as direct:
            self.assertEqual(direct.read_label_header(), "Заголовок")
            self.assertEqual(direct.read_total_label_header(), "Итоги")
            self.assertEqual(direct.read_advertisement(), "Реклама")
            self.assertEqual(direct.read_hotkey(1).price_minor, 12345)
            self.assertEqual(direct.read_hotkey(2).plu_number, 3)
            self.assertEqual(direct.read_function_keys(), keys)
        assert self.database is not None
        database = sqlite3.connect(self.database)
        try:
            self.assertEqual(
                dict(
                    database.execute(
                        "SELECT name, data FROM label_data WHERE name LIKE '%-currency-%'"
                    )
                ),
                {"screen-currency-1": display_symbol, "print-currency-2": print_symbol},
            )
        finally:
            database.close()


class PrintSettingsTests(EmulatorTestCase):
    def test_print_settings_over_udp(self) -> None:
        self._check_print_settings(UdpConfig(host=self.host, port=self.port))

    @unittest.skipUnless(
        sys.platform == "win32" and os.environ.get("SHTRIH_TEST_DRIVER") == "1",
        "requires Windows with AddIn.DrvLP and SHTRIH_TEST_DRIVER=1",
    )
    def test_print_settings_through_driver(self) -> None:
        self._check_print_settings(DriverConfig(host=self.host, port=self.port))

    def _check_print_settings(self, config: UdpConfig | DriverConfig) -> None:
        fields = (
            PrintableField.DATE
            | PrintableField.PRICE_AND_COST
            | PrintableField.CURRENCY_SYMBOLS
        )
        shop_line = "Я" * 28
        with ScaleClient(config) as client:
            client.set_autoprint_threshold(0)
            self.assertEqual(client.read_status().autoprint_threshold_grams, 0)
            client.set_print_mode(2)
            client.set_autoprint_threshold(1251)
            client.set_date_format(2)
            client.set_time_format(0)
            client.set_print_stock(1)
            client.set_label_sensor_mode(2)
            client.set_printable_fields(fields)
            client.write_shop_name_line(1, "Магазин")
            client.write_shop_name_line(2, shop_line)
            with self.assertRaises(ValueError):
                client.write_shop_name_line(2, shop_line + "Я")
            self.assertEqual(client.read_print_stock(), 1)
            self.assertEqual(client.read_label_sensor_mode(), 2)
            self.assertEqual(client.read_printable_fields(), fields)
            self.assertEqual(client.read_shop_name_line(1), "Магазин")
            self.assertEqual(client.read_shop_name_line(2), shop_line)
            status = client.read_status()
            self.assertEqual(
                (status.print_mode, status.autoprint_threshold_grams), (2, 1251)
            )
            self.assertEqual((status.date_format, status.time_format), (2, 0))

        with ScaleClient(UdpConfig(host=self.host, port=self.port)) as direct:
            status = direct.read_status()
            self.assertEqual(
                (status.print_mode, status.autoprint_threshold_grams), (2, 1251)
            )
            self.assertEqual((status.date_format, status.time_format), (2, 0))
            self.assertEqual(direct.read_print_stock(), 1)
            self.assertEqual(direct.read_label_sensor_mode(), 2)
            self.assertEqual(direct.read_printable_fields(), fields)
            self.assertEqual(direct.read_shop_name_line(2), shop_line)

    def test_device_settings_over_udp(self) -> None:
        self._check_device_settings(UdpConfig(host=self.host, port=self.port))

    @unittest.skipUnless(
        sys.platform == "win32" and os.environ.get("SHTRIH_TEST_DRIVER") == "1",
        "requires Windows with AddIn.DrvLP and SHTRIH_TEST_DRIVER=1",
    )
    def test_device_settings_through_driver(self) -> None:
        self._check_device_settings(DriverConfig(host=self.host, port=self.port))

    def _check_device_settings(self, config: UdpConfig | DriverConfig) -> None:
        settings = {
            setting: 1
            for setting in ScaleSetting
            if setting is not ScaleSetting.LEGACY_PRINT_ON_SELECTION
        }
        settings.update(
            {
                ScaleSetting.PRINT_CONTRAST: 11,
                ScaleSetting.PRINT_OFFSET: 5,
                ScaleSetting.RESET_PLU_TIMEOUT: 6,
            }
        )
        with ScaleClient(config) as client:
            for offset in (0, 8, 9):
                with self.subTest(offset=offset):
                    if offset == 9 and isinstance(config, DriverConfig):
                        with self.assertRaises(UnsupportedOperationError):
                            client.write_setting(ScaleSetting.PRINT_OFFSET, offset)
                        continue
                    client.write_setting(ScaleSetting.PRINT_OFFSET, offset)
                    self.assertIn(
                        client.read_setting(ScaleSetting.PRINT_OFFSET),
                        (0, 8) if offset in (0, 8) else (offset,),
                    )
            for setting, value in settings.items():
                with self.subTest(setting=setting):
                    client.write_setting(setting, value)
                    self.assertEqual(client.read_setting(setting), value)
            lengths = client.read_label_field_lengths()
            self.assertEqual((len(lengths), lengths[LabelElement.DATE]), (26, 8))
        with ScaleClient(UdpConfig(host=self.host, port=self.port)) as direct:
            for setting, value in settings.items():
                with self.subTest(setting=setting):
                    self.assertEqual(direct.read_setting(setting), value)


class LegacyPrintSettingsTests(EmulatorTestCase):
    scale_model = "c"

    def test_legacy_print_on_selection_over_udp(self) -> None:
        self._check_legacy_setting(UdpConfig(host=self.host, port=self.port))

    @unittest.skipUnless(
        sys.platform == "win32" and os.environ.get("SHTRIH_TEST_DRIVER") == "1",
        "requires Windows with AddIn.DrvLP and SHTRIH_TEST_DRIVER=1",
    )
    def test_legacy_print_on_selection_through_driver(self) -> None:
        self._check_legacy_setting(DriverConfig(host=self.host, port=self.port))

    def _check_legacy_setting(self, config: UdpConfig | DriverConfig) -> None:
        with ScaleClient(config) as client:
            client.write_setting(ScaleSetting.LEGACY_PRINT_ON_SELECTION, 1)
            self.assertEqual(
                client.read_setting(ScaleSetting.LEGACY_PRINT_ON_SELECTION), 1
            )
        with ScaleClient(UdpConfig(host=self.host, port=self.port)) as direct:
            self.assertEqual(
                direct.read_setting(ScaleSetting.PRINT_ON_PLU_SELECTION), 1
            )


class LabelAssetsTests(EmulatorTestCase):
    store_database = True

    def test_label_assets_over_udp(self) -> None:
        self._check_assets(UdpConfig(host=self.host, port=self.port))

    def test_image_upload_stops_when_a_block_reply_is_lost(self) -> None:
        received_blocks: list[int] = []
        with (
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as front,
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as back,
        ):
            front.bind((self.host, 0))
            front.settimeout(0.6)
            back.connect((self.host, self.port))
            back.settimeout(1)

            def relay() -> None:
                try:
                    while True:
                        request, sender = front.recvfrom(1024)
                        back.send(request)
                        reply = back.recv(1024)
                        if request[2:3] == b"\xc0":
                            received_blocks.append(request[10])
                            if request[10] == 2:
                                continue
                        front.sendto(reply, sender)
                except TimeoutError:
                    return

            worker = Thread(target=relay, daemon=True)
            worker.start()
            with ScaleClient(
                UdpConfig(host=self.host, port=front.getsockname()[1], timeout=0.15)
            ) as client:
                size = LabelImageSize(width_mm=6, height_mm=8)
                with self.assertRaises(OutcomeUnknownError):
                    client.upload_label_image(4, size, bytes(384))
            worker.join(timeout=2)
            self.assertFalse(worker.is_alive())
        self.assertEqual(received_blocks, [1, 2])

    @unittest.skipUnless(
        sys.platform == "win32" and os.environ.get("SHTRIH_TEST_DRIVER") == "1",
        "requires Windows with AddIn.DrvLP and SHTRIH_TEST_DRIVER=1",
    )
    def test_label_assets_through_driver(self) -> None:
        self._check_assets(DriverConfig(host=self.host, port=self.port))

    def _check_assets(self, config: UdpConfig | DriverConfig) -> None:
        size = LabelImageSize(width_mm=6, height_mm=8)
        pixels = bytes(range(256)) + bytes(range(128))
        with ScaleClient(config) as client:
            builtin = client.read_extra_label_layout(0)
            layout = replace(
                builtin,
                format_number=10,
                positions={
                    element: LabelPosition(x_mm=index + 1, y_mm=index + 2)
                    for index, element in enumerate(ExtraLabelElement)
                },
                barcode_test_line=True,
            )
            client.write_extra_label_layout(layout)
            self.assertEqual(client.read_extra_label_layout(10), layout)
            self.assertEqual(client.read_available_label_fonts(), frozenset(range(7)))
            fonts = replace(client.read_label_fonts(0), format_number=10)
            fonts = replace(
                fonts,
                fonts={element: index % 7 for index, element in enumerate(fonts.fonts)},
            )
            client.write_label_fonts(fonts)
            self.assertEqual(client.read_label_fonts(10), fonts)
            for text in ("", "Состав: яблоки", "Я" * 30):
                client.write_label_text(5, text)
                self.assertEqual(client.read_label_text(5), text)
            client.upload_label_image(4, size, pixels)
            self.assertEqual(client.read_label_image_size(4), size)
            for position in (
                LabelPosition(x_mm=4, y_mm=7),
                LabelPosition(x_mm=0, y_mm=0),
            ):
                client.write_label_image_position(4, position)
                self.assertEqual(client.read_label_image_position(4), position)
            with self.assertRaises(ValueError):
                client.upload_label_image(4, size, pixels[:-1])
        assert self.database is not None
        database = sqlite3.connect(self.database)
        try:
            stored = database.execute(
                "SELECT data FROM label_data WHERE name = ?", ("image-4",)
            ).fetchone()
            self.assertEqual(stored, (b"\x06\x08" + pixels,))
        finally:
            database.close()


class PrintingWarningTests(EmulatorTestCase):
    enable_console = True

    def test_partial_print_is_a_result_over_udp(self) -> None:
        self._check_partial_print(UdpConfig(host=self.host, port=self.port))

    @unittest.skipUnless(
        sys.platform == "win32" and os.environ.get("SHTRIH_TEST_DRIVER") == "1",
        "requires Windows with AddIn.DrvLP and SHTRIH_TEST_DRIVER=1",
    )
    def test_partial_print_is_a_result_through_the_driver(self) -> None:
        self._check_partial_print(DriverConfig(host=self.host, port=self.port))

    def _check_partial_print(self, config: UdpConfig | DriverConfig) -> None:
        assert self.console is not None
        with ScaleClient(config) as client:
            for fault, head_open in ((b"head-open", True), (b"incomplete", False)):
                self.console.write(b"printer " + fault + b"\n")
                self.console.flush()
                deadline = time.monotonic() + 2
                while client.read_printer_status().head_open != head_open:
                    if time.monotonic() >= deadline:
                        self.fail(f"emulator did not apply printer fault {fault!r}")
                    time.sleep(0.01)
            client.set_price(800)
            number = client.read_status().label_number
            result = client.print_label()
            self.assertTrue(result.partial)
            self.assertEqual(
                (result.cost_minor, result.amount, result.goods_type), (1000, 1250, 0)
            )
            self.assertTrue(client.print_test_label().partial)
            self.assertEqual(client.read_status().label_number, number + 2)
