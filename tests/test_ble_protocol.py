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


if __name__ == "__main__":
    unittest.main()
