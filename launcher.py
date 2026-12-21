"""AeMacroFriend-käynnistin: pieni ikkuna, josta pääohjelman saa käyntiin yhdellä napilla.

Näyttää, montako Ashen Empires -ikkunaa on auki ja onko AeMacroFriend jo käynnissä. Jos on,
nappi tuo sen eteen. Käynnistin on kevyt (ei kuvantunnistusta), joten se aukeaa heti.
"""

import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import time
import tkinter as tk
from pathlib import Path

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

from theme import (  # noqa: E402
    BG, BOLD_FONT, GOLD, MUTED, SERIF, SMALL_FONT, TITLE_FONT, button, label, panel, set_icon,
)

APP_TITLE = "AeMacroFriend"  # pääohjelman ikkunan otsikko
FROZEN = getattr(sys, "frozen", False)
HERE = Path(sys.executable if FROZEN else __file__).resolve().parent
APP_EXE = HERE / "AeMacroFriend.exe"
REFRESH_MS = 1500
START_TIMEOUT = 30  # s; yhden tiedoston exe purkaa itsensä ensin, mikä vie muutaman sekunnin

user32 = ctypes.WinDLL("user32", use_last_error=True)
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.IsIconic.argtypes = [wt.HWND]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wt.HWND]
SW_RESTORE = 9


def window_titles():
    titles = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            titles.append(buf.value)
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return titles


def game_window_count():
    return sum(1 for t in window_titles() if t.lower().strip("[#] ") == "ashen empires")


def app_window():
    """Pääohjelman ikkuna. Sen otsikossa on tila, esim. "AeMacroFriend (running)", joten etsitään
    Tk-ikkunaa, jonka otsikko on "AeMacroFriend" tai alkaa "AeMacroFriend (" (ei kansioikkunaa)."""
    found = []

    def cb(hwnd, _):
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value
        if title == APP_TITLE or title.startswith(APP_TITLE + " ("):
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            if cls.value == "TkTopLevel":
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return found[0] if found else None


class Launcher:
    def __init__(self, root):
        self.root = root
        root.title("AeMacroFriend - launcher")
        root.configure(bg=BG)
        root.resizable(False, False)
        set_icon(root)
        self.starting_until = None
        self.games = tk.StringVar()
        self.app_state = tk.StringVar()
        self.status = tk.StringVar(value="Ready, adventurer.")

        label(root, "⚔  AeMacroFriend  ⚔", fg=GOLD, font=TITLE_FONT).pack(padx=30, pady=(16, 0))
        label(root, "An adventurer's helper for Ashen Empires", fg=MUTED, font=SMALL_FONT).pack()

        outer, body = panel(root, "Camp")
        outer.pack(fill="x", padx=18, pady=12)
        label(body, textvariable=self.games, font=BOLD_FONT).pack(anchor="w")
        label(body, textvariable=self.app_state, font=BOLD_FONT).pack(anchor="w", pady=(2, 0))

        self.start_btn = button(root, "⚔  START", self.launch, primary=True, font=(SERIF, 15, "bold"), width=18)
        self.start_btn.pack(pady=(2, 8))
        row = tk.Frame(root, bg=BG)
        row.pack()
        button(row, "Open folder", lambda: os.startfile(HERE)).pack(side="left", padx=4)
        button(row, "Close", root.destroy).pack(side="left", padx=4)
        label(root, textvariable=self.status, fg=GOLD, font=SMALL_FONT).pack(pady=(10, 0))
        label(root, "Ctrl+F9 record macro  ·  Ctrl+F10 start / stop", fg=MUTED,
              font=SMALL_FONT).pack(pady=(2, 14))

        root.bind("<Return>", lambda _: self.launch())
        self.refresh()

    def refresh(self):
        n = game_window_count()
        self.games.set(f"☠  Ashen Empires windows open: {n}" if n else
                       "☠  Ashen Empires isn't running (you can start it later)")
        running = bool(app_window())
        self.app_state.set("⛨  AeMacroFriend: running" if running else "⛨  AeMacroFriend: not running")
        if not self.starting_until:
            self.start_btn.config(text="⚔  SHOW" if running else "⚔  START")
        self.root.after(REFRESH_MS, self.refresh)

    def launch(self):
        hwnd = app_window()
        if hwnd:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
            user32.SetForegroundWindow(hwnd)
            self.status.set("AeMacroFriend brought to the front.")
            self.root.after(700, self.root.destroy)
            return
        if self.starting_until:
            return
        if FROZEN:
            if not APP_EXE.exists():
                self.status.set(f"{APP_EXE.name} wasn't found next to the launcher.")
                return
            cmd = [str(APP_EXE)]
        else:
            cmd = [sys.executable, str(HERE / "main.py")]
        subprocess.Popen(cmd, cwd=HERE)
        self.starting_until = time.monotonic() + START_TIMEOUT
        self.start_btn.config(text="⚔  STARTING…")
        self.wait_started(0)

    def wait_started(self, tick):
        """Sulkee käynnistimen, kun pääohjelman ikkuna on auennut."""
        if app_window():
            self.status.set("To battle! AeMacroFriend started.")
            self.root.after(600, self.root.destroy)
            return
        if time.monotonic() > self.starting_until:
            self.starting_until = None
            self.status.set("Starting took too long. Try again.")
            return
        self.status.set("Starting" + "." * (tick % 4))
        self.root.after(250, self.wait_started, tick + 1)


def main():
    root = tk.Tk()
    Launcher(root)
    root.mainloop()


if __name__ == "__main__":
    main()
