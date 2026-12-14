// GoveeOverHTTP dashboard.

const hostnameElement = document.getElementById("hostname");
const title = document.getElementById("title");
const cout = document.getElementById("commandoutput");
const hueWheel = document.getElementById("hueWheel");
const hueKnob = document.getElementById("hueKnob");
const svPlane = document.getElementById("svPlane");
const svKnob = document.getElementById("svKnob");
const colourHex = document.getElementById("colourHex");
const colourSwatch = document.getElementById("colourSwatch");
const rgbValue = document.getElementById("rgbValue");
const powerState = document.getElementById("powerState");
const brightnessSlider = document.getElementById("brightnessSlider");
const deviceMac = document.getElementById("deviceMac");
const saveDevice = document.getElementById("saveDevice");
const deviceStatus = document.getElementById("deviceStatus");

title.innerText = `G.O.H. @ ${window.location.host}`;
hostnameElement.innerText = window.location.host;
cout.innerText = "[Info] Command output will appear here.";

function printcout(message) {
    cout.innerText = `[RESPONSE] ${message}\n` + cout.innerText;
}

async function requestJson(url, options = {}) {
    const response = await fetch(url, options);
    let data;

    try {
        data = await response.json();
    } catch {
        throw new Error(`HTTP ${response.status}: invalid server response`);
    }

    if (!response.ok || data.ok === false) {
        throw new Error(data.message || `HTTP ${response.status}`);
    }

    return data;
}

let commandQueue = Promise.resolve();

function sendCommand(url) {
    commandQueue = commandQueue.then(async () => {
        try {
            const data = await requestJson(url);
            printcout(data.message || "Command completed.");
        } catch (error) {
            printcout(`ERROR: ${error.message}`);
        }
    });
    return commandQueue;
}

async function loadDevice() {
    try {
        const data = await requestJson("/goh/api/device");
        deviceMac.value = data.address || "A4:C1:38:F9:07:B2";
        deviceStatus.textContent = data.connected
            ? `Connected to ${data.address}`
            : `Selected device: ${data.address || "not configured"}`;
    } catch (error) {
        deviceStatus.textContent = `Could not load device: ${error.message}`;
    }
}

saveDevice.addEventListener("click", async () => {
    const address = deviceMac.value.trim();
    saveDevice.disabled = true;
    deviceStatus.textContent = "Saving device…";

    try {
        const data = await requestJson("/goh/api/device", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ address })
        });
        deviceMac.value = data.address;
        deviceStatus.textContent = data.message;
        printcout(data.message);
    } catch (error) {
        deviceStatus.textContent = error.message;
        printcout(`ERROR: ${error.message}`);
    } finally {
        saveDevice.disabled = false;
    }
});

function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
}

function hsvToRgb(hue, saturation, value) {
    const chroma = value * saturation;
    const section = ((hue % 360) + 360) % 360 / 60;
    const secondary = chroma * (1 - Math.abs((section % 2) - 1));
    const match = value - chroma;
    let red = 0;
    let green = 0;
    let blue = 0;

    if (section < 1) {
        [red, green, blue] = [chroma, secondary, 0];
    } else if (section < 2) {
        [red, green, blue] = [secondary, chroma, 0];
    } else if (section < 3) {
        [red, green, blue] = [0, chroma, secondary];
    } else if (section < 4) {
        [red, green, blue] = [0, secondary, chroma];
    } else if (section < 5) {
        [red, green, blue] = [secondary, 0, chroma];
    } else {
        [red, green, blue] = [chroma, 0, secondary];
    }

    return [
        Math.round((red + match) * 255),
        Math.round((green + match) * 255),
        Math.round((blue + match) * 255)
    ];
}

function rgbToHsv(red, green, blue) {
    const r = red / 255;
    const g = green / 255;
    const b = blue / 255;
    const maximum = Math.max(r, g, b);
    const minimum = Math.min(r, g, b);
    const delta = maximum - minimum;
    let hue = 0;

    if (delta !== 0) {
        if (maximum === r) {
            hue = 60 * (((g - b) / delta) % 6);
        } else if (maximum === g) {
            hue = 60 * ((b - r) / delta + 2);
        } else {
            hue = 60 * ((r - g) / delta + 4);
        }
    }

    if (hue < 0) hue += 360;
    return {
        h: hue,
        s: maximum === 0 ? 0 : delta / maximum,
        v: maximum
    };
}

function rgbToHex(rgb) {
    return `#${rgb.map(value => value.toString(16).padStart(2, "0")).join("")}`.toUpperCase();
}

