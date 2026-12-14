# GoveeOverHTTP

A small HTTP API and dashboard for controlling Govee BLE lights. The service uses
[Bleak](https://github.com/hbldh/bleak) directly and connects to Linux BlueZ over
D-Bus. The former `govee_api_ble` package and its blocking event-loop wrappers
are no longer used.

## Docker (recommended)

The Docker host must be Linux, with a working Bluetooth adapter, BlueZ and the
system D-Bus running. Docker Desktop on macOS/Windows does not expose a host
Linux Bluetooth adapter to this container.

1. Clone the repository and enter it.
2. Copy `.env.example` to `.env` only if you need environment overrides.
   The first start seeds the persistent data volume from the bundled
   `config.json` (default MAC: `A4:C1:38:F9:07:B2`).
3. Build and start:

```sh
docker compose up -d --build
docker compose logs -f
```

The Compose service mounts the host's `/run/dbus` socket read-only, stores its
editable configuration in the named `goh-data` volume, and adds `NET_ADMIN`
and `NET_RAW` for Bluetooth adapter access. It does not use
`privileged: true`, host networking, `gatttool`, or a container-side Bluetooth
daemon. The adapter and BlueZ remain on the host.

Change the selected device MAC in the dashboard; it is saved into the persistent
volume and applies immediately without restarting the container. The UI starts
with the MAC from the bundled `config.json`. An explicit `GOVEE_MAC`
environment variable overrides the saved MAC on startup.

The container runs as root because host D-Bus/BlueZ permissions are host-side
and user-namespace remapping can cause D-Bus authentication failures. With
Docker user-namespace remapping enabled, consult Bleak's Linux backend
documentation for `BLEAK_DBUS_AUTH_UID` and set it to the UID that the host
D-Bus should see. On AppArmor hosts, only add
`security_opt: [apparmor=unconfined]` if logs explicitly show an AppArmor
denial against D-Bus; it relaxes container confinement.

Override the configured light or port in `.env`:

```dotenv
GOVEE_MAC=A4:C1:38:F9:07:B2
GOVEE_CHARACTERISTIC_HANDLE=0x0014
GOVEE_BLE_TIMEOUT=15
GOH_PORT=8585
```

`GOVEE_MAC` is optional when `config.json` already contains `govee_mac`.
Do not publish this unauthenticated API directly to the Internet.

## Published image

Every push to `main` runs the tests and publishes
`ghcr.io/camisadan/goveeoverhttp:latest`. Version tags (`v*`) and commit-SHA
tags are published too. Pull it with:

```sh
docker pull ghcr.io/camisadan/goveeoverhttp:latest
```

The GitHub Actions workflow builds `linux/amd64` and `linux/arm64` images.
The first publication may create the GHCR package as private; make the package
public in GitHub Packages settings to allow unauthenticated pulls.

## Local Python

On a Linux host with BlueZ and D-Bus:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

The service listens on `0.0.0.0:8585` by default. Set `HOST` and `PORT` to
override the bind address and port.

## Testing

Offline protocol tests do not connect to a light:

```sh
python -m unittest discover -s tests -v
```

Inspect the device connection and GATT table without sending a command:

```sh
curl -fsS http://127.0.0.1:8585/goh/api/ble_info
```

For Docker, replace the curl URL with the Docker host address and published
port. Check logs with `docker compose logs -f goveeoverhttp`.

## HTTP API

The dashboard includes an interactive HSV colour picker with a hue wheel,
saturation/brightness square, hex entry and RGB readout. Colour changes are
debounced before being sent to the light. The dashboard also includes a
Bluetooth MAC selector. `GET /goh/api/device`
returns the current target and `PUT /goh/api/device` with JSON
`{"address":"AA:BB:CC:DD:EE:FF"}` changes and persists it without restarting.
The BLE connection is held open between commands, with reconnect on link loss.

All original endpoints remain available:

| Endpoint | Parameters | Purpose |
| --- | --- | --- |
| `GET /healthz` | None | HTTP health check; does not touch Bluetooth |
| `GET /goh/api/ble_info` | None | Connect and list discovered GATT services/characteristics | 
| `GET /goh/api/device` | None | Current MAC and connection state |
| `PUT /goh/api/device` | JSON `{"address":"AA:BB:CC:DD:EE:FF"}` | Change and persist the MAC |
| `GET /goh/api/set_power` | `state=true` or `state=false` | Set power |
| `GET /goh/api/set_brightness` | `percent=0..100` | Set brightness |
| `GET /goh/api/set_colour` | `rgb=R-G-B`, optional `segments=0-1` | Set colour |

Commands return JSON with `ok` and `message`. Invalid input returns HTTP
400. BLE connection/write errors return HTTP 503.

Examples:

```sh
curl -fsS 'http://127.0.0.1:8585/goh/api/set_power?state=true'
curl -fsS 'http://127.0.0.1:8585/goh/api/set_brightness?percent=50'
curl -fsS 'http://127.0.0.1:8585/goh/api/set_colour?rgb=255-0-0'
curl -fsS 'http://127.0.0.1:8585/goh/api/set_power?state=false'
```

The dashboard remains at `/`; the API is also available at
`/goh/api/*`.

## BLE protocol

The custom adapter retains the legacy 20-byte Govee command packet:

- `0x33 0x01`: power
- `0x33 0x04`: brightness
- `0x33 0x05`: colour
- Byte 19: XOR of bytes 0-18
- Default writable characteristic handle: `0x0014`

The adapter discovers the writable GATT characteristic by handle on each
connection and selects write-with-response when supported, falling back to
write-without-response. It does not assume the old `gatttool` utility exists.

**Model compatibility is not guaranteed.** The original GoveeOverHTTP notes
identify H613E lights, while the old dependency only documented H6127, H6139
and H6159. The packet format is retained for continuity, but H613E firmware
compatibility still needs a real-device test. `ble_info` is read-only and
should be run before sending commands. Use the light's actual advertising
address, not a guessed/static MAC.

The dependency source was inspected before removal: its runtime used Bleak
already, while its setup notes referred to legacy `hcitool scan`. This project
now owns the Bleak transport and packet encoding directly; it does not shell
out to `gatttool` or `hcitool`.

## Configuration

`config.json`:

```json
{
  "govee_mac": "A4:C1:38:F9:07:B2",
  "characteristic_handle": "0x0014",
  "ble_timeout": 15
}
```

Environment variables override the JSON values:

- `GOVEE_MAC`
- `GOVEE_CHARACTERISTIC_HANDLE`
- `GOVEE_BLE_TIMEOUT` (1-120 seconds)
- `GOH_CONFIG` (alternate config path)
- `HOST`, `PORT`, `LOG_LEVEL`
- `BLEAK_DBUS_AUTH_UID` (only when Docker user-namespace remapping requires a host-visible D-Bus UID)
