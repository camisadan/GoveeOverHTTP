"""GoveeOverHTTP application."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

from quart import Quart, jsonify, request, send_from_directory
from uvicorn import run

from core.ble import GoveeBLE, GoveeBLEError

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DEFAULT_CONFIG_FILE = BASE_DIR / "config.json"
CONFIG_FILE = Path(os.getenv("GOH_CONFIG", str(DEFAULT_CONFIG_FILE)))
MAC_PATTERN = re.compile(r"^(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("goveeoverhttp")


def save_config(config: dict[str, Any]) -> None:
    """Persist settings to the configured writable data path."""
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary_file = CONFIG_FILE.with_name(CONFIG_FILE.name + ".tmp")
    temporary_file.write_text(
        json.dumps(config, indent=4) + "\n",
        encoding="utf-8",
    )
    temporary_file.replace(CONFIG_FILE)


def load_config() -> dict[str, Any]:
    """Load persistent settings, seeding them from the repository config."""
    source_file = CONFIG_FILE if CONFIG_FILE.exists() else DEFAULT_CONFIG_FILE
    config: dict[str, Any] = {}
    if source_file.exists():
        try:
            loaded = json.loads(source_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Could not read {source_file}: {exc}") from exc
        if not isinstance(loaded, dict):
            raise RuntimeError(f"{source_file} must contain a JSON object")
        config = loaded

    config["govee_mac"] = os.getenv("GOVEE_MAC") or config.get("govee_mac", "")
    config["characteristic_handle"] = os.getenv("GOVEE_CHARACTERISTIC_HANDLE") or str(
        config.get("characteristic_handle", "0x0014")
    )
    config["ble_timeout"] = os.getenv("GOVEE_BLE_TIMEOUT") or str(
        config.get("ble_timeout", "15")
    )

    if not CONFIG_FILE.exists() and CONFIG_FILE != DEFAULT_CONFIG_FILE:
        save_config(config)
    return config


def create_device(address: str) -> GoveeBLE:
    handle = int(str(CONFIG.get("characteristic_handle", "0x0014")), 0)
    timeout = float(CONFIG.get("ble_timeout", "15"))
    if not 1 <= timeout <= 120:
        raise ValueError("GOVEE_BLE_TIMEOUT must be between 1 and 120 seconds")
    return GoveeBLE(address, characteristic_handle=handle, timeout=timeout)


CONFIG = load_config()
app = Quart(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")
device: GoveeBLE | None = None

try:
    mac = str(CONFIG.get("govee_mac", "")).strip()
    if mac:
        device = create_device(mac)
except (TypeError, ValueError) as exc:
    raise RuntimeError(f"Invalid Govee configuration: {exc}") from exc


def get_device() -> GoveeBLE:
    if device is None:
        raise GoveeBLEError(
            "No Govee address configured. Set govee_mac in config.json or the dashboard."
        )
    return device


def parse_rgb(value: str | None) -> list[int]:
    if not value:
        raise ValueError("Please pass ?rgb=R-G-B (each value 0-255)")
    try:
        rgb = [int(part, 10) for part in value.split("-")]
    except ValueError as exc:
        raise ValueError("RGB must contain three integer values separated by dashes") from exc
    if len(rgb) != 3:
        raise ValueError("RGB must contain exactly three values")
    if any(value < 0 or value > 255 for value in rgb):
        raise ValueError("RGB values must be between 0 and 255")
    return rgb


def parse_segments(value: str | None) -> list[int] | None:
    if value is None or value == "":
        return None
    try:
        segments = [int(part, 10) for part in value.split("-")]
    except ValueError as exc:
        raise ValueError("Segments must be integer indexes separated by dashes") from exc
    if not segments:
        raise ValueError("At least one segment is required")
    if any(segment < 0 or segment > 14 for segment in segments):
        raise ValueError("Segments must be between 0 and 14")
    return segments


def parse_bool(value: str | None) -> bool:
    if value is None or value.lower() not in ("true", "false"):
        raise ValueError("Please pass ?state=true or ?state=false")
    return value.lower() == "true"


def parse_brightness(value: str | None) -> int:
    if value is None or value == "":
        raise ValueError("Please pass ?percent=0-100")
    try:
        brightness = int(value, 10)
    except ValueError as exc:
        raise ValueError("Brightness must be an integer between 0 and 100") from exc
    if not 0 <= brightness <= 100:
        raise ValueError("Brightness must be between 0 and 100")
    return brightness


def error_response(message: str, status: int):
    return jsonify({"message": message, "ok": False}), status


@app.get("/")
async def dash():
    return await send_from_directory(STATIC_DIR, "dash.html")


@app.get("/healthz")
async def health():
    return jsonify(
        {
            "ok": True,
            "service": "GoveeOverHTTP",
            "configured": device is not None,
        }
    )


@app.get("/goh/api/device")
async def get_device_config():
    return jsonify(
        {
            "ok": True,
            "address": device.address if device is not None else CONFIG.get("govee_mac", ""),
            "connected": device.connected if device is not None else False,
        }
    )


@app.put("/goh/api/device")
async def update_device_config():
    global device

    payload = await request.get_json(silent=True)
    address = payload.get("address") if isinstance(payload, dict) else None
    if not isinstance(address, str) or not MAC_PATTERN.fullmatch(address.strip()):
        return error_response("Please provide a Bluetooth MAC address (AA:BB:CC:DD:EE:FF).", 400)

    address = address.strip().upper()
    updated_config = dict(CONFIG)
    updated_config["govee_mac"] = address
    try:
        save_config(updated_config)
        if device is None:
            device = create_device(address)
        else:
            await device.set_address(address)
    except (OSError, TypeError, ValueError) as exc:
        logger.exception("Could not update Govee device configuration")
        return error_response(f"Could not save device configuration: {exc}", 500)

    CONFIG.clear()
    CONFIG.update(updated_config)
    logger.info("Govee target changed to %s", address)
    return jsonify(
        {
            "ok": True,
            "address": address,
            "connected": device.connected,
            "message": f"Target device set to {address}.",
        }
    )


@app.get("/goh/api/ble_info")
async def ble_info():
    """Connect without writing and report discovered GATT characteristics."""
    try:
        info = await get_device().describe()
        return jsonify({"ok": True, **info})
    except (GoveeBLEError, OSError) as exc:
        logger.warning("BLE inspection failed: %s", exc)
        return error_response(str(exc), 503)
    except Exception:
        logger.exception("Unexpected BLE inspection failure")
        return error_response("BLE inspection failed. Check service logs.", 500)


@app.get("/goh/api/set_power")
async def set_power():
    try:
        state = parse_bool(request.args.get("state"))
        await get_device().set_power(state)
        return jsonify({"ok": True, "message": f"Set lights to {state} successfully."})
    except ValueError as exc:
        return error_response(str(exc), 400)
    except (GoveeBLEError, OSError) as exc:
        logger.warning("Power command failed: %s", exc)
        return error_response(str(exc), 503)
    except Exception:
        logger.exception("Unexpected power command failure")
        return error_response("Internal server error. Check service logs.", 500)


@app.get("/goh/api/set_brightness")
async def set_brightness():
    try:
        percent = parse_brightness(request.args.get("percent"))
        await get_device().set_brightness(percent)
        return jsonify({"ok": True, "message": f"Set brightness to {percent}% successfully."})
    except ValueError as exc:
        return error_response(str(exc), 400)
    except (GoveeBLEError, OSError) as exc:
        logger.warning("Brightness command failed: %s", exc)
        return error_response(str(exc), 503)
    except Exception:
        logger.exception("Unexpected brightness command failure")
        return error_response("Internal server error. Check service logs.", 500)


@app.get("/goh/api/set_colour")
async def set_colour():
    try:
        rgb = parse_rgb(request.args.get("rgb"))
        segments = parse_segments(request.args.get("segments"))
        await get_device().set_color(rgb, segments)
        return jsonify(
            {
                "ok": True,
                "message": f"Set lights to RGB {rgb} successfully.",
            }
        )
    except ValueError as exc:
        return error_response(str(exc), 400)
    except (GoveeBLEError, OSError) as exc:
        logger.warning("Colour command failed: %s", exc)
        return error_response(str(exc), 503)
    except Exception:
        logger.exception("Unexpected colour command failure")
        return error_response("Internal server error. Check service logs.", 500)


if __name__ == "__main__":
    logger.info("GoveeOverHTTP starting on %s:%s", os.getenv("HOST", "0.0.0.0"), os.getenv("PORT", "8585"))
    run(
        "main:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8585")),
        workers=1,
        reload=False,
    )
