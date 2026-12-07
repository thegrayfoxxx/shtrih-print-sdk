import os
import select
import socket
import unittest
from dataclasses import replace
from threading import Event, Thread

from shtrih_print_emulator.scale import Scale
from shtrih_print_emulator.serial_transport import SerialProtocol
from shtrih_print_emulator.udp import UdpProtocol

from shtrih_print_sdk import (
    BarcodePrefixKind,
    BasicPlu,
    ExtendedPlu,
    ExtraLabelElement,
    LabelImageSize,
    LabelPosition,
    MessageLine,
    PrintableField,
    ScaleClient,
    SerialConfig,
    UdpConfig,
)


class TransportIntegrationTests(unittest.TestCase):
    def test_synchronized_udp_recovers_dropped_tare_and_print_replies(self) -> None:
        stopping = Event()
        sent_commands: list[int] = []
        printed_barcodes: list[tuple[str, str]] = []
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.settimeout(0.1)

            def serve() -> None:
                scale = Scale()
                try:
                    scale.set_mass(1250)
                    protocol = UdpProtocol(scale)
                    drop_reply = {0x31, 0x41}
                    while not stopping.is_set():
                        try:
                            request, sender = listener.recvfrom(1024)
                        except TimeoutError:
                            continue
                        reply = protocol.reply(request, sender)
                        if request.startswith(b"\x03"):
                            sent_commands.append(request[2])
                            label = scale.printer.last_label
                            if request[2] == 0x41 and label is not None:
                                printed_barcodes.append((label.ean13, label.ean5))
                            # Drop each selected reply after the device executes the command.
                            if request[2] in drop_reply:
                                drop_reply.remove(request[2])
                                continue
                        if reply is not None:
                            listener.sendto(reply, sender)
                finally:
                    scale.close()

            worker = Thread(target=serve, daemon=True)
            worker.start()
            try:
                with ScaleClient(
                    UdpConfig(
                        host="127.0.0.1",
                        port=listener.getsockname()[1],
                        synchronize=True,
                        timeout=0.25,
                    )
                ) as client:
                    client.tare_current()
                    self.assertEqual(client.read_status().tare_grams, 1250)
                    client.set_tare(200)
                    self.assertEqual(client.read_weight(), 1050)
                    client.set_price(200)
                    client.add_to_summator()
                    self.assertEqual(client.read_summator().total_minor, 210)
                    client.undo_summator()
                    self.assertEqual(client.read_summator().operations, 0)
                    client.set_barcode_format(6)
                    client.set_barcode_prefix_type(2)
                    client.set_barcode_prefix(BarcodePrefixKind.WEIGHT, 23)
                    client.set_ean5_mode(2)
                    self.assertEqual(client.print_label().cost_minor, 210)
                    self.assertEqual(client.read_status().label_number, 1)
                self.assertEqual(sent_commands, [0x31, 0x32, 0xE1, 0xE2, 0x41])
                self.assertEqual(len(printed_barcodes), 1)
                ean13, ean5 = printed_barcodes[0]
                self.assertEqual((len(ean13), ean13[:2], ean5), (13, "23", "01050"))
            finally:
                stopping.set()
                worker.join(timeout=2)
            self.assertFalse(worker.is_alive())

    def test_serial_catalog_and_tare_through_virtual_port(self) -> None:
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
                scale.set_mass(1250)
                scale.catalog.set_layout_if_empty(1)
                protocol = SerialProtocol(scale)
                corrupt_tare_reply = True
                while not stopping.is_set():
                    ready, _, _ = select.select([master], [], [], 0.005)
                    received = os.read(master, 1024) if ready else b""
                    for response in protocol.step(received):
                        if corrupt_tare_reply and response[:3] == b"\x02\x02\x32":
                            corrupt_tare_reply = False
                            response = response[:-1] + bytes((response[-1] ^ 1,))
                        os.write(master, response)
                        if response.startswith(b"\x02"):
                            protocol.response_transmitted()
            finally:
                scale.close()

        with ScaleClient(SerialConfig(port=os.ttyname(slave))) as client:
            worker = Thread(target=serve, daemon=True)
            worker.start()
            try:
                self.assertEqual(client.identify().protocol_minor, 6)
                self.assertEqual(client.read_weight(), 1250)
                client.set_tare(200)
                self.assertEqual(client.read_status().tare_grams, 200)
                self.assertEqual(client.read_weight(), 1050)
                client.set_price(200)
                self.assertEqual(client.read_weighing().cost_minor, 210)
                self.assertTrue(client.read_weighing_state().weight_fixed)
                self.assertEqual(client.read_label_layout(0).length_mm, 30)
                self.assertEqual(client.print_label().cost_minor, 210)
                self.assertTrue(client.read_printer_status().label_present)
                self._check_serial_print_settings(client)
                records = [
                    ExtendedPlu(
                        number=n, item_code=100 + n, name="Яблоки", price_minor=99
                    )
                    for n in range(1, 5)
                ]
                self.assertTrue(client.upload_catalog(records).all_verified)
                basic = BasicPlu(number=5, item_code=105, name="Груши", price_minor=100)
                client.write_plu(basic)
                self.assertEqual(client.read_plu(5), basic)
                client.write_extended_plu(records[0])
                self.assertEqual(client.read_extended_plu(1), records[0])
                line = MessageLine(message_number=1, line_number=2, text="Состав")
                client.write_message_line(line)
                self.assertEqual(client.read_message_line(1, 2), line)
                messages = [
                    MessageLine(
                        message_number=number, line_number=1, text=f"Состав {number}"
                    )
                    for number in range(1, 6)
                ]
                self.assertTrue(client.upload_messages(messages).all_verified)
            finally:
                stopping.set()
                worker.join(timeout=2)
            self.assertFalse(worker.is_alive())

    def _check_serial_print_settings(self, client: ScaleClient) -> None:
        client.set_print_mode(2)
        client.set_autoprint_threshold(1001)
        client.set_date_format(2)
        client.set_time_format(0)
        status = client.read_status()
        self.assertEqual(
            (status.print_mode, status.autoprint_threshold_grams), (2, 1001)
        )
        self.assertEqual((status.date_format, status.time_format), (2, 0))
        client.set_print_stock(1)
        self.assertEqual(client.read_print_stock(), 1)
        client.set_label_sensor_mode(2)
        self.assertEqual(client.read_label_sensor_mode(), 2)
        fields = PrintableField.TIME | PrintableField.CURRENCY_SYMBOLS
        client.set_printable_fields(fields)
        self.assertEqual(client.read_printable_fields(), fields)
        client.write_shop_name_line(2, "Продукты")
        self.assertEqual(client.read_shop_name_line(2), "Продукты")

        position = LabelPosition(x_mm=4, y_mm=7)
        extra = client.read_extra_label_layout(0)
        extra = replace(
            extra,
            format_number=10,
            barcode_test_line=True,
            positions={**extra.positions, ExtraLabelElement.TEXT_5: position},
        )
        client.write_extra_label_layout(extra)
        self.assertEqual(client.read_extra_label_layout(10), extra)
        fonts = client.read_label_fonts(0)
        fonts = replace(
            fonts, format_number=10, fonts={**fonts.fonts, ExtraLabelElement.TEXT_5: 3}
        )
        client.write_label_fonts(fonts)
        self.assertEqual(client.read_label_fonts(10), fonts)
        self.assertIn(3, client.read_available_label_fonts())
        client.write_label_text(5, "Состав")
        self.assertEqual(client.read_label_text(5), "Состав")
        size = LabelImageSize(width_mm=5, height_mm=4)
        client.upload_label_image(4, size, bytes(range(160)))
        self.assertEqual(client.read_label_image_size(4), size)
        client.write_label_image_position(4, position)
        self.assertEqual(client.read_label_image_position(4), position)
