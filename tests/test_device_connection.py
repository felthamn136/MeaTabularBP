import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bp_app.device_connection import (
    DEVICE_MODELS, DeviceSelection, load_device_selection, save_device_selection, scan_bluetooth_devices,
    validate_device_selection,
)


class DeviceConnectionTests(unittest.TestCase):
    def test_device_settings_round_trip_and_forget(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "device.json"
            self.assertEqual(load_device_selection(path), (False, None))
            selection = DeviceSelection("HEM-7155T", "11:22:33:44:55:66", "My monitor")
            save_device_selection(path, selection)
            self.assertEqual(load_device_selection(path), (True, selection))
            save_device_selection(path, None)
            self.assertEqual(load_device_selection(path), (True, None))
            self.assertNotIn(selection.address, path.read_text(encoding="utf-8"))

    def test_invalid_settings_and_unsupported_models_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "device.json"
            for value in (
                {"version": 1, "device": {"model": "HEM-7188T", "address": "11:22:33:44:55:66", "name": ""}},
                {"version": 1, "device": {"model": [], "address": "11:22:33:44:55:66", "name": ""}},
                {"version": True, "device": None},
                {"version": 1, "device": {"model": "HEM-7600T", "address": "invalid", "name": ""}},
            ):
                with self.subTest(value=value):
                    path.write_text(json.dumps(value), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load_device_selection(path)
            with self.assertRaises(ValueError):
                validate_device_selection(DeviceSelection("HEM-7600T", "bad"))

    def test_failed_settings_write_preserves_previous_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "device.json"
            previous = DeviceSelection("HEM-7600T", "11:22:33:44:55:66")
            save_device_selection(path, previous)
            new = DeviceSelection("HEM-7155T", "22:33:44:55:66:77")
            with patch("bp_app.device_connection.os.replace", side_effect=OSError("write failed")):
                with self.assertRaises(OSError):
                    save_device_selection(path, new)
            self.assertEqual(load_device_selection(path), (True, previous))
            self.assertEqual([item.name for item in Path(folder).iterdir()], ["device.json"])

    def test_supported_models_have_included_drivers(self):
        drivers = Path(__file__).resolve().parent.parent / "omblepy" / "deviceSpecific"
        for model in DEVICE_MODELS:
            with self.subTest(model=model):
                self.assertTrue((drivers / f"{model.lower()}.py").is_file())

    def test_scan_lists_names_and_addresses_without_assuming_model(self):
        devices = [
            SimpleNamespace(address="11:22:33:44:55:66", name=" Monitor \n One "),
            SimpleNamespace(address="AA:BB:CC:DD:EE:FF", name=None),
        ]
        with patch("bleak.BleakScanner.discover", new_callable=AsyncMock, return_value=devices) as discover:
            found = scan_bluetooth_devices()
        discover.assert_awaited_once_with(timeout=8.0)
        self.assertEqual([(item.address, item.name) for item in found], [
            ("AA:BB:CC:DD:EE:FF", ""), ("11:22:33:44:55:66", "Monitor One"),
        ])

    def test_scan_reports_bluetooth_errors(self):
        from bleak.exc import BleakError

        with patch("bleak.BleakScanner.discover", new_callable=AsyncMock, side_effect=BleakError("unavailable")):
            with self.assertRaisesRegex(RuntimeError, "Bluetooth scanning failed"):
                scan_bluetooth_devices()
        with patch("bleak.BleakScanner.discover", new_callable=AsyncMock, side_effect=TimeoutError):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                scan_bluetooth_devices()


if __name__ == "__main__":
    unittest.main()
