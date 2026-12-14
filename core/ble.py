"""Direct Govee BLE transport and packet encoding.

The packet layout is retained from the former govee-api-ble dependency, but
the transport is now owned by this project and uses Bleak directly.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from bleak import BleakClient
from bleak.exc import BleakError


class GoveeBLEError(RuntimeError):
    """Raised when a Govee BLE operation cannot be completed."""


def _build_packet(payload: bytes) -> bytes:
    """Append the Govee XOR checksum to a 19-byte command payload."""
    if len(payload) != 19:
        raise ValueError(f"Govee command payload must be 19 bytes, got {len(payload)}")

    checksum = 0
    for byte in payload:
        checksum ^= byte

    return payload + bytes((checksum,))


def encode_power(state: bool) -> bytes:
    """Encode the legacy 0x33/0x01 power command."""
    if type(state) is not bool:
        raise TypeError("Power state must be true or false")

    payload = bytes((0x33, 0x01, int(state))) + bytes(16)
    return _build_packet(payload)


def encode_brightness(level: int) -> bytes:
    """Encode the legacy 0x33/0x04 brightness command."""
    if type(level) is not int:
        raise TypeError("Brightness must be an integer")
    if not 0 <= level <= 100:
        raise ValueError("Brightness must be between 0 and 100")
    if level == 0:
        return encode_power(False)

    # Retain the minimum accepted by the original Govee packet implementation.
    level = max(level, 7)
    value = round((level / 100) * 255)
    payload = bytes((0x33, 0x04, value)) + bytes(16)
    return _build_packet(payload)


def encode_color(rgb: Sequence[int], segments: Sequence[int] | None = None) -> bytes:
    """Encode the legacy 0x33/0x05 colour command."""
    if len(rgb) != 3:
        raise ValueError("Colour must contain exactly three RGB values")

    values: list[int] = []
    for value in rgb:
        if type(value) is not int:
            raise TypeError("RGB values must be integers")
        if not 0 <= value <= 255:
            raise ValueError("RGB values must be between 0 and 255")
        values.append(value)

    if segments:
        left_mask = 0
        right_mask = 0
        for segment in segments:
            if type(segment) is not int:
                raise TypeError("Segment indexes must be integers")
            if not 0 <= segment <= 14:
                raise ValueError("Segments must be between 0 and 14")
            if segment < 8:
                left_mask |= 1 << segment
            else:
                right_mask |= 1 << (segment - 8)
        mode = 0x0B
    else:
        mode = 0x02
        left_mask = 0x00
        right_mask = 0xFF

    payload = bytes(
        (
            0x33,
            0x05,
            mode,
            *values,
            left_mask,
            right_mask,
            0xAE,
            0x54,
        )
    ) + bytes(9)
    return _build_packet(payload)


class GoveeBLE:
    """Small async BLE client for the Govee 0x33 command protocol."""

    def __init__(
        self,
        address: str,
        characteristic_handle: int = 0x0014,
        timeout: float = 15.0,
    ) -> None:
        self.address = address.strip()
        self.characteristic_handle = characteristic_handle
        self.timeout = timeout
        self._write_lock = asyncio.Lock()

    async def _write(self, packet: bytes) -> None:
        async with self._write_lock:
            try:
                async with BleakClient(self.address, timeout=self.timeout) as client:
                    characteristic = None
                    writable_handles: list[str] = []

                    for service in client.services:
                        for candidate in service.characteristics:
                            properties = candidate.properties
                            if "write" in properties or "write-without-response" in properties:
                                writable_handles.append(
                                    f"0x{candidate.handle:04X} ({candidate.uuid})"
                                )
                            if candidate.handle == self.characteristic_handle:
                                characteristic = candidate

                    if characteristic is None:
                        available = ", ".join(writable_handles) or "none"
                        raise GoveeBLEError(
                            f"Writable characteristic handle 0x{self.characteristic_handle:04X} "
                            f"was not found on {self.address}. Writable handles: {available}"
                        )

                    properties = characteristic.properties
                    if "write" in properties:
                        response = True
                    elif "write-without-response" in properties:
                        response = False
                    else:
                        raise GoveeBLEError(
                            f"Characteristic 0x{self.characteristic_handle:04X} is not writable"
                        )

                    await client.write_gatt_char(characteristic, packet, response=response)
            except GoveeBLEError:
                raise
            except (BleakError, OSError, asyncio.TimeoutError) as exc:
                raise GoveeBLEError(f"BLE write failed for {self.address}: {exc}") from exc

    async def describe(self) -> dict[str, object]:
        """Connect and report GATT services without sending a command."""
        try:
            async with BleakClient(self.address, timeout=self.timeout) as client:
                services = []
                for service in client.services:
                    characteristics = []
                    for characteristic in service.characteristics:
                        characteristics.append(
                            {
                                "uuid": characteristic.uuid,
                                "handle": characteristic.handle,
                                "properties": list(characteristic.properties),
                            }
                        )
                    services.append(
                        {
                            "uuid": service.uuid,
                            "handle": service.handle,
                            "characteristics": characteristics,
                        }
                    )
                return {
                    "address": self.address,
                    "connected": bool(client.is_connected),
                    "target_handle": self.characteristic_handle,
                    "services": services,
                }
        except (BleakError, OSError, asyncio.TimeoutError) as exc:
            raise GoveeBLEError(f"BLE inspection failed for {self.address}: {exc}") from exc

    async def set_power(self, state: bool) -> None:
        await self._write(encode_power(state))

    async def set_brightness(self, level: int) -> None:
        await self._write(encode_brightness(level))

    async def set_color(
        self,
        rgb: Sequence[int],
        segments: Sequence[int] | None = None,
    ) -> None:
        await self._write(encode_color(rgb, segments))
