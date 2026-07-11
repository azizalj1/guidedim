#!/usr/bin/env python3
r"""GuideDim — turn off or dim the Xbox guide-button LED on GIP controllers (Windows).

Works with any controller that speaks GIP over USB (Xbox Series/One pads,
GameSir G7 / G7 Pro, etc.). No drivers, no admin, no dependencies.

  python guidedim.py
  pythonw guidedim.py   # no console window
"""

import ctypes
import queue
import sys
import threading
import tkinter as tk
import webbrowser

import xbled

GITHUB_URL = "https://github.com/azizalj1"
POLL_MS = 100

BG = "#141419"
CARD = "#1e1e26"
FG = "#e8e8ee"
MUTED = "#8a8a99"
ACCENT = "#3fb950"
BTN = "#2a2a35"
BTN_HOVER = "#3a3a4a"


class HoverButton(tk.Button):
    def __init__(self, master, **kw):
        super().__init__(
            master, bg=BTN, fg=FG, activebackground=BTN_HOVER, activeforeground=FG,
            relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 11),
            padx=18, pady=8, **kw)
        self.bind("<Enter>", lambda e: self.config(bg=BTN_HOVER))
        self.bind("<Leave>", lambda e: self.config(bg=BTN))


class GuideDimApp:
    def __init__(self, root):
        self.root = root
        self.handle = None
        self.devices = []
        self.sequence = 0
        self.results = queue.Queue()
        self.worker_busy = False
        self.pending = None

        root.title("GuideDim")
        root.configure(bg=BG)
        root.resizable(False, False)

        frm = tk.Frame(root, bg=BG, padx=28, pady=22)
        frm.pack()

        tk.Label(frm, text="GuideDim", bg=BG, fg=FG,
                 font=("Segoe UI Semibold", 18)).pack()
        tk.Label(frm, text="Xbox guide LED control", bg=BG, fg=MUTED,
                 font=("Segoe UI", 10)).pack(pady=(0, 14))

        btns = tk.Frame(frm, bg=BG)
        btns.pack()
        HoverButton(btns, text="Off",
                    command=lambda: self.request(xbled.MODE_OFF, 0)).pack(side="left", padx=5)
        HoverButton(btns, text="Soft glow",
                    command=lambda: self.request(xbled.MODE_ON, self.brightness.get() or xbled.BRIGHTNESS_DIM)
                    ).pack(side="left", padx=5)
        HoverButton(btns, text="On",
                    command=lambda: self.request(xbled.MODE_ON, xbled.BRIGHTNESS_DEFAULT)).pack(side="left", padx=5)

        card = tk.Frame(frm, bg=CARD, padx=18, pady=12)
        card.pack(pady=(18, 0), fill="x")
        self.slider_label = tk.StringVar()
        tk.Label(card, textvariable=self.slider_label, bg=CARD, fg=FG,
                 font=("Segoe UI", 10)).pack(anchor="w")
        self.brightness = tk.IntVar(value=xbled.BRIGHTNESS_DIM)
        self.slider = tk.Scale(
            card, from_=0, to=xbled.BRIGHTNESS_MAX, orient="horizontal", length=240,
            variable=self.brightness, command=lambda v: self.update_slider_label(),
            bg=CARD, fg=FG, troughcolor=BG, highlightthickness=0, bd=0,
            activebackground=ACCENT, showvalue=False, sliderrelief="flat")
        self.slider.pack()
        self.slider.bind("<ButtonRelease-1>",
                         lambda e: self.request(xbled.MODE_ON, self.brightness.get()))
        self.update_slider_label()

        self.status = tk.StringVar(value="Looking for controller...")
        tk.Label(frm, textvariable=self.status, bg=BG, fg=MUTED,
                 font=("Segoe UI", 9)).pack(pady=(14, 0))

        link = tk.Label(frm, text="github.com/azizalj1", bg=BG, fg="#58a6ff",
                        font=("Segoe UI", 9, "underline"), cursor="hand2")
        link.pack(pady=(6, 0))
        link.bind("<Button-1>", lambda e: webbrowser.open(GITHUB_URL))

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(POLL_MS, self.poll_results)
        self.request(None, None)  # connect in the background

    def update_slider_label(self):
        self.slider_label.set(f"Brightness  {self.brightness.get()} / {xbled.BRIGHTNESS_MAX}")

    def request(self, mode, brightness):
        """Queue an LED change; (None, None) = just connect/enumerate."""
        if self.worker_busy:
            self.pending = (mode, brightness)
            return
        self.worker_busy = True
        if mode is not None:
            self.status.set("Applying...")
        threading.Thread(target=self.worker, args=(mode, brightness), daemon=True).start()

    def worker(self, mode, brightness):
        try:
            if self.handle is None:
                self.handle = xbled.open_gip_or_none()
                if self.handle is None:
                    self.results.put(("error", "Controller not found — connect it via USB"))
                    return
            if not self.devices:
                self.devices = xbled.enumerate_devices(self.handle, stop_on_first=True)
                if not self.devices:
                    self.results.put(("error", "No controller found — plug it in and try again"))
                    return
            if mode is None:
                if all(xbled.is_wireless_dongle(d) for d in self.devices):
                    self.results.put(("error", "Wireless dongle detected — LED control needs a USB cable"))
                else:
                    self.results.put(("ok", f"Connected — {len(self.devices)} controller(s)"))
                return
            targets = [d for d in self.devices if not xbled.is_wireless_dongle(d)]
            if not targets:
                self.results.put(("error", "Wireless dongle doesn't forward LED commands — use a USB cable"))
                return
            self.sequence = self.sequence % 255 + 1
            try:
                for d in targets:
                    xbled.set_led(self.handle, d["id"], mode, brightness, self.sequence)
            except OSError:
                # controller likely reconnected with a new deviceId — re-enumerate once
                self.devices = xbled.enumerate_devices(self.handle, stop_on_first=True)
                targets = [d for d in self.devices if not xbled.is_wireless_dongle(d)]
                if not targets:
                    self.results.put(("error", "Controller lost — reconnect it"))
                    return
                for d in targets:
                    xbled.set_led(self.handle, d["id"], mode, brightness, self.sequence)
            if mode == xbled.MODE_OFF:
                self.results.put(("ok", "LED off"))
            else:
                self.results.put(("ok", f"LED on — brightness {brightness}"))
        except Exception as e:  # noqa: BLE001 - surface anything in the status bar
            self.results.put(("error", str(e)))

    def poll_results(self):
        try:
            while True:
                kind, msg = self.results.get_nowait()
                self.worker_busy = False
                self.status.set(msg)
                if kind == "error" and "lost" in msg:
                    self.devices = []
                if self.pending is not None:
                    mode, brightness = self.pending
                    self.pending = None
                    self.request(mode, brightness)
        except queue.Empty:
            pass
        self.root.after(POLL_MS, self.poll_results)

    def on_close(self):
        if self.handle is not None:
            xbled.kernel32.CloseHandle(self.handle)
        self.root.destroy()


def main():
    root = tk.Tk()
    try:  # crisp text on high-DPI displays
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    GuideDimApp(root)
    if "--selftest" in sys.argv:
        root.after(1500, root.destroy)
    root.mainloop()


if __name__ == "__main__":
    main()
