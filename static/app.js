// GoveeOverHTTP dashboard.

const hostnameElement = document.getElementById("hostname");
const title = document.getElementById("title");
const cout = document.getElementById("commandoutput");
const colourPicker = document.getElementById("colourPicker");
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

function hexToRgb(hex) {
    const value = Number.parseInt(hex.replace(/^#/, ""), 16);
    return {
        r: (value >> 16) & 255,
        g: (value >> 8) & 255,
        b: value & 255
    };
}

let colourTimeout;
colourPicker.addEventListener("input", () => {
    clearTimeout(colourTimeout);
    colourTimeout = setTimeout(() => {
        const rgb = hexToRgb(colourPicker.value);
        sendCommand(`/goh/api/set_colour?rgb=${rgb.r}-${rgb.g}-${rgb.b}`);
    }, 250);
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

loadDevice();
