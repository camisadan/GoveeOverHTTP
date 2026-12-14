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
    """Persistent async BLE client for the Govee 0x33 command protocol."""

    def __init__(
        self,
        address: str,
        characteristic_handle: int = 0x0014,
        timeout: float = 15.0,
    ) -> None:
        self.address = address.strip().upper()
        self.characteristic_handle = characteristic_handle
        self.timeout = timeout
        self._lock = asyncio.Lock()
        self._client: BleakClient | None = None
        self._characteristic = None
        self._write_response = True

    @property
    def connected(self) -> bool:
        return bool(self._client and self._client.is_connected)

    def _on_disconnect(self, client: BleakClient) -> None:
        if self._client is client:
            self._client = None
            self._characteristic = None

    async def _disconnect_locked(self) -> None:
        client = self._client
        self._client = None
        self._characteristic = None
        if client is not None and client.is_connected:
            try:
                await client.disconnect()
            except (BleakError, OSError):
                pass

    async def _ensure_connected_locked(self) -> BleakClient:
        if self._client is not None and self._client.is_connected:
            return self._client

        await self._disconnect_locked()
        client: BleakClient | None = None
        try:
            client = BleakClient(
                self.address,
                timeout=self.timeout,
                disconnected_callback=self._on_disconnect,
            )
            await client.connect()
            if not client.is_connected:
                raise GoveeBLEError(f"BLE connection to {self.address} did not stay connected")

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
                self._write_response = True
            elif "write-without-response" in properties:
                self._write_response = False
            else:
                raise GoveeBLEError(
                    f"Characteristic 0x{self.characteristic_handle:04X} is not writable"
                )

            self._client = client
            self._characteristic = characteristic
            return client
        except GoveeBLEError:
            if client is not None and client.is_connected:
                await client.disconnect()
            raise
        except (BleakError, OSError, asyncio.TimeoutError) as exc:
            if client is not None and client.is_connected:
                try:
                    await client.disconnect()
                except (BleakError, OSError):
                    pass
            raise GoveeBLEError(f"BLE connection failed for {self.address}: {exc}") from exc

    async def _write(self, packet: bytes) -> None:
        async with self._lock:
            try:
                client = await self._ensure_connected_locked()
                await client.write_gatt_char(
                    self._characteristic,
                    packet,
                    response=self._write_response,
                )
            except GoveeBLEError:
                raise
            except (BleakError, OSError, asyncio.TimeoutError) as exc:
                await self._disconnect_locked()
                raise GoveeBLEError(f"BLE write failed for {self.address}: {exc}") from exc

    async def describe(self) -> dict[str, object]:
        """Connect once and report GATT services without sending a command."""
        async with self._lock:
            try:
                client = await self._ensure_connected_locked()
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
            except GoveeBLEError:
                raise
            except (BleakError, OSError, asyncio.TimeoutError) as exc:
                await self._disconnect_locked()
                raise GoveeBLEError(f"BLE inspection failed for {self.address}: {exc}") from exc

    async def set_address(self, address: str) -> None:
        """Switch target device, closing the previous connection first."""
        normalized = address.strip().upper()
        if normalized == self.address:
            return
        async with self._lock:
            await self._disconnect_locked()
            self.address = normalized

    async def close(self) -> None:
        """Explicitly close the persistent connection."""
        async with self._lock:
            await self._disconnect_locked()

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
