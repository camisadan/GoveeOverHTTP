"""Offline tests for Govee BLE packet encoding."""

import unittest

from core.ble import encode_brightness, encode_color, encode_power


class PacketEncodingTests(unittest.TestCase):
    def assert_valid_packet(self, packet: bytes) -> None:
        self.assertEqual(len(packet), 20)
        checksum = 0
        for byte in packet[:19]:
            checksum ^= byte
        self.assertEqual(packet[19], checksum)

    def test_power_packets_match_legacy_format(self) -> None:
        on = encode_power(True)
        off = encode_power(False)

        self.assertEqual(on[:3], bytes((0x33, 0x01, 0x01)))
        self.assertEqual(off[:3], bytes((0x33, 0x01, 0x00)))
        self.assertEqual(on[3:19], bytes(16))
        self.assertEqual(off[3:19], bytes(16))
        self.assertEqual(on[19], 0x33)
        self.assertEqual(off[19], 0x32)
        self.assert_valid_packet(on)
        self.assert_valid_packet(off)

    def test_known_legacy_packet_vectors(self) -> None:
        self.assertEqual(
            encode_power(True),
            bytes.fromhex("33 01 01 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 33"),
        )
        self.assertEqual(
            encode_power(False),
            bytes.fromhex("33 01 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 32"),
        )
        self.assertEqual(
            encode_color((255, 0, 0)),
            bytes.fromhex("33 05 02 FF 00 00 00 FF AE 54 00 00 00 00 00 00 00 00 00 CE"),
        )

    def test_brightness_packet(self) -> None:
        packet = encode_brightness(50)
        self.assertEqual(packet[:3], bytes((0x33, 0x04, 128)))
        self.assertEqual(packet[3:19], bytes(16))
        self.assert_valid_packet(packet)

    def test_zero_brightness_turns_power_off(self) -> None:
        self.assertEqual(encode_brightness(0), encode_power(False))

    def test_colour_packet_for_whole_strip(self) -> None:
        packet = encode_color((255, 0, 0))
        self.assertEqual(packet[:10], bytes((0x33, 0x05, 0x02, 255, 0, 0, 0, 255, 0xAE, 0x54)))
        self.assertEqual(packet[10:19], bytes(9))
        self.assert_valid_packet(packet)

    def test_colour_packet_for_segments(self) -> None:
        packet = encode_color((0, 128, 255), (0, 8, 14))
        self.assertEqual(packet[:10], bytes((0x33, 0x05, 0x0B, 0, 128, 255, 0x01, 0x41, 0xAE, 0x54)))
        self.assert_valid_packet(packet)

    def test_rejects_invalid_rgb_or_segments(self) -> None:
        with self.assertRaises(ValueError):
            encode_color((256, 0, 0))
        with self.assertRaises(ValueError):
            encode_color((0, 0, 0), (15,))
        with self.assertRaises(TypeError):
            encode_color((True, 0, 0))

    def test_rejects_invalid_brightness(self) -> None:
        with self.assertRaises(ValueError):
            encode_brightness(101)
        with self.assertRaises(TypeError):
            encode_brightness(True)


class FakeCharacteristic:
    handle = 0x0014
    uuid = "00010203-0405-0607-0809-0a0b0c0d2b11"
    properties = ["write"]


class FakeService:
    uuid = "0000fff0-0000-1000-8000-00805f9b34fb"
    handle = 1
    characteristics = [FakeCharacteristic()]


class FakeBleakClient:
    def __init__(self, address, **kwargs):
        self.address = address
        self.services = [FakeService()]
        self.connect_count = 0
        self.disconnect_count = 0
        self.writes = []
        self.is_connected = False

    async def connect(self):
        self.connect_count += 1
        self.is_connected = True

    async def disconnect(self):
        self.disconnect_count += 1
        self.is_connected = False

    async def write_gatt_char(self, characteristic, data, response=True):
        self.writes.append((characteristic, data, response))


class PersistentConnectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_reuses_connection_for_multiple_commands(self) -> None:
        from unittest.mock import patch

        from core.ble import GoveeBLE

        client = FakeBleakClient("AA:BB:CC:DD:EE:FF")
        with patch("core.ble.BleakClient", return_value=client) as client_factory:
            light = GoveeBLE("AA:BB:CC:DD:EE:FF")
            await light.set_power(True)
            await light.set_brightness(50)
            await light.set_color((255, 0, 0))

            self.assertEqual(client_factory.call_count, 1)
            self.assertEqual(client.connect_count, 1)
            self.assertEqual(len(client.writes), 3)
            self.assertTrue(light.connected)

            await light.close()

        self.assertEqual(client.disconnect_count, 1)
        self.assertFalse(light.connected)

    async def test_switching_address_disconnects_old_device(self) -> None:
        from unittest.mock import patch

        from core.ble import GoveeBLE

        old_client = FakeBleakClient("AA:BB:CC:DD:EE:FF")
        new_client = FakeBleakClient("11:22:33:44:55:66")
        with patch(
            "core.ble.BleakClient",
            side_effect=(old_client, new_client),
        ) as client_factory:
            light = GoveeBLE("AA:BB:CC:DD:EE:FF")
            await light.set_power(True)
            await light.set_address("11:22:33:44:55:66")
            await light.set_power(False)

        self.assertEqual(old_client.disconnect_count, 1)
        self.assertEqual(new_client.connect_count, 1)
        self.assertEqual(client_factory.call_count, 2)
        self.assertEqual(light.address, "11:22:33:44:55:66")


if __name__ == "__main__":
    unittest.main()