function hexToRgb(hex) {
    const value = Number.parseInt(hex.replace(/^#/, ""), 16);
    return [
        (value >> 16) & 255,
        (value >> 8) & 255,
        value & 255
    ];
}

let selectedColour = rgbToHsv(11, 11, 11);
let colourTimeout;

function updateColourPicker(send = false) {
    const hue = ((selectedColour.h % 360) + 360) % 360;
    const saturation = clamp(selectedColour.s, 0, 1);
    const value = clamp(selectedColour.v, 0, 1);
    const rgb = hsvToRgb(hue, saturation, value);
    const hex = rgbToHex(rgb);
    const angle = (hue - 90) * Math.PI / 180;
    const knobRadius = 46;

    selectedColour = { h: hue, s: saturation, v: value };

    hueKnob.style.left = `${50 + Math.cos(angle) * knobRadius}%`;
    hueKnob.style.top = `${50 + Math.sin(angle) * knobRadius}%`;
    hueWheel.setAttribute("aria-valuenow", String(Math.round(hue)));
    hueWheel.setAttribute("aria-valuetext", `Hue ${Math.round(hue)} degrees`);

    svPlane.style.setProperty("--picker-hue", String(hue));
    svKnob.style.left = `${saturation * 100}%`;
    svKnob.style.top = `${(1 - value) * 100}%`;
    svPlane.setAttribute(
        "aria-valuetext",
        `Saturation ${Math.round(saturation * 100)} percent, brightness ${Math.round(value * 100)} percent`
    );

    colourHex.value = hex;
    colourSwatch.style.backgroundColor = hex;
    rgbValue.textContent = `RGB ${rgb.join(", ")}`;

    if (send) {
        clearTimeout(colourTimeout);
        colourTimeout = setTimeout(() => {
            sendCommand(`/goh/api/set_colour?rgb=${rgb.join("-")}`);
        }, 250);
    }
}

function setHueFromPointer(event) {
    const rect = hueWheel.getBoundingClientRect();
    const centerX = rect.left + rect.width / 2;
    const centerY = rect.top + rect.height / 2;
    const dx = event.clientX - centerX;
    const dy = event.clientY - centerY;
    const distance = Math.hypot(dx, dy);
    const outerRadius = Math.min(rect.width, rect.height) / 2;
    const innerRadius = outerRadius * 0.89;

    if (distance < innerRadius || distance > outerRadius) return;

    selectedColour.h = (Math.atan2(dy, dx) * 180 / Math.PI + 90 + 360) % 360;
    updateColourPicker(true);
}

function setSaturationValueFromPointer(event) {
    const rect = svPlane.getBoundingClientRect();
    selectedColour.s = clamp((event.clientX - rect.left) / rect.width, 0, 1);
    selectedColour.v = 1 - clamp((event.clientY - rect.top) / rect.height, 0, 1);
    updateColourPicker(true);
}

let activeHuePointer = null;
hueWheel.addEventListener("pointerdown", event => {
    event.preventDefault();
    activeHuePointer = event.pointerId;
    hueWheel.setPointerCapture(event.pointerId);
    setHueFromPointer(event);
});
hueWheel.addEventListener("pointermove", event => {
    if (event.pointerId === activeHuePointer) setHueFromPointer(event);
});
hueWheel.addEventListener("pointerup", event => {
    if (event.pointerId === activeHuePointer) activeHuePointer = null;
});
hueWheel.addEventListener("pointercancel", () => {
    activeHuePointer = null;
});
hueWheel.addEventListener("keydown", event => {
    const steps = event.shiftKey ? 10 : 1;
    if (event.key === "ArrowRight" || event.key === "ArrowUp") {
        selectedColour.h += steps;
    } else if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
        selectedColour.h -= steps;
    } else {
        return;
    }
    event.preventDefault();
    updateColourPicker(true);
});

let activeSVPointer = null;
svPlane.addEventListener("pointerdown", event => {
    event.preventDefault();
    activeSVPointer = event.pointerId;
    svPlane.setPointerCapture(event.pointerId);
    setSaturationValueFromPointer(event);
});
svPlane.addEventListener("pointermove", event => {
    if (event.pointerId === activeSVPointer) setSaturationValueFromPointer(event);
});
svPlane.addEventListener("pointerup", event => {
    if (event.pointerId === activeSVPointer) activeSVPointer = null;
});
svPlane.addEventListener("pointercancel", () => {
    activeSVPointer = null;
});
svPlane.addEventListener("keydown", event => {
    const steps = event.shiftKey ? 0.1 : 0.01;
    if (event.key === "ArrowRight") {
        selectedColour.s += steps;
    } else if (event.key === "ArrowLeft") {
        selectedColour.s -= steps;
    } else if (event.key === "ArrowUp") {
        selectedColour.v += steps;
    } else if (event.key === "ArrowDown") {
        selectedColour.v -= steps;
    } else {
        return;
    }
    event.preventDefault();
    updateColourPicker(true);
});

colourHex.addEventListener("change", () => {
    const value = colourHex.value.trim();
    if (!/^#?[0-9a-fA-F]{6}$/.test(value)) {
        updateColourPicker(false);
        printcout("Invalid hex colour. Use #RRGGBB.");
        return;
    }

    const rgb = hexToRgb(value);
    selectedColour = rgbToHsv(...rgb);
    updateColourPicker(true);
});

powerState.addEventListener("change", () => {
    sendCommand(`/goh/api/set_power?state=${String(powerState.checked)}`);
});

let brightnessTimeout;
brightnessSlider.addEventListener("input", () => {
    clearTimeout(brightnessTimeout);
    brightnessTimeout = setTimeout(() => {
        sendCommand(`/goh/api/set_brightness?percent=${brightnessSlider.value}`);
    }, 250);
});

updateColourPicker(false);
loadDevice();
