"""Supported monitor selection, local preferences and Bluetooth discovery."""

import asyncio
import json
import os
import re
import tempfile
from dataclasses import dataclass


DEFAULT_MODEL = "HEM-7600T"
DEVICE_MODELS = {
    "HEM-6232T": "RS7 Intelli IT",
    "HEM-7143T": "X2 Smart",
    "HEM-7150T": "BP7250",
    "HEM-7155T": "M400 / M4 / X4 Smart",
    "HEM-7156T": "Omron HEM-7156T",
    "HEM-7280T": "MIT5s Connect",
    "HEM-7322T": "M700 Intelli IT",
    "HEM-7342T": "BP7450 / BP7455CAN",
    "HEM-7361T": "M500 / M7 Intelli IT",
    "HEM-7377T": "BP5360",
    "HEM-7380T": "X7 Smart AFib / M7 Intelli IT AFib",
    "HEM-7381T": "BP7465 / US 10 Series (user 1 only)",
    "HEM-7530T": "Omron Complete (no ECG download)",
    "HEM-7600T": "Evolv",
}


@dataclass(frozen=True)
class DeviceSelection:
    model: str
    address: str
    name: str = ""


@dataclass(frozen=True)
class DiscoveredDevice:
    address: str
    name: str


def validate_device_selection(selection):
    if (
        not isinstance(selection, DeviceSelection)
        or not isinstance(selection.model, str)
        or selection.model not in DEVICE_MODELS
    ):
        raise ValueError("Select an Omblepy-supported monitor model.")
    if not isinstance(selection.address, str) or not re.fullmatch(
        r"(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}|"
        r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
        selection.address,
    ):
        raise ValueError("Enter a valid Bluetooth address or UUID.")
    if not isinstance(selection.name, str):
        raise ValueError("The Bluetooth device name is invalid.")
    return selection


def load_device_selection(path):
    try:
        with path.open(encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        return False, None
    if (
        not isinstance(data, dict) or data.keys() != {"version", "device"}
        or type(data["version"]) is not int or data["version"] != 1
    ):
        raise ValueError("The saved device settings are invalid.")
    device = data["device"]
    if device is None:
        return True, None
    if not isinstance(device, dict) or device.keys() != {"model", "address", "name"}:
        raise ValueError("The saved device settings are invalid.")
    selection = DeviceSelection(device["model"], device["address"], device["name"])
    return True, validate_device_selection(selection)


def save_device_selection(path, selection):
    if selection is not None:
        validate_device_selection(selection)
    data = {
        "version": 1,
        "device": (
            {"model": selection.model, "address": selection.address, "name": selection.name}
            if selection is not None else None
        ),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=".device-", suffix=".tmp", delete=False,
        ) as file:
            temporary = file.name
            json.dump(data, file, ensure_ascii=True)
            file.write("\n")
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            os.unlink(temporary)


def scan_bluetooth_devices():
    try:
        from bleak import BleakScanner
        from bleak.exc import BleakError
    except ImportError as exc:
        raise RuntimeError("Bluetooth scanning requires the Omblepy dependencies, including bleak.") from exc

    async def scan():
        return await asyncio.wait_for(BleakScanner.discover(timeout=8.0), timeout=12.0)

    try:
        devices = asyncio.run(scan())
    except TimeoutError as exc:
        raise RuntimeError("Bluetooth search timed out. Check Bluetooth and try again.") from exc
    except BleakError as exc:
        raise RuntimeError(f"Bluetooth scanning failed: {exc}") from exc
    found = {}
    for device in devices:
        if not isinstance(device.address, str) or not device.address:
            raise ValueError("Bluetooth scanning returned a device without an address.")
        name = device.name or ""
        if not isinstance(name, str):
            raise ValueError("Bluetooth scanning returned an invalid device name.")
        found[device.address.casefold()] = DiscoveredDevice(device.address, " ".join(name.split()))
    return tuple(sorted(found.values(), key=lambda item: (item.name.casefold(), item.address.casefold())))
