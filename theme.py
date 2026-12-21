"""AeMacroFriendin yhteinen ulkoasu: tumma nahka, pronssi ja kulta. Käytössä pääohjelmassa ja käynnistimessä."""

import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

BG = "#17110b"
PANEL = "#241a10"
EDGE = "#8a6a32"
GOLD = "#d9a441"
TEXT = "#eadcb8"
MUTED = "#a8977a"
FIELD = "#33261a"
BUTTON = "#3d2b18"
BUTTON_HOVER = "#5c4123"
BLOOD = "#7d1414"
BLOOD_HOVER = "#a01d1d"
SERIF = "Palatino Linotype"
TITLE_FONT = (SERIF, 22, "bold")
HEAD_FONT = (SERIF, 13, "bold")
BODY_FONT = (SERIF, 10)
BOLD_FONT = (SERIF, 10, "bold")
SMALL_FONT = (SERIF, 9, "italic")


def style_ttk(root):
    """Teeman värit ttk-valikoille (Combobox), joita tavallinen tk ei osaa värittää."""
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("TCombobox", fieldbackground=FIELD, background=BUTTON, foreground=TEXT,
                    arrowcolor=GOLD, bordercolor=EDGE, lightcolor=FIELD, darkcolor=FIELD)
    style.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)],
              selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", GOLD)],
              background=[("active", BUTTON_HOVER)])
    style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure("TNotebook.Tab", background=BUTTON, foreground=GOLD, font=BOLD_FONT, padding=(14, 4),
                    bordercolor=EDGE, lightcolor=BUTTON, darkcolor=BUTTON)
    style.map("TNotebook.Tab", background=[("selected", BUTTON_HOVER), ("active", BUTTON_HOVER)],
              foreground=[("selected", TEXT)], lightcolor=[("selected", BUTTON_HOVER)])
    style.configure("Vertical.TScrollbar", background=BUTTON, troughcolor=FIELD, arrowcolor=GOLD,
                    bordercolor=EDGE, lightcolor=BUTTON, darkcolor=BUTTON)
    style.map("Vertical.TScrollbar", background=[("active", BUTTON_HOVER)])
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", BUTTON_HOVER)
    root.option_add("*TCombobox*Listbox.selectForeground", GOLD)
    root.option_add("*TCombobox*Listbox.font", BODY_FONT)


def button(parent, text, command, primary=False, font=BOLD_FONT, **kw):
    bg, hover = (BLOOD, BLOOD_HOVER) if primary else (BUTTON, BUTTON_HOVER)
    b = tk.Button(parent, text=text, command=command, bg=bg, fg=TEXT if primary else GOLD,
                  activebackground=hover, activeforeground=TEXT, relief="ridge", bd=2,
                  font=font, cursor="hand2", padx=10, pady=2, highlightthickness=0, **kw)
    b.bind("<Enter>", lambda _: b.config(bg=hover))
    b.bind("<Leave>", lambda _: b.config(bg=bg))
    return b


def label(parent, text="", fg=TEXT, font=BODY_FONT, **kw):
    return tk.Label(parent, text=text, fg=fg, bg=parent["bg"], font=font, **kw)


def panel(parent, title):
    """Pronssireunainen paneeli otsikolla. Palauttaa (ulkokehys, sisältö)."""
    outer = tk.Frame(parent, bg=PANEL, highlightbackground=EDGE, highlightthickness=2)
    label(outer, f"✦ {title} ✦", fg=GOLD, font=HEAD_FONT).pack(anchor="w", padx=10, pady=(6, 2))
    body = tk.Frame(outer, bg=PANEL)
    body.pack(fill="both", expand=True, padx=10, pady=(0, 8))
    return outer, body


def listbox(parent, **kw):
    return tk.Listbox(parent, bg=FIELD, fg=TEXT, selectbackground=BUTTON_HOVER, selectforeground=GOLD,
                      font=BODY_FONT, relief="flat", highlightthickness=1, highlightbackground=EDGE,
                      highlightcolor=GOLD, activestyle="none", exportselection=False, **kw)


def combobox(parent, var, values=(), width=16):
    return ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=width, font=BODY_FONT)


def entry(parent, var, width=6):
    return tk.Entry(parent, textvariable=var, width=width, bg=FIELD, fg=TEXT, insertbackground=GOLD,
                    relief="flat", highlightthickness=1, highlightbackground=EDGE, font=BODY_FONT)


def checkbox(parent, text, var):
    return tk.Checkbutton(parent, text=text, variable=var, bg=parent["bg"], fg=TEXT, selectcolor=FIELD,
                          activebackground=parent["bg"], activeforeground=GOLD, font=BODY_FONT)


def asset(name):
    """Polku ohjelman mukana tulevaan tiedostoon (toimii myös exenä, jolloin tiedostot ovat _MEIPASS:ssa)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / name


def set_icon(window):
    try:
        window.iconbitmap(default=str(asset("icon.ico")))
    except tk.TclError:
        pass  # kuvake puuttuu: käytetään oletusta
