"""Timed prompts for a home blood pressure measurement session."""

import time
import tkinter as tk
import winsound
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .appearance import apply_current_appearance


class MonitoringProtocolDialog(tk.Toplevel):
    def __init__(self, parent, center_window):
        super().__init__(parent)
        self.withdraw()
        self.transient(parent)
        self.title("Prompted blood pressure monitoring protocol")
        self.phase = "ready"
        self.phase_started = 0.0
        self.timer_id = None
        self.noise_file = Path(__file__).parent / "assets" / "audiocheck.net_pinknoise.wav"
        self.noise_enabled = tk.BooleanVar(master=self, value=False)
        self.noise_playing = False
        self.clock_text = tk.StringVar(master=self, value="00:00")
        self.phase_text = tk.StringVar(master=self, value="Press Start and remain seated.")
        self.prompt_text = tk.StringVar(master=self, value="Ready to begin")

        content = ttk.Frame(self, padding=16)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="Prompted blood pressure monitoring protocol",
                  font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        ttk.Label(content, textvariable=self.clock_text,
                  font=("TkDefaultFont", 48, "bold")).pack(pady=(10, 0))
        ttk.Label(content, textvariable=self.phase_text, font=("TkDefaultFont", 11)).pack()
        ttk.Label(content, textvariable=self.prompt_text, font=("TkDefaultFont", 15, "bold"),
                  wraplength=620, justify="center").pack(pady=(12, 8))
        ttk.Label(
            content,
            text="The app cannot detect when you take a reading. Ensure the actual readings are at least "
                 "one minute apart; if you miss a prompt, restart or follow your clinician's advice.",
            wraplength=620, justify="left",
        ).pack(anchor="w", pady=(0, 10))
        self.noise_button = ttk.Checkbutton(
            content, text="Pink noise", variable=self.noise_enabled, command=self.toggle_noise,
        )
        self.noise_button.pack(anchor="center", pady=(0, 8))
        buttons = ttk.Frame(content)
        buttons.pack(anchor="center")
        self.start_button = ttk.Button(buttons, text="Start", command=self.start)
        self.start_button.pack(side="left", padx=4)
        ttk.Button(buttons, text="Reset", command=self.reset).pack(side="left", padx=4)
        ttk.Button(buttons, text="Close", command=self.close).pack(side="left", padx=4)

        guidance = ttk.LabelFrame(content, text="NICE home monitoring guidance (NG136)", padding=10)
        guidance.pack(fill="x", pady=(14, 0))
        ttk.Label(
            guidance,
            text="For confirming a diagnosis: take two consecutive seated readings at least one minute apart, "
                 "twice daily, ideally morning and evening, for at least 4 days and ideally 7. Exclude day 1 "
                 "and average the remaining readings. Use a validated device and a suitable cuff in a quiet, "
                 "relaxed setting, with the arm supported.\n\n"
                 "The 5-minute, 1-minute and 3-minute timer sequence is a separate prompting aid, not a "
                 "NICE requirement. The app does not verify technique or diagnose hypertension. "
                 "Review results with your clinician.",
            wraplength=620, justify="left",
        ).pack(anchor="w")
        ttk.Label(guidance, text="Source: NICE NG136, recommendations 1.1.3-1.1.4 and 1.2.7").pack(
            anchor="w", pady=(5, 0),
        )
        self.protocol("WM_DELETE_WINDOW", self.close)
        center_window(self, parent)
        apply_current_appearance(self)
        self.deiconify()

    def start(self):
        if self.phase != "ready":
            return
        self.phase = "rest"
        self.phase_started = time.monotonic()
        self.start_button.configure(state="disabled")
        self.phase_text.set("Resting before the first reading")
        self.prompt_text.set("Remain seated and relaxed")
        self.sync_noise()
        self.tick()

    def tick(self):
        self.timer_id = None
        now = time.monotonic()
        elapsed = max(0, int(now - self.phase_started))
        if self.phase == "rest":
            if elapsed >= 300:
                self.phase = "pause"
                self.phase_started = now
                self.clock_text.set("05:00")
                self.phase_text.set("Stopwatch paused for one minute")
                self.prompt_text.set("Take first blood pressure reading")
                self.sync_noise()
                self.bell()
            else:
                self.clock_text.set(f"{elapsed // 60:02d}:{elapsed % 60:02d}")
        elif self.phase == "pause":
            if elapsed >= 60:
                self.phase = "interval"
                self.phase_started = now
                self.phase_text.set("Stopwatch running for another three minutes")
                self.prompt_text.set("Remain still and relaxed")
                self.sync_noise()
        elif self.phase == "interval":
            if elapsed >= 180:
                self.phase = "complete"
                self.clock_text.set("08:00")
                self.phase_text.set("Stopwatch stopped")
                self.prompt_text.set("Take second blood pressure reading")
                self.sync_noise()
                self.bell()
            else:
                total = 300 + elapsed
                self.clock_text.set(f"{total // 60:02d}:{total % 60:02d}")
        if self.phase in ("rest", "pause", "interval"):
            self.timer_id = self.after(100, self.tick)

    def reset(self):
        if self.timer_id is not None:
            self.after_cancel(self.timer_id)
            self.timer_id = None
        self.phase = "ready"
        self.sync_noise()
        self.clock_text.set("00:00")
        self.phase_text.set("Press Start and remain seated.")
        self.prompt_text.set("Ready to begin")
        self.start_button.configure(state="normal")

    def close(self):
        if self.timer_id is not None:
            self.after_cancel(self.timer_id)
            self.timer_id = None
        self.phase = "ready"
        if not self.sync_noise():
            return False
        self.destroy()
        return True

    def toggle_noise(self):
        if self.noise_enabled.get() and not self.noise_file.is_file():
            path = filedialog.askopenfilename(
                parent=self, title="Select a pink noise WAV file",
                filetypes=(("WAV audio", "*.wav"), ("All files", "*.*")),
            )
            if not path:
                self.noise_enabled.set(False)
                return
            self.noise_file = Path(path)
        self.sync_noise()

    def sync_noise(self):
        should_play = self.noise_enabled.get() and self.phase in ("rest", "interval")
        if should_play and not self.noise_playing:
            if not self.noise_file.is_file():
                self.noise_enabled.set(False)
                messagebox.showerror(
                    "Could not play pink noise",
                    "The selected WAV file is no longer available. Tick Pink noise to choose a file.",
                    parent=self,
                )
                return False
            try:
                winsound.PlaySound(
                    str(self.noise_file),
                    winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP | winsound.SND_NODEFAULT,
                )
            except (OSError, RuntimeError) as exc:
                self.noise_enabled.set(False)
                messagebox.showerror("Could not play pink noise", str(exc), parent=self)
                return False
            self.noise_playing = True
        elif not should_play and self.noise_playing:
            try:
                winsound.PlaySound(None, 0)
            except (OSError, RuntimeError) as exc:
                messagebox.showerror("Could not stop pink noise", str(exc), parent=self)
                return False
            self.noise_playing = False
        return True
