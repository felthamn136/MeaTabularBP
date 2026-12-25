import time
import tempfile
import tkinter as tk
import unittest
import winsound
from pathlib import Path
from unittest.mock import call, patch

from bp_app.display import ReadingDisplay
from bp_app.monitoring_protocol_view import MonitoringProtocolDialog


class MonitoringProtocolTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.dialog = MonitoringProtocolDialog(self.root, lambda _window, _parent: None)
        self.addCleanup(self.close_dialog)

    def close_dialog(self):
        if self.dialog.winfo_exists():
            self.dialog.close()

    def test_timer_boundaries_prompts_pause_and_reset(self):
        dialog = self.dialog
        with (
            patch("bp_app.monitoring_protocol_view.time.monotonic") as clock,
            patch.object(dialog, "after", return_value="scheduled"),
            patch.object(dialog, "after_cancel") as cancel,
            patch.object(dialog, "bell") as bell,
        ):
            clock.return_value = 1000
            dialog.start_button.invoke()
            self.assertEqual(dialog.clock_text.get(), "00:00")
            self.assertTrue(dialog.start_button.instate(["disabled"]))

            clock.return_value = 1299.9
            dialog.tick()
            self.assertEqual(dialog.clock_text.get(), "04:59")
            self.assertEqual(dialog.phase, "rest")
            clock.return_value = 1300
            dialog.tick()
            self.assertEqual(dialog.clock_text.get(), "05:00")
            self.assertEqual(dialog.prompt_text.get(), "Take first blood pressure reading")
            self.assertEqual(dialog.phase, "pause")

            clock.return_value = 1359
            dialog.tick()
            self.assertEqual(dialog.clock_text.get(), "05:00")
            self.assertEqual(dialog.phase, "pause")
            self.assertEqual(dialog.prompt_text.get(), "Take first blood pressure reading")
            clock.return_value = 1360
            dialog.tick()
            self.assertEqual(dialog.phase, "interval")
            self.assertEqual(dialog.prompt_text.get(), "Remain still and relaxed")
            clock.return_value = 1539
            dialog.tick()
            self.assertEqual(dialog.clock_text.get(), "07:59")
            clock.return_value = 1540
            dialog.tick()
            self.assertEqual(dialog.clock_text.get(), "08:00")
            self.assertEqual(dialog.prompt_text.get(), "Take second blood pressure reading")
            self.assertEqual(dialog.phase, "complete")
            self.assertIsNone(dialog.timer_id)
            self.assertEqual(bell.call_count, 2)

            dialog.reset()
            self.assertEqual(dialog.clock_text.get(), "00:00")
            self.assertTrue(dialog.start_button.instate(["!disabled"]))
            clock.return_value = 2000
            dialog.start_button.invoke()
            dialog.reset()
            cancel.assert_called_once_with("scheduled")
            self.assertEqual(dialog.phase, "ready")

    def test_delayed_callback_does_not_skip_first_prompt_or_pause(self):
        dialog = self.dialog
        with (
            patch("bp_app.monitoring_protocol_view.time.monotonic") as clock,
            patch.object(dialog, "after", return_value="scheduled"),
            patch.object(dialog, "after_cancel"),
        ):
            clock.return_value = 0
            dialog.start()
            clock.return_value = 1000
            dialog.tick()
            self.assertEqual(dialog.phase, "pause")
            self.assertEqual(dialog.prompt_text.get(), "Take first blood pressure reading")
            clock.return_value = 1059
            dialog.tick()
            self.assertEqual(dialog.phase, "pause")
            clock.return_value = 1060
            dialog.tick()
            self.assertEqual(dialog.phase, "interval")

    def test_real_scheduled_callback_and_close(self):
        dialog = self.dialog
        with patch("bp_app.monitoring_protocol_view.time.monotonic") as clock:
            clock.return_value = 0
            dialog.start()
            clock.return_value = 300
            time.sleep(0.15)
            self.root.update()
            self.assertEqual(dialog.prompt_text.get(), "Take first blood pressure reading")
            self.assertIsNotNone(dialog.timer_id)
            dialog.close()
            self.root.update()
            self.assertFalse(dialog.winfo_exists())

    def test_pink_noise_follows_timer_phases_and_toggle(self):
        dialog = self.dialog
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("bp_app.monitoring_protocol_view.time.monotonic") as clock,
            patch("bp_app.monitoring_protocol_view.winsound.PlaySound") as play,
            patch.object(dialog, "after", return_value="scheduled"),
            patch.object(dialog, "after_cancel"),
        ):
            dialog.noise_file = Path(folder) / "noise.wav"
            dialog.noise_file.write_bytes(b"synthetic")
            flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP | winsound.SND_NODEFAULT
            dialog.noise_button.invoke()
            play.assert_not_called()
            clock.return_value = 0
            dialog.start()
            play.assert_called_once_with(str(dialog.noise_file), flags)
            clock.return_value = 300
            dialog.tick()
            self.assertEqual(play.call_args_list[-1], call(None, 0))
            clock.return_value = 359
            dialog.tick()
            self.assertEqual(play.call_count, 2)
            clock.return_value = 360
            dialog.tick()
            self.assertEqual(play.call_args_list[-1], call(str(dialog.noise_file), flags))
            dialog.noise_button.invoke()
            self.assertEqual(play.call_args_list[-1], call(None, 0))
            dialog.noise_button.invoke()
            self.assertEqual(play.call_args_list[-1], call(str(dialog.noise_file), flags))
            clock.return_value = 540
            dialog.tick()
            self.assertEqual(play.call_args_list[-1], call(None, 0))
            self.assertFalse(dialog.noise_playing)
            self.assertEqual(play.call_count, 6)

    def test_default_recording_is_available_without_file_picker(self):
        dialog = self.dialog
        with (
            patch("bp_app.monitoring_protocol_view.filedialog.askopenfilename") as choose,
            patch("bp_app.monitoring_protocol_view.winsound.PlaySound") as play,
        ):
            dialog.noise_button.invoke()
            dialog.start()
            choose.assert_not_called()
            self.assertTrue(dialog.noise_file.is_file())
            self.assertEqual(play.call_args.args[0], str(dialog.noise_file))
            dialog.reset()

    def test_missing_file_selection_and_playback_failure_are_visible(self):
        dialog = self.dialog
        with tempfile.TemporaryDirectory() as folder:
            dialog.noise_file = Path(folder) / "missing.wav"
            with patch("bp_app.monitoring_protocol_view.filedialog.askopenfilename", return_value=""):
                dialog.noise_button.invoke()
            self.assertFalse(dialog.noise_enabled.get())
            chosen = Path(folder) / "chosen.wav"
            chosen.write_bytes(b"synthetic")
            with patch("bp_app.monitoring_protocol_view.filedialog.askopenfilename", return_value=str(chosen)):
                dialog.noise_button.invoke()
            self.assertEqual(dialog.noise_file, chosen)
            with (
                patch("bp_app.monitoring_protocol_view.winsound.PlaySound", side_effect=RuntimeError("audio error")),
                patch("bp_app.monitoring_protocol_view.messagebox.showerror") as error,
                patch.object(dialog, "after", return_value="scheduled"),
                patch.object(dialog, "after_cancel"),
            ):
                dialog.start()
                error.assert_called_once()
                self.assertFalse(dialog.noise_enabled.get())
                self.assertEqual(dialog.phase, "rest")
                dialog.reset()

    def test_removed_file_reports_error_without_stopping_timer(self):
        dialog = self.dialog
        with tempfile.TemporaryDirectory() as folder:
            dialog.noise_file = Path(folder) / "noise.wav"
            dialog.noise_file.write_bytes(b"synthetic")
            dialog.noise_button.invoke()
            dialog.noise_file.unlink()
            with (
                patch("bp_app.monitoring_protocol_view.messagebox.showerror") as error,
                patch("bp_app.monitoring_protocol_view.winsound.PlaySound") as play,
                patch.object(dialog, "after", return_value="scheduled"),
                patch.object(dialog, "after_cancel"),
            ):
                dialog.start()
                error.assert_called_once()
                play.assert_not_called()
                self.assertFalse(dialog.noise_enabled.get())
                self.assertEqual(dialog.phase, "rest")
                dialog.reset()

    def test_reset_and_close_stop_playback(self):
        dialog = self.dialog
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("bp_app.monitoring_protocol_view.winsound.PlaySound") as play,
        ):
            dialog.noise_file = Path(folder) / "noise.wav"
            dialog.noise_file.write_bytes(b"synthetic")
            dialog.noise_button.invoke()
            dialog.start()
            dialog.reset()
            self.assertEqual(play.call_args_list[-1], call(None, 0))
            dialog.start()
            self.assertTrue(dialog.close())
            self.assertEqual(play.call_args_list[-1], call(None, 0))

    def test_stop_failure_keeps_window_open_for_retry(self):
        dialog = self.dialog
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("bp_app.monitoring_protocol_view.winsound.PlaySound") as play,
            patch("bp_app.monitoring_protocol_view.messagebox.showerror") as error,
        ):
            dialog.noise_file = Path(folder) / "noise.wav"
            dialog.noise_file.write_bytes(b"synthetic")
            dialog.noise_button.invoke()
            dialog.start()
            play.side_effect = RuntimeError("stop failed")
            self.assertFalse(dialog.close())
            self.assertTrue(dialog.winfo_exists())
            self.assertTrue(dialog.noise_playing)
            error.assert_called_once()
            play.side_effect = None
            self.assertTrue(dialog.close())

    def test_application_close_stops_protocol_audio(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("bp_app.monitoring_protocol_view.winsound.PlaySound") as play,
            patch.object(self.root, "destroy") as destroy,
        ):
            path = Path(folder)
            app = ReadingDisplay(self.root, path, path, path / "readings.sqlite3")
            app.open_monitoring_protocol()
            dialog = app.monitoring_protocol_dialog
            dialog.noise_file = path / "noise.wav"
            dialog.noise_file.write_bytes(b"synthetic")
            dialog.noise_button.invoke()
            dialog.start()
            app.close()
            self.assertEqual(play.call_args_list[-1], call(None, 0))
            self.assertFalse(dialog.winfo_exists())
            destroy.assert_called_once()


if __name__ == "__main__":
    unittest.main()
