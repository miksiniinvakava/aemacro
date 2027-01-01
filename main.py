"""AeMacroFriend - makrot ja mobien metsästys Ashen Empiresiin, kaikki yhdessä ikkunassa.

Ylhäällä jokaiselle peli-ikkunalle valitaan mobi, makro, milloin makro ajetaan ja rooli.
Alhaalla luodaan mobit (nimi ja/tai kuvat erikseen) ja nauhoitetaan makrot.
Klikkaukset ja näppäimet lähetetään peli-ikkunoille taustalla (ks. engine.py).

Pikanäppäimet (toimivat myös pelin ollessa aktiivinen):
    Ctrl+F9  = aloita / lopeta makron nauhoitus
    Ctrl+F10 = käynnistä / pysäytä kaikki peli-ikkunat
"""

import base64
import json
import re
import threading
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import engine  # asettaa DPI-tietoisuuden, joten tuodaan ennen kuin ikkunoita luodaan
import cv2
import numpy as np
from pynput import keyboard, mouse

import vision
from engine import (
    CLICK_BUTTONS, CTRL_KEYS, GA_ROOT, MACROS_DIR, NO_TASK, SETTINGS_FILE, SW_RESTORE, TARGETS_DIR,
    BackgroundPlayer, SharedTarget, choose_target, click_point, find_game_windows, hunt_config,
    inside_client, key_to_vk, load_macro, load_mining_messages, region_center, run_follow, run_hunt, run_macro,
    run_mining, run_timers, screen_to_client,
    search_bounds, user32, window_pid, window_title, without_own,
)
from guide import GUIDE
from theme import (
    BG, BODY_FONT, BOLD_FONT, BUTTON_HOVER, FIELD, GOLD, HEAD_FONT, MUTED, PANEL, SERIF, SMALL_FONT,
    TEXT, TITLE_FONT, asset, button, checkbox, combobox, entry, label, listbox, panel, set_icon, style_ttk,
)

HOTKEY_RECORD = keyboard.Key.f9   # Ctrl+F9; pelkät F-näppäimet ovat pelin pikapalkissa
HOTKEY_RUN = keyboard.Key.f10     # Ctrl+F10
# Ajastetun näppäimen tallennus: muokkausnäppäimet odottavat varsinaista näppäintä, ja niiden tila luetaan
# Tk:n tapahtumasta (Windowsissa Shift 0x1, Ctrl 0x4, Alt 0x20000).
MODIFIER_KEYSYMS = {"Control_L", "Control_R", "Shift_L", "Shift_R", "Alt_L", "Alt_R"}
MODIFIER_STATE = {"Ctrl": 0x4, "Shift": 0x1, "Alt": 0x20000}
WATCH_INTERVAL_MS = 2000          # kuinka usein uusia/suljettuja peli-ikkunoita tarkistetaan

ALL_MOBS = "All mobs"
MINING = "⛏ Mining"
CHOPPING = "♣ Lumberjacking"
# Aiemmin keräily valittiin rivin Mob-listasta näillä nimillä.
LEGACY_GATHER = {"⛏ Mine rock": MINING, "♣ Chop trees": CHOPPING}
WHEN = ("Continuously", "When mob found", "When attacked")
ROLES = ("Independent", "Leader", "Follower")
ROW_KEYS = ("mob", "macro", "when", "role", "follow", "gather", "char", "on", "stay")  # ikkunan rivin valinnat
# Hahmoluokka: valinta asettaa ikkunan ajastetuiksi näppäimiksi luokan oletukset (settings["class_keys"]).
CLASSES = ("Mage", "Warrior")
# Maagin oletus: riimupaikkojen 1-8 täyttö Ctrl+F1...Ctrl+F8 (F1 = vk 112).
MAGE_KEYS = [{"vk": 111 + i, "name": f"Ctrl+F{i}", "mods": ["Ctrl"], "every": 3.0, "rune": i,
              "rune_below": engine.RUNE_BELOW} for i in range(1, 9)]
# Vanhoihin (suomenkielisiin) asetuksiin tallentuneet arvot.
LEGACY_ROW_VALUES = {"Kaikki mobit": ALL_MOBS, "Jatkuvasti": WHEN[0], "Kun mobi löytyy": WHEN[1],
                     "Itsenäinen": ROLES[0], "Johtaja": ROLES[1], "Seuraaja": ROLES[2]}
LEGACY_CLICK_MODES = {"Vasen": "Left", "Oikea": "Right"}

DEFAULT_SETTINGS = {
    "region": None,
    "threshold": 0.75,
    "click_target": True,
    "click_mode": "Left",
    "click_count": "2",
    "click_offset": "25",
    "min_wait": "2",
    "reclick": "3",
    "max_time": "30",
    "ignore_radius": "0",
    "loop_pause": "1.0",
    "follow_name": None,
    "follow_keys": engine.FOLLOW_KEYS,
    "mine_key": None,
    "mine_next_distance": "400",
    "mine_reach": "70",
    "mine_step": "0.15",
    "mine_rock": None,
    "mine_area": None,
    "chop_key": None,
    "chop_next_distance": "100",
    "chop_reach": "70",
    "chop_tree": None,
    "chop_area": None,
    "manual_pause": True,
}
LEADER_NAME_FILE = "leader_name.png"
MINE_MAP_FILE = "mining_map.png"   # kartta, jolle louhinta-alue on rajattu
# Keräilytyöt rivin Mob-valinnasta: asetusten avaimet ja tekstit (louhinta ja puunhakkuu).
GATHER = {
    MINING: {"kind": "mine", "job": "Mine", "title": "Mining", "noun": "rock", "verb": "mine",
             "key": "mine_key", "target": "mine_rock", "area": "mine_area", "map_file": MINE_MAP_FILE,
             "next": "mine_next_distance", "reach": "mine_reach", "tool": "pick"},
    CHOPPING: {"kind": "chop", "job": "Chop", "title": "Lumberjacking", "noun": "tree", "verb": "chop",
               "key": "chop_key", "target": "chop_tree", "area": "chop_area", "map_file": "chopping_map.png",
               "next": "chop_next_distance", "reach": "chop_reach", "tool": "axe"},
}

def list_json(folder):
    return sorted(p.stem for p in folder.glob("*.json")) if folder.exists() else []


def safe_name(name):
    return re.sub(r'[\\/:*?"<>|]+', "_", name.strip())


# ---------------------------------------------------------------------------
# Kuvaikkuna (rajaus ja esikatselu)
# ---------------------------------------------------------------------------

def to_photo(img):
    _, data = cv2.imencode(".png", img)
    return tk.PhotoImage(data=base64.b64encode(data.tobytes()))


ICON_SIZES = (64, 32, 16)
STATE_TEXT = {"running": "running", "paused": "paused - you are moving", "stopped": "stopped"}


def state_icon(base, state):
    """Tehtäväpalkin kuvake tilan mukaan: käynnissä vihreä ▶, tauolla oranssi ⏸, pysäytettynä himmeä."""
    img = base.copy()
    if state == "stopped":
        gray = cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2GRAY)
        img[:, :, :3] = cv2.cvtColor((gray * 0.55 + 70).astype("uint8"), cv2.COLOR_GRAY2BGR)
        return img
    s = img.shape[0]
    c, r = (int(s * 0.70), int(s * 0.70)), int(s * 0.29)
    color = (60, 190, 40, 255) if state == "running" else (0, 160, 255, 255)
    cv2.circle(img, c, r + max(2, s // 40), (20, 20, 20, 255), -1, cv2.LINE_AA)
    cv2.circle(img, c, r, color, -1, cv2.LINE_AA)
    white = (255, 255, 255, 255)
    if state == "running":
        k = r * 0.5
        pts = [(c[0] - k * 0.7, c[1] - k), (c[0] - k * 0.7, c[1] + k), (c[0] + k, c[1])]
        cv2.fillPoly(img, [np.array(pts, np.int32)], white, cv2.LINE_AA)
    else:
        w, h = int(r * 0.25), int(r * 0.5)
        for dx in (-int(r * 0.33), int(r * 0.33)):
            cv2.rectangle(img, (c[0] + dx - w // 2, c[1] - h), (c[0] + dx + w // 2, c[1] + h), white, -1)
    return img


def fit_to_screen(widget, img):
    h, w = img.shape[:2]
    scale = min(1.0, widget.winfo_screenwidth() * 0.9 / w, widget.winfo_screenheight() * 0.8 / h)
    if scale < 1.0:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return img, scale


class ImageWindow(tk.Toplevel):
    """Näyttää kuvan. Jos on_select on annettu, käyttäjä voi rajata alueen hiirellä;
    jos on_point on annettu, käyttäjä klikkaa yhden kohdan."""

    def __init__(self, master, img, title, hint="", on_select=None, on_point=None):
        super().__init__(master, bg=BG)
        self.title(title)
        self.transient(master)  # pysyy sovelluksen päällä, mutta ei muiden ohjelmien päällä
        self.on_select = on_select
        self.on_point = on_point
        disp, self.scale = fit_to_screen(self, img)
        self.photo = to_photo(disp)
        if hint:
            label(self, hint, fg=GOLD, font=BOLD_FONT).pack(anchor="w", padx=8, pady=6)
        self.canvas = tk.Canvas(self, width=disp.shape[1], height=disp.shape[0], highlightthickness=0,
                                cursor="crosshair" if on_select or on_point else "")
        self.canvas.pack()
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.start = None
        self.rect = None
        if on_select:
            self.canvas.bind("<ButtonPress-1>", self.on_press)
            self.canvas.bind("<B1-Motion>", self.on_drag)
            self.canvas.bind("<ButtonRelease-1>", self.on_release)
        elif on_point:
            self.canvas.bind("<ButtonRelease-1>", self.on_click)
        self.bind("<Escape>", lambda _: self.destroy())
        self.lift()
        self.focus_force()

    def on_click(self, e):
        self.destroy()
        self.on_point((int(e.x / self.scale), int(e.y / self.scale)))

    def on_press(self, e):
        self.start = (e.x, e.y)
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = self.canvas.create_rectangle(e.x, e.y, e.x, e.y, outline=GOLD, width=2)

    def on_drag(self, e):
        if self.start:
            self.canvas.coords(self.rect, *self.start, e.x, e.y)

    def on_release(self, e):
        if not self.start:
            return
        x0, y0 = self.start
        x, y = int(min(x0, e.x) / self.scale), int(min(y0, e.y) / self.scale)
        w, h = int(abs(e.x - x0) / self.scale), int(abs(e.y - y0) / self.scale)
        self.start = None
        if w < 4 or h < 4:
            return
        self.destroy()
        self.on_select((x, y, w, h))


# ---------------------------------------------------------------------------
# Sovellus
# ---------------------------------------------------------------------------

class App:
    def __init__(self, root):
        self.root = root
        root.title("AeMacroFriend")
        root.configure(bg=BG)
        root.resizable(False, False)
        style_ttk(root)
        set_icon(root)

        self.targets = []          # kaikki nimet ja kuvat (vision.Target), mobin nimi = target.name
        self.mobs = []             # mobien nimet listan järjestyksessä
        self.mob_lines = []        # mobilistan rivit: (mobin nimi, Target tai None)
        self.macro_names = []
        self.settings = dict(DEFAULT_SETTINGS)
        self.game_windows = []
        self.slots = []            # ikkunapaikat: indeksi = ikkunan numero - 1, arvo hwnd tai None
        self.window_info = {}      # hwnd -> (PID, Sandboxie)
        self.rows = {}             # hwnd -> {"mob", "macro", "when", "role", "status"} (tk-muuttujat)
        self.row_combos = []
        self.saved_rows = []
        self.combat_regions = {}   # hwnd -> COMBAT-lokin alue (x, y, w, h)
        self.map_regions = {}      # hwnd -> kartan alue (x, y, w, h), louhintaa varten
        self.row_buttons = {}      # (hwnd, "timers" / "combat" / "map" / "gather_log") -> rivin nappi
        self.timer_keys = {}       # hwnd -> ajastetut pikanäppäimet [{"vk", "name", "every"}]
        self.gather_logs = {}      # hwnd -> keräilyviestien (chat) alue
        self.gather_names = {g["kind"]: [] for g in GATHER.values()}  # kivi- ja puutyypit (eivät ole mobeja)
        self.gather_ui = {}        # kind -> Gathering-välilehden kentät
        self.run_btns = []
        self.settings_win = None
        self.save_warned = False

        self.lock = threading.Lock()
        self.recording = False
        self.rec_events = []
        self.rec_hwnd = None
        self.rec_last = None
        self.rec_down = set()
        self.rec_buttons = set()
        self.ctrl_down = False

        self.stops = {}            # hwnd -> threading.Event: ikkunan töiden pysäytys
        self.window_jobs = {}      # hwnd -> käynnissä olevien töiden määrä
        self.restarting = set()    # ikkunat, joiden työt käynnistetään uudelleen, kun vanhat loppuvat
        self.pending_changes = {}  # hwnd -> after-tunniste (rivin muutosten viive)
        self.leader = None
        self.shared = None
        self.running = 0
        self.parts = {}            # hwnd -> {"Macro": teksti, "Mob": teksti}
        self.status = tk.StringVar(value="Welcome, adventurer! New here? Open the Guide tab.")

        self.load_settings()
        engine.manual.enabled = bool(self.settings.get("manual_pause", True))
        self.build()
        self.refresh_mobs()
        self.refresh_macros()
        self.refresh_windows()  # vasta nyt: rivien tallennetut valinnat tarkistetaan mobi- ja makrolistoja vasten
        root.after(WATCH_INTERVAL_MS, self.watch_windows)

        self.mouse_listener = mouse.Listener(on_move=self.on_move, on_click=self.on_click, on_scroll=self.on_scroll)
        self.key_listener = keyboard.Listener(on_press=self.on_press, on_release=self.on_release)
        self.mouse_listener.start()
        self.key_listener.start()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.report_callback_exception = self.callback_error
        self.state_icons = self.make_state_icons()
        self.app_state = None
        self.update_app_state()
        problem = engine.data_dir_problem()
        if problem:
            self.set_status("Mobs, macros and settings can't be saved in this folder - see the warning.")
            root.after(300, lambda: messagebox.showwarning("Can't save here", problem, parent=root))

    # --- rakenne -----------------------------------------------------------

    def build(self):
        root = self.root
        header = tk.Frame(root, bg=BG)
        header.pack(pady=(10, 2))
        label(header, "⚔  AeMacroFriend  ⚔", fg=GOLD, font=TITLE_FONT).pack()
        label(header, "Macros and mob hunting for Ashen Empires", fg=MUTED, font=SMALL_FONT).pack()

        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True, padx=12, pady=(6, 0))
        tab = tk.Frame(tabs, bg=BG)
        tabs.add(tab, text="⚔ Control")
        tabs.add(self.build_gathering(tabs), text="⛏ Gathering")
        tabs.add(self.build_guide(tabs), text="✦ Guide")

        outer, self.win_body = panel(tab, "Game windows")
        outer.pack(fill="x", pady=6)

        lower = tk.Frame(tab, bg=BG)
        lower.pack(fill="both", pady=6)

        mob_outer, mob = panel(lower, "Mobs")
        mob_outer.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.mob_list = listbox(mob, height=9, width=36)
        self.mob_list.pack(fill="both", expand=True)
        row = tk.Frame(mob, bg=PANEL)
        row.pack(pady=(6, 2))
        button(row, "+ Mob", self.add_mob).pack(side="left", padx=2)
        button(row, "+ Name", lambda: self.add_template(text=True)).pack(side="left", padx=2)
        button(row, "+ Image", lambda: self.add_template(text=False)).pack(side="left", padx=2)
        button(row, "Delete", self.delete_mob_item).pack(side="left", padx=2)
        row = tk.Frame(mob, bg=PANEL)
        row.pack(pady=(2, 2))
        button(row, "Click point", self.set_click_point).pack(side="left", padx=2)
        button(row, "Preview", self.preview).pack(side="left", padx=2)
        label(mob, "Name: select the name text, then click the mob's body (recommended).\n"
                   "Image: select the body or ship - only if the name is often off screen.",
              fg=MUTED, font=SMALL_FONT, justify="left").pack(anchor="w")

        mac_outer, mac = panel(lower, "Macros")
        mac_outer.pack(side="left", fill="both", expand=True, padx=(6, 0))
        self.macro_list = listbox(mac, height=9, width=24)
        self.macro_list.pack(fill="both", expand=True)
        row = tk.Frame(mac, bg=PANEL)
        row.pack(pady=(6, 2))
        self.rec_btn = button(row, "● Record (Ctrl+F9)", self.toggle_record)
        self.rec_btn.pack(side="left", padx=2)
        button(row, "Delete", self.delete_macro).pack(side="left", padx=2)
        label(mac, "Press Ctrl+F9 in the game, do your actions\nand press Ctrl+F9 again.",
              fg=MUTED, font=SMALL_FONT, justify="left").pack(anchor="w")

        bottom = tk.Frame(tab, bg=BG)
        bottom.pack(fill="x", pady=(4, 6))
        button(bottom, "⚙ Settings", self.open_settings).pack(side="left")
        self.run_button(bottom).pack(side="right")
        # Kiinteä korkeus kahdelle riville, ettei ikkuna muuta kokoaan pitkän viestin kohdalla.
        label(root, textvariable=self.status, fg=GOLD, font=SMALL_FONT, wraplength=760, height=2,
              justify="left", anchor="nw").pack(fill="x", padx=14, pady=(2, 10))

    def build_guide(self, parent):
        tab = tk.Frame(parent, bg=PANEL)
        text = tk.Text(tab, width=100, height=26, wrap="word", bg=PANEL, fg=TEXT, font=BODY_FONT, relief="flat",
                       padx=14, pady=10, cursor="arrow", highlightthickness=0, spacing2=2)
        bar = ttk.Scrollbar(tab, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.tag_configure("h", font=HEAD_FONT, foreground=GOLD, spacing1=12, spacing3=4)
        text.tag_configure("p", spacing3=4)
        text.tag_configure("b", lmargin1=12, lmargin2=24, spacing3=4)
        for style, line in GUIDE:
            text.insert("end", (f"✦ {line}" if style == "h" else line) + "\n", style)
        text.configure(state="disabled")
        return tab

    def run_button(self, parent):
        btn = button(parent, "⚔  START  (Ctrl+F10)", self.toggle_run, primary=True, font=(SERIF, 13, "bold"), width=24)
        self.run_btns.append(btn)
        return btn

    def set_run_text(self, text):
        for btn in self.run_btns:
            btn.config(text=text)

    # --- keräily (Gathering-välilehti) ------------------------------------

    def build_gathering(self, parent):
        """Louhinta ja puunhakkuu omalla välilehdellään: ikkunoiden valinnat, kivi- ja puutyypit kuvineen
        ja kaikki keräilyn asetukset."""
        tab = tk.Frame(parent, bg=BG)
        outer, self.gather_body = panel(tab, "Game windows")
        outer.pack(fill="x", pady=6)
        lower = tk.Frame(tab, bg=BG)
        lower.pack(fill="both", pady=6)
        for i, g in enumerate(GATHER.values()):
            p_outer, body = panel(lower, g["title"])
            p_outer.pack(side="left", fill="both", expand=True, padx=(0, 6) if i == 0 else (6, 0))
            self.build_skill(body, g)
        bottom = tk.Frame(tab, bg=BG)
        bottom.pack(fill="x", pady=(4, 6))
        label(bottom, "Key press per step (s, one tile):").pack(side="left")
        entry(bottom, self.setting_var("mine_step")).pack(side="left", padx=6)
        label(bottom, "Movement keys: ⚙ Settings", fg=MUTED, font=SMALL_FONT).pack(side="left", padx=8)
        self.run_button(bottom).pack(side="right")
        self.refresh_gather()
        return tab

    def setting_var(self, key):
        """Tekstikenttä, joka päivittää asetuksen heti, kun sitä muutetaan."""
        var = tk.StringVar(value=str(self.settings.get(key) or DEFAULT_SETTINGS.get(key) or ""))

        def changed(*_):
            self.settings[key] = var.get()
        var.trace_add("write", changed)
        return var

    def build_skill(self, body, g):
        kind = g["kind"]
        ui = self.gather_ui[kind] = {"target": tk.StringVar(value=self.settings.get(g["target"]) or ""),
                                     "area": tk.StringVar(), "lines": []}
        label(body, f"{g['tool'].capitalize()} key (hotbar):").grid(row=0, column=0, sticky="w")
        kb = button(body, (self.settings.get(g["key"]) or {}).get("name", "not set"), None, font=BODY_FONT, width=10)
        kb.config(command=lambda: self.gather_capture_key(g, kb))
        kb.grid(row=0, column=1, sticky="w", pady=2)

        label(body, f"{g['noun'].capitalize()} type:").grid(row=1, column=0, sticky="w")
        ui["combo"] = combobox(body, ui["target"], width=18)
        ui["combo"].grid(row=1, column=1, sticky="w", pady=2)
        ui["combo"].bind("<<ComboboxSelected>>", lambda _: self.choose_gather_target(g))
        button(body, "+ New", lambda: self.gather_new(g), font=BODY_FONT).grid(row=1, column=2, sticky="w", padx=4)

        ui["list"] = listbox(body, height=5, width=40)
        ui["list"].grid(row=2, column=0, columnspan=3, sticky="ew", pady=(4, 2))
        btns = tk.Frame(body, bg=PANEL)
        btns.grid(row=3, column=0, columnspan=3, sticky="w")
        button(btns, "+ Picture", lambda: self.gather_add_picture(g), font=BODY_FONT).pack(side="left", padx=(0, 2))
        button(btns, "Stand point", lambda: self.gather_stand_point(g), font=BODY_FONT).pack(side="left", padx=2)
        button(btns, "Delete", lambda: self.gather_delete(g), font=BODY_FONT).pack(side="left", padx=2)
        button(btns, "Preview", lambda: self.gather_preview(g), font=BODY_FONT).pack(side="left", padx=2)
        hint = ("+ Picture: a tight square (about 50 × 50 px) from the middle of the leaves.\n"
                "Stand point: click the bottom of the trunk." if kind == "chop" else
                "+ Picture: select one rock tightly. Add a few rocks of that kind.")
        label(body, hint, fg=MUTED, font=SMALL_FONT, justify="left").grid(row=4, column=0, columnspan=3, sticky="w")

        label(body, f"{g['title']} area on the map:").grid(row=5, column=0, sticky="w", pady=(6, 0))
        label(body, textvariable=ui["area"], fg=MUTED).grid(row=5, column=1, sticky="w", pady=(6, 0))
        button(body, "Select", lambda: self.pick_gather_area(g), font=BODY_FONT).grid(row=5, column=2, sticky="w",
                                                                                     padx=4, pady=(6, 0))
        label(body, f"Next {g['noun']} at least (px from an emptied one):").grid(row=6, column=0, columnspan=2,
                                                                                 sticky="w")
        entry(body, self.setting_var(g["next"])).grid(row=6, column=2, sticky="w", padx=4, pady=1)
        label(body, "Stand within (px from the stand point):").grid(row=7, column=0, columnspan=2, sticky="w")
        entry(body, self.setting_var(g["reach"])).grid(row=7, column=2, sticky="w", padx=4, pady=1)

    def gather_targets(self, g, name=None):
        """Valitun kivi- tai puutyypin kuvat (nimikuvia ei käytetä keräilyssä)."""
        name = name if name is not None else self.settings.get(g["target"])
        return [t for t in self.targets if t.name == name and not t.key_color]

    def refresh_gather(self):
        for g in GATHER.values():
            ui = self.gather_ui.get(g["kind"])
            if not ui:
                continue
            names = self.gather_names[g["kind"]]
            ui["combo"]["values"] = names
            if ui["target"].get() not in names:
                ui["target"].set(names[0] if names else "")
            self.settings[g["target"]] = ui["target"].get() or None
            ui["area"].set("selected" if self.load_mining_map(g) is not None else "not selected")
            lb, ui["lines"] = ui["list"], []
            lb.delete(0, "end")
            name = ui["target"].get()
            if not name:
                lb.insert("end", f"Click + New to add a {g['noun']} type.")
                lb.itemconfig("end", fg=MUTED)
                continue
            for t in [t for t in self.targets if t.name == name]:
                if t.key_color:
                    lb.insert("end", f"name picture - not used for {g['title'].lower()}, delete it")
                    lb.itemconfig("end", fg=MUTED)
                else:
                    stand = (f"stand {t.click_offset[1]:+d} px from the middle" if t.click_offset
                             else "stand point: not set" if g["kind"] == "chop" else "")
                    lb.insert("end", f"picture  {t.image.shape[1]}×{t.image.shape[0]}   {stand}")
                ui["lines"].append(t)
            if not ui["lines"]:
                lb.insert("end", "No pictures yet. Click + Picture.")
                lb.itemconfig("end", fg=MUTED)

    def refresh_lists(self, name=None):
        self.refresh_mobs()
        self.refresh_gather()
        if name in self.mobs:
            self.select_mob(name)

    def choose_gather_target(self, g):
        self.settings[g["target"]] = self.gather_ui[g["kind"]]["target"].get() or None
        self.save_settings()
        self.refresh_gather()

    def gather_new(self, g):
        name = simpledialog.askstring(f"New {g['noun']} type",
                                      f"Name of the {g['noun']} type (e.g. {'HW tree' if g['kind'] == 'chop' else 'Silver rock'}):",
                                      parent=self.root)
        name = (name or "").strip()
        if not name:
            return None
        if name in self.mobs or any(name in names for k, names in self.gather_names.items() if k != g["kind"]):
            messagebox.showwarning(f"New {g['noun']} type", f"'{name}' is already used. Choose another name.",
                                   parent=self.root)
            return None
        if name not in self.gather_names[g["kind"]]:
            self.gather_names[g["kind"]].append(name)
        self.gather_ui[g["kind"]]["target"].set(name)
        self.choose_gather_target(g)
        self.set_status(f"{g['noun'].capitalize()} type '{name}' created. Add its pictures with + Picture.")
        return name

    def gather_add_picture(self, g):
        name = self.settings.get(g["target"]) or self.gather_new(g)
        if not name:
            return
        hint = (f"Select a tight square (about 50 × 50 px) in the middle of the leaves of a '{name}', "
                "with no ground or other trees in it." if g["kind"] == "chop" else
                f"Select one '{name}' tightly, with as little ground around it as possible.")
        self.ask_window(lambda h: self.crop_template(h, name, False, hint=hint + "  (Esc cancels)"))

    def gather_stand_point(self, g):
        name = self.settings.get(g["target"])
        images = self.gather_targets(g)
        if not images:
            self.set_status(f"Add pictures of the {g['noun']} first (+ Picture).")
            return
        self.set_stand_point(name, images)

    def gather_delete(self, g):
        ui = self.gather_ui[g["kind"]]
        name = ui["target"].get()
        if not name:
            return
        sel = ui["list"].curselection()
        if sel and sel[0] < len(ui["lines"]):
            target = ui["lines"][sel[0]]
            if not messagebox.askyesno("Delete", f"Delete this picture of '{name}'?", parent=self.root):
                return
            remove = [target]
        else:
            if not messagebox.askyesno("Delete", f"No picture is selected. Delete the {g['noun']} type '{name}' "
                                       "and all its pictures?", parent=self.root):
                return
            remove = [t for t in self.targets if t.name == name]
            self.gather_names[g["kind"]].remove(name)
        for t in remove:
            self.targets.remove(t)
            if t.file:
                (TARGETS_DIR / t.file).unlink(missing_ok=True)
        self.save_settings()
        self.refresh_gather()

    def gather_capture_key(self, g, btn):
        btn.config(text="press a key")

        def got(e):
            self.root.unbind("<Key>")
            self.settings[g["key"]] = {"vk": e.keycode, "name": e.keysym}
            btn.config(text=e.keysym)
            self.save_settings()
            self.set_status(f"{g['title']} key set to {e.keysym}.")
        self.root.bind("<Key>", got)
        self.root.focus_set()

    def pick_gather_area(self, g):
        def crop(hwnd):
            region = self.map_regions.get(hwnd)
            if not region:
                messagebox.showwarning(f"{g['title']} area", "Select the Map on this window's row first.",
                                       parent=self.root)
                return
            img = self.grab(hwnd)
            if img is None:
                return

            def done(rect):
                mx, my, mw, mh = region
                x, y, w, h = rect
                x0, y0 = max(x, mx), max(y, my)
                x1, y1 = min(x + w, mx + mw), min(y + h, my + mh)
                if x1 - x0 < 5 or y1 - y0 < 5:
                    messagebox.showwarning(f"{g['title']} area", "Drag the box on the Map panel.", parent=self.root)
                    return
                try:
                    TARGETS_DIR.mkdir(exist_ok=True)
                    vision.save_png(TARGETS_DIR / g["map_file"], img[my:my + mh, mx:mx + mw])
                except OSError as e:
                    self.save_failed(f"the {g['title'].lower()} map", e)
                    return
                self.settings[g["area"]] = [x0 - mx, y0 - my, x1 - x0, y1 - y0]
                self.save_settings()
                self.refresh_gather()
                self.set_status(f"{g['title']} area selected.")
            ImageWindow(self.root, img, f"{g['title']} area", f"Drag a box on the Map panel around the area to "
                        f"{g['verb']}. Keep the map at the same zoom while {g['title'].lower()}.  (Esc cancels)", done)
        self.ask_window(crop)

    def gather_preview(self, g):
        """Näyttää, mitkä kivet tai puut löytyvät: kuvan rajaus, seisontakohta (sininen), klikkauskohta
        (punainen risti) ja Stand within -ympyrä hahmon ympärillä."""
        targets = self.gather_targets(g)
        if not targets:
            self.set_status(f"Add pictures of the {g['noun']} first (+ Picture).")
            return
        threshold, region = float(self.settings["threshold"]), self.settings.get("region")
        reach = engine.to_float(self.settings.get(g["reach"]), 70)
        wins = [h for h in self.game_windows if h in self.rows and GATHER.get(self.rows[h]["gather"].get()) is g]
        counts = []
        for hwnd in wins or self.game_windows:
            img = vision.capture(hwnd)
            if img is None:
                counts.append(f"{self.window_label(hwnd)}: no picture")
                continue
            matches = vision.find_matches(img, targets, threshold, region)
            bounds = search_bounds(img.shape, region)
            cx, cy = region_center(img.shape, region)
            shown = img.copy()
            cv2.circle(shown, (int(cx), int(cy)), int(reach), (255, 0, 255), 2, cv2.LINE_AA)
            for mt in matches:
                stand, hit = engine.gather_points_for(mt, bounds, g["kind"])
                cv2.rectangle(shown, (mt.x, mt.y), (mt.x + mt.w, mt.y + mt.h), (60, 200, 60), 2)
                cv2.putText(shown, f"{mt.score:.2f}", (mt.x, mt.y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                            (60, 230, 230), 1, cv2.LINE_AA)
                cv2.line(shown, hit, stand, (255, 160, 60), 1, cv2.LINE_AA)
                cv2.circle(shown, stand, 6, (255, 160, 60), -1, cv2.LINE_AA)
                cv2.drawMarker(shown, hit, (40, 40, 255), cv2.MARKER_CROSS, 14, 2)
            if region:
                x, y, w, h = region
                shown = shown[max(0, y - 10):y + h + 10, max(0, x - 10):x + w + 10]
            ImageWindow(self.root, shown, f"Preview: {self.window_label(hwnd)}",
                        f"{len(matches)} {g['noun']}s found.  Green box = found, blue dot = where the character "
                        f"stands, red cross = where it clicks, pink circle = Stand within around your character.")
            counts.append(f"{self.window_label(hwnd)}: {len(matches)} {g['noun']}s")
        self.set_status("Preview - " + (", ".join(counts) if counts else "no game windows."))

    # --- peli-ikkunat ------------------------------------------------------

    def watch_windows(self):
        """Tarkistaa säännöllisesti, onko peli-ikkunoita avattu tai suljettu (myös ajon aikana)."""
        try:
            current = set(find_game_windows())
            if current != set(self.game_windows):
                opened = len(current - set(self.game_windows))
                closed = len(set(self.game_windows) - current)
                self.refresh_windows()
                changes = ", ".join(c for c in (f"{opened} opened" if opened else "",
                                                f"{closed} closed" if closed else "") if c)
                self.set_status(f"Game windows updated ({changes}). Now open: {len(self.game_windows)}.")
        finally:
            self.root.after(WATCH_INTERVAL_MS, self.watch_windows)

    def info(self, hwnd):
        """(PID, onko Sandboxie) - talletetaan heti, koska suljetusta ikkunasta niitä ei enää saa."""
        if hwnd not in self.window_info:
            self.window_info[hwnd] = (window_pid(hwnd), "[#]" in window_title(hwnd))
        return self.window_info[hwnd]

    def is_sandboxed(self, hwnd):
        return self.info(hwnd)[1]

    def row_values(self, h):
        """Ikkunan rivin valinnat tallennettavaksi, sekä tunnisteet, joilla ikkuna löydetään uudelleen."""
        values = {k: self.rows[h][k].get() for k in ROW_KEYS}
        pid, sandbox = self.info(h)
        values.update(combat=self.combat_regions.get(h), map=self.map_regions.get(h),
                      gather_log=self.gather_logs.get(h), timers=self.timer_keys.get(h), pid=pid, sandbox=sandbox)
        return values

    def refresh_windows(self):
        """Päivittää ikkunapaikat. Ikkuna pitää numeronsa niin kauan kuin se on auki; uusi ikkuna saa
        ensimmäisen vapaan numeron ja sen tallennetut valinnat. Ohjelman käynnistyessä pelien ollessa
        jo auki ikkuna tunnistetaan prosessista, jolloin valinnat palaavat oikeille ikkunoille."""
        current = find_game_windows()
        for h in current:
            self.info(h)
        while len(self.slots) < len(self.saved_rows):
            self.slots.append(None)
        for i, h in enumerate(self.slots):
            if h is not None and h not in current:  # suljettu: valinnat jäävät paikalle odottamaan
                if h in self.rows:
                    self.set_saved_row(i, self.row_values(h))
                self.slots[i] = None
        new = [h for h in current if h not in self.slots]
        opened = list(new)

        def saved(i):
            return self.saved_rows[i] if i < len(self.saved_rows) else {}

        def free():
            return [i for i, h in enumerate(self.slots) if h is None]

        for h in list(new):  # 1) sama prosessi kuin tallennetulla paikalla
            pid = self.info(h)[0]
            i = next((i for i in free() if saved(i).get("pid") == pid), None)
            if i is not None:
                self.slots[i] = h
                new.remove(h)
        for h in new:  # 2) sama tyyppi (Sandboxie vai ei), 3) ensimmäinen vapaa, 4) uusi paikka
            sb = self.is_sandboxed(h)
            i = next((i for i in free() if saved(i).get("sandbox") == sb), None)
            if i is None:
                i = next(iter(free()), None)
            if i is None:
                self.slots.append(h)
            else:
                self.slots[i] = h
        self.game_windows = [h for h in self.slots if h is not None]
        self.refresh_rows()
        if self.running > 0:  # ajon aikana avattu ikkuna aloittaa paikkansa tallennetuilla valinnoilla
            for h in opened:
                self.restart_window(h)

    def set_saved_row(self, i, values):
        while len(self.saved_rows) <= i:
            self.saved_rows.append({})
        self.saved_rows[i] = values

    def window_label(self, hwnd):
        sandbox = " (Sandboxie)" if self.is_sandboxed(hwnd) else ""
        return f"Window {self.slots.index(hwnd) + 1}{sandbox}" if hwnd in self.slots else "Window"

    def refresh_rows(self):
        """Rakentaa rivin jokaiselle peli-ikkunalle. Valinnat säilyvät ikkunan mukaan.
        Toimii myös ajon aikana: käynnissä olevat työt jatkuvat, ja uuden ikkunan voi ottaa heti käyttöön."""
        current = {h: {k: row[k].get() for k in ROW_KEYS} for h, row in self.rows.items()}
        for h in current:
            current[h]["combat"] = self.combat_regions.get(h)
            current[h]["map"] = self.map_regions.get(h)
            current[h]["gather_log"] = self.gather_logs.get(h)
            current[h]["timers"] = self.timer_keys.get(h)
        for body in (self.win_body, self.gather_body):
            for w in body.winfo_children():
                w.destroy()
        self.rows = {}
        self.row_combos = []
        if not self.game_windows:
            for body in (self.win_body, self.gather_body):
                label(body, "No Ashen Empires windows are open. They appear here when you start the game.",
                      fg=MUTED, font=SMALL_FONT).grid(row=0, column=0, sticky="w")
            return
        for col, text in enumerate(("Window", "", "Mob", "Stay on target", "Macro", "When macro", "Role", "Follow",
                                   "Combat log", "Class", "Timed keys")):
            label(self.win_body, text, fg=GOLD, font=BOLD_FONT).grid(row=0, column=col, sticky="w", padx=4)
        for col, text in enumerate(("Window", "", "Gathering", "Messages", "Map")):
            label(self.gather_body, text, fg=GOLD, font=BOLD_FONT).grid(row=0, column=col, sticky="w", padx=4)
        old_regions = {"combat": self.combat_regions, "map": self.map_regions, "gather_log": self.gather_logs,
                       "timers": self.timer_keys}
        self.combat_regions, self.map_regions, self.gather_logs, self.timer_keys = {}, {}, {}, {}
        for i, h in enumerate(self.game_windows):
            slot = self.slots.index(h)
            saved = current.get(h) or (self.saved_rows[slot] if slot < len(self.saved_rows) else {})
            for kind, regions in (("combat", self.combat_regions), ("map", self.map_regions),
                                  ("gather_log", self.gather_logs), ("timers", self.timer_keys)):
                if saved.get(kind):
                    regions[h] = saved[kind]
                elif h in old_regions[kind]:
                    regions[h] = old_regions[kind][h]
            row = {"mob": tk.StringVar(value=saved.get("mob", NO_TASK)),
                   "macro": tk.StringVar(value=saved.get("macro", NO_TASK)),
                   "when": tk.StringVar(value=saved.get("when", WHEN[0])),
                   "role": tk.StringVar(value=saved.get("role", ROLES[0])),
                   "follow": tk.BooleanVar(value=bool(saved.get("follow"))),
                   "gather": tk.StringVar(value=saved.get("gather") or NO_TASK),
                   "char": tk.StringVar(value=saved.get("char") or NO_TASK),
                   "on": tk.BooleanVar(value=saved.get("on", True) is not False),   # pois: ikkunassa ei ajeta mitään
                   # Stay on target: mobia klikataan vain, kun pelissä ei ole kohdetta (ei vaihdeta kesken taistelun)
                   "stay": tk.BooleanVar(value=bool(saved.get("stay"))),
                   "status": tk.StringVar(value=self.part_text(h))}
            self.rows[h] = row
            r = 1 + 2 * i
            on_cb = checkbox(self.win_body, self.window_label(h), row["on"])
            on_cb.config(font=BOLD_FONT)
            on_cb.grid(row=r, column=0, sticky="w", padx=4)
            button(self.win_body, "Show", lambda h=h: self.show_window(h), font=BODY_FONT).grid(
                row=r, column=1, padx=4, pady=(4, 0))
            mob_cb = combobox(self.win_body, row["mob"], width=18)
            mob_cb.grid(row=r, column=2, padx=4, pady=(4, 0))
            macro_cb = combobox(self.win_body, row["macro"], width=16)
            checkbox(self.win_body, "", row["stay"]).grid(row=r, column=3, pady=(4, 0))
            macro_cb.grid(row=r, column=4, padx=4, pady=(4, 0))
            combobox(self.win_body, row["when"], WHEN, width=15).grid(row=r, column=5, padx=4, pady=(4, 0))
            combobox(self.win_body, row["role"], ROLES, width=11).grid(row=r, column=6, padx=4, pady=(4, 0))
            checkbox(self.win_body, "", row["follow"]).grid(row=r, column=7, pady=(4, 0))
            self.region_button(self.win_body, h, "combat").grid(row=r, column=8, padx=4, pady=(4, 0))
            combobox(self.win_body, row["char"], (NO_TASK,) + CLASSES, width=8).grid(row=r, column=9, padx=4,
                                                                                   pady=(4, 0))
            tbtn = button(self.win_body, "", None, font=BODY_FONT, width=9)
            tbtn.config(command=lambda h=h, b=tbtn: self.edit_timers(h, b))
            tbtn.grid(row=r, column=10, padx=4, pady=(4, 0))
            self.row_buttons[h, "timers"] = tbtn
            self.show_timers(h, tbtn)
            # width=1 + sticky="ew": teksti täyttää rivin leveyden, mutta ei kasvata ikkunaa, kun se muuttuu.
            label(self.win_body, textvariable=row["status"], fg=MUTED, font=SMALL_FONT, width=1, anchor="w").grid(
                row=r + 1, column=2, columnspan=9, sticky="ew", padx=4)
            # Sama ikkuna Gathering-välilehdellä.
            gb = self.gather_body
            on_cb = checkbox(gb, self.window_label(h), row["on"])
            on_cb.config(font=BOLD_FONT)
            on_cb.grid(row=r, column=0, sticky="w", padx=4)
            button(gb, "Show", lambda h=h: self.show_window(h), font=BODY_FONT).grid(row=r, column=1, padx=4,
                                                                                    pady=(4, 0))
            combobox(gb, row["gather"], (NO_TASK,) + tuple(GATHER), width=18).grid(row=r, column=2, padx=4,
                                                                                  pady=(4, 0))
            self.region_button(gb, h, "gather_log").grid(row=r, column=3, padx=4, pady=(4, 0))
            self.region_button(gb, h, "map").grid(row=r, column=4, padx=4, pady=(4, 0))
            label(gb, textvariable=row["status"], fg=MUTED, font=SMALL_FONT, width=1, anchor="w").grid(
                row=r + 1, column=2, columnspan=4, sticky="ew", padx=4)
            self.row_combos.append((mob_cb, row["mob"], macro_cb, row["macro"]))
            # Follow rastitettu, mutta leaderin nimeä ei vielä ole: kysytään se heti.
            row["follow"].trace_add("write", lambda *_, h=h: self.on_follow_ticked(h))
            # Luokan valinta asettaa ajastetut näppäimet ennen kuin ajossa oleva ikkuna käynnistetään uudelleen.
            row["char"].trace_add("write", lambda *_, h=h: self.on_class_chosen(h))
            for key in ROW_KEYS:
                row[key].trace_add("write", lambda *_, h=h, k=key: self.on_row_change(h, k))
        self.gather_body.grid_columnconfigure(5, weight=1)
        self.refresh_choices()

    def refresh_choices(self):
        mobs = [NO_TASK, ALL_MOBS] + self.mobs
        macros = [NO_TASK] + self.macro_names
        for mob_cb, mob_var, macro_cb, macro_var in self.row_combos:
            mob_cb["values"] = mobs
            macro_cb["values"] = macros
            if mob_var.get() not in mobs:
                mob_var.set(NO_TASK)
            if macro_var.get() not in macros:
                macro_var.set(NO_TASK)

    def row_settings(self):
        """Valinnat ikkunapaikoittain. Suljetun ikkunan paikka säilyttää viimeisimmät valinnat."""
        for i, h in enumerate(self.slots):
            if h in self.rows:
                self.set_saved_row(i, self.row_values(h))
        return self.saved_rows

    def regions(self, kind):
        return {"combat": self.combat_regions, "map": self.map_regions, "gather_log": self.gather_logs}[kind]

    def region_button(self, parent, hwnd, kind):
        btn = button(parent, "", None, font=BODY_FONT, width=9)
        btn.config(command=lambda: self.region_menu(hwnd, btn, kind))
        self.row_buttons[hwnd, kind] = btn
        self.show_region(hwnd, btn, kind)
        return btn

    def show_region(self, hwnd, btn, kind):
        self.set_row_button(hwnd, btn, kind, "✓ Selected" if self.regions(kind).get(hwnd) else "Select")

    def set_row_button(self, hwnd, btn, kind, text):
        """Ikkunalista on voitu piirtää uudelleen dialogin ollessa auki (peli-ikkuna avattiin tai suljettiin),
        jolloin btn on jo poistettu. Siksi teksti asetetaan rivin nykyiseen nappiin, jos sellainen on."""
        btn = self.row_buttons.get((hwnd, kind)) or btn
        if btn.winfo_exists():
            btn.config(text=text)

    def region_menu(self, hwnd, btn, kind):
        """COMBAT-lokin, keräilyviestien tai kartan rajaus ikkunalle."""
        name = self.window_label(hwnd)
        title, hint, done_text = {
            "combat": ("Combat log", "select the text area of the COMBAT panel", "combat log selected"),
            "gather_log": ("Messages", "select the chat panel where \"Where would you like to mine?\" or "
                           "\"...to chop?\" appears (without its title)", "messages panel selected"),
            "map": ("Map", "select the inside of the Map panel (without its title and edges)", "map selected"),
        }[kind]

        def crop():
            img = self.grab(hwnd)
            if img is None:
                return

            def done(region):
                self.regions(kind)[hwnd] = list(region)
                self.show_region(hwnd, btn, kind)
                self.save_settings()
                self.set_status(f"{name}: {done_text}.")
                self.on_row_change(hwnd, kind)
            ImageWindow(self.root, img, title, f"{name}: {hint}.  (Esc cancels)", done)

        if not self.regions(kind).get(hwnd):
            crop()
            return

        def clear():
            self.regions(kind).pop(hwnd, None)
            self.show_region(hwnd, btn, kind)
            self.save_settings()
            self.on_row_change(hwnd, kind)

        menu = tk.Menu(self.root, tearoff=0, bg=FIELD, fg=TEXT, activebackground=BUTTON_HOVER,
                       activeforeground=GOLD, font=BODY_FONT)
        menu.add_command(label="Select again", command=crop)
        menu.add_command(label="Remove selection", command=clear)
        menu.tk_popup(*self.root.winfo_pointerxy())

    def show_timers(self, hwnd, btn):
        n = len(self.timer_keys.get(hwnd) or [])
        self.set_row_button(hwnd, btn, "timers", f"✓ {n} key{'s' if n > 1 else ''}" if n else "Set")

    def edit_timers(self, hwnd, btn):
        """Ikkunan ajastetut pikanäppäimet: näppäin, kuinka usein (s) ja minkä HP- tai staminarajan alla se painetaan."""
        name = self.window_label(hwnd)
        win = tk.Toplevel(self.root, bg=PANEL, padx=14, pady=10)
        win.title(f"Timed keys - {name}")
        win.transient(self.root)
        win.resizable(False, False)
        rows = []  # [{"key": {"vk", "name"} tai None, "every": StringVar, "hp": StringVar, "stamina": StringVar,
                   #   "click": BooleanVar, "no_target": BooleanVar, "btn": Button}]
        char = self.rows[hwnd]["char"].get() if hwnd in self.rows else NO_TASK
        mage = char != "Warrior"   # soturilla ei riimuja eikä loitsuja

        label(win, f"{name}: keys pressed automatically, e.g. heal or totems on the hotbar.",
              fg=GOLD, font=BOLD_FONT).pack(anchor="w")
        label(win, "HP and Stamina below empty: pressed when you press START, and then every N seconds.\n"
                   "HP below filled in (for example 90 for a healing potion or boat repair): pressed only when HP "
                   "is under that,\nand at most every N seconds. Stamina below: pressed as soon as stamina falls "
                   "under it, and every N seconds while it stays under.\n"
                   "Click character: after the key, your character is clicked (for bandages: HP below 50, every 12).\n"
                   "Only when no target: pressed only when no mob is targeted (red corners), e.g. the auto target key.\n"
                   + ("Rune slot (mages): 1-4 = top row of the rune panel, 5-8 = bottom row. The key (e.g. Ctrl+F1) is "
                      "pressed when that\nslot has fewer runes than Runes below (default 2) or is empty, and every N "
                      "seconds until it is filled. The rune panel must be open.\n"
                      "Spell key (below the keys): your attack spell's hotkey. It is pressed right after every other "
                      "key here (rune refills\nand potions drop the spell), and every 2 s whenever the cursor isn't the "
                      "spell crosshair and HP isn't under the healing limit.\nWhile a mob is targeted, the spell key is "
                      "pressed and the mob clicked about every 0.4 s (spell spam).\n"
                      "Healing spell: its hotkey is pressed and your character clicked when HP is under the limit, then "
                      "the attack spell is selected again.\n" if mage else "")
                   + "If several limits are filled in, the key is pressed when any one is low.",
              fg=MUTED, font=SMALL_FONT, justify="left").pack(anchor="w")
        bar_text = tk.StringVar()
        label(win, textvariable=bar_text, fg=GOLD, font=SMALL_FONT, justify="left").pack(
            anchor="w", pady=(2, 6))
        reader = engine.BarReader(hwnd, (*engine.BAR_NAMES, "runes", "spell") if mage else engine.BAR_NAMES)

        def show_bars():
            if not win.winfo_exists():
                return
            now = reader.read() if user32.IsWindow(hwnd) else {}
            hp, stamina, runes, spell = now.get("hp"), now.get("stamina"), now.get("runes"), now.get("spell")
            bar_text.set("HP of this window now: "
                         + (f"{hp:.0f}%" if hp is not None else "not found - the heart and its red bar must be visible")
                         + "\nStamina of this window now: "
                         + (f"{stamina:.0f}%" if stamina is not None else "no bar (the purple bar shows only on land)")
                         + ("" if not mage else "\nRunes of this window now: "
                         + ("  ".join(f"{i}: {'?' if v is None else v}" for i, v in enumerate(runes, 1)) if runes
                            else "rune panel not found (open it on a mage)")
                         + "\nCursor of this window now: "
                         + {True: "spell selected (crosshair)", False: "no spell (green arrow)"}.get(
                             spell, "not seen (move the mouse over the game window)")))
            win.after(1000, show_bars)
        show_bars()
        body = tk.Frame(win, bg=PANEL)
        body.pack(fill="x")

        def capture(item):
            item["btn"].config(text="press a key")

            def got(e):
                if e.keysym in MODIFIER_KEYSYMS:   # odotetaan varsinaista näppäintä (esim. Ctrl+F1)
                    return
                win.unbind("<Key>")
                mods = [m for m, bit in MODIFIER_STATE.items() if e.state & bit]
                item["key"] = {"vk": e.keycode, "name": "+".join([*mods, e.keysym])}
                if mods:
                    item["key"]["mods"] = mods
                item["btn"].config(text=item["key"]["name"])
            win.bind("<Key>", got)
            win.focus_set()

        # Ikkunan loitsunäppäin (aktiivisen loitsun valinta): painetaan muiden näppäinten jälkeen ja aina, kun
        # tähtäintä ei näy (engine.with_spell_key). Ei näy omana rivinään.
        after = {"key": engine.spell_key_of(self.timer_keys.get(hwnd) or []), "btn": None}

        def remove(item):
            rows.remove(item)
            draw()

        def draw():
            for w in body.winfo_children():
                w.destroy()
            if rows:
                label(body, "Key", fg=GOLD, font=BOLD_FONT).grid(row=0, column=0, sticky="w", padx=4)
                label(body, "Every (s)", fg=GOLD, font=BOLD_FONT).grid(row=0, column=1, sticky="w", padx=4)
                label(body, "HP below (%)", fg=GOLD, font=BOLD_FONT).grid(row=0, column=2, sticky="w", padx=4)
                label(body, "Stamina below (%)", fg=GOLD, font=BOLD_FONT).grid(row=0, column=3, sticky="w", padx=4)
                label(body, "Click character", fg=GOLD, font=BOLD_FONT).grid(row=0, column=4, sticky="w", padx=4)
                label(body, "Only when no target", fg=GOLD, font=BOLD_FONT).grid(row=0, column=5, sticky="w", padx=4)
                if mage:
                    label(body, "Rune slot", fg=GOLD, font=BOLD_FONT).grid(row=0, column=6, sticky="w", padx=4)
                    label(body, "Runes below", fg=GOLD, font=BOLD_FONT).grid(row=0, column=7, sticky="w", padx=4)
            else:
                label(body, "No timed keys yet. Click + Key.", fg=MUTED).grid(row=0, column=0, sticky="w")
            for i, item in enumerate(rows, start=1):
                b = button(body, item["key"]["name"] if item["key"] else "click, then press a key", None,
                           font=BODY_FONT, width=18)
                b.config(command=lambda it=item: capture(it))
                b.grid(row=i, column=0, padx=4, pady=2, sticky="w")
                item["btn"] = b
                entry(body, item["every"]).grid(row=i, column=1, padx=4, pady=2, sticky="w")
                entry(body, item["hp"]).grid(row=i, column=2, padx=4, pady=2, sticky="w")
                entry(body, item["stamina"]).grid(row=i, column=3, padx=4, pady=2, sticky="w")
                checkbox(body, "", item["click"]).grid(row=i, column=4, padx=4, pady=2)
                checkbox(body, "", item["no_target"]).grid(row=i, column=5, padx=4, pady=2)
                if mage:
                    entry(body, item["rune"], width=6).grid(row=i, column=6, padx=4, pady=2, sticky="w")
                    entry(body, item["rune_below"], width=6).grid(row=i, column=7, padx=4, pady=2, sticky="w")
                button(body, "Remove", lambda it=item: remove(it), font=BODY_FONT).grid(
                    row=i, column=8 if mage else 6, padx=4, pady=2)

        def add(key=None, every=30, hp=None, stamina=None, click=False, no_target=False, rune=None, rune_below=None):
            rows.append({"key": key, "every": tk.StringVar(value=f"{every:g}" if isinstance(every, float)
                                                           else str(every)),
                         "hp": tk.StringVar(value=f"{hp:g}" if hp else ""),
                         "stamina": tk.StringVar(value=f"{stamina:g}" if stamina else ""),
                         "click": tk.BooleanVar(value=bool(click)),
                         "no_target": tk.BooleanVar(value=bool(no_target)),
                         "rune": tk.StringVar(value=str(rune) if rune else ""),
                         "rune_below": tk.StringVar(value=f"{rune_below:g}" if rune_below else ""), "btn": None})

        def add_new():
            add()
            draw()
            capture(rows[-1])

        saved = engine.with_spell_key(self.timer_keys.get(hwnd) or [], None)   # ilman loitsunäppäimen riviä
        old_heal = next((t for t in saved if t.get("heal_spell")), None)
        heal = {"key": {k: old_heal[k] for k in ("vk", "name", "mods") if k in old_heal} if old_heal else None,
                "btn": None, "hp": tk.StringVar(value=f"{old_heal['hp']:g}" if old_heal else "60"),
                "every": tk.StringVar(value=f"{old_heal.get('every', 3):g}" if old_heal else "3")}
        for t in saved:
            if t.get("heal_spell"):
                continue
            key = {k: t[k] for k in ("vk", "name", "mods") if k in t}
            add(key, t.get("every", 30), t.get("hp"), t.get("stamina"), t.get("click_self"), t.get("no_target"),
                t.get("rune"), t.get("rune_below"))
        draw()

        def collect():
            timers = []
            for item in rows:
                every = engine.to_float(item["every"].get(), 0)
                if item["key"] and every > 0:
                    timer = {**item["key"], "every": max(engine.TIMER_MIN_EVERY, every)}
                    if item["click"].get():
                        timer["click_self"] = True
                    if item["no_target"].get():
                        timer["no_target"] = True
                    slot = int(engine.to_float(item["rune"].get(), 0))
                    if 1 <= slot <= 8:
                        timer["rune"] = slot
                        below = engine.to_float(item["rune_below"].get(), 0)
                        timer["rune_below"] = below if below > 0 else engine.RUNE_BELOW
                    for bar in engine.BAR_NAMES:
                        limit = engine.to_float(item[bar].get().replace("%", "").strip(), 0)
                        if limit > 0:
                            timer[bar] = min(100.0, limit)
                    timers.append(timer)
            hp = engine.to_float(heal["hp"].get().replace("%", "").strip(), 0)
            if mage and heal["key"] and hp > 0:
                every = max(engine.TIMER_MIN_EVERY, engine.to_float(heal["every"].get(), 3) or 3)
                timers.append({**heal["key"], "every": every, "hp": min(100.0, hp), "click_self": True,
                               "heal_spell": True})
            return engine.with_spell_key(timers, after["key"] if mage else None)

        def save():
            timers = collect()
            if timers:
                self.timer_keys[hwnd] = timers
            else:
                self.timer_keys.pop(hwnd, None)
            self.show_timers(hwnd, btn)
            self.save_settings()
            win.destroy()
            self.set_status(f"{name}: {len(timers)} timed key{'s' if len(timers) != 1 else ''} saved.")
            self.on_row_change(hwnd, "timers")

        def save_default():
            name = self.rows[hwnd]["char"].get() if hwnd in self.rows else NO_TASK
            if name not in CLASSES:
                return
            timers = collect()
            self.settings["class_keys"] = {**(self.settings.get("class_keys") or {}), name: timers}
            self.save_settings()
            self.set_status(f"{len(timers)} keys saved as the {name} default. Choosing {name} as the Class "
                            f"of a window now gives these keys.")

        def clear_after():
            after["key"] = None
            after["btn"].config(text="none")

        spell = tk.Frame(win, bg=PANEL)
        if mage:
            spell.pack(fill="x", pady=(8, 0))
        label(spell, "Spell key (mages):", font=BODY_FONT).pack(side="left")
        after["btn"] = button(spell, after["key"]["name"] if after["key"] else "none", None, font=BODY_FONT, width=14)
        after["btn"].config(command=lambda: capture(after))
        after["btn"].pack(side="left", padx=8)
        button(spell, "Clear", clear_after, font=BODY_FONT).pack(side="left")
        label(spell, "attack spell: pressed after every key above and when the cursor isn't the crosshair; "
                     "spammed on your target while it's alive", fg=MUTED, font=SMALL_FONT).pack(side="left", padx=8)

        def clear_heal():
            heal["key"] = None
            heal["btn"].config(text="none")

        healing = tk.Frame(win, bg=PANEL)
        if mage:
            healing.pack(fill="x", pady=(6, 0))
        label(healing, "Healing spell:", font=BODY_FONT).pack(side="left")
        heal["btn"] = button(healing, heal["key"]["name"] if heal["key"] else "none", None, font=BODY_FONT, width=14)
        heal["btn"].config(command=lambda: capture(heal))
        heal["btn"].pack(side="left", padx=8)
        button(healing, "Clear", clear_heal, font=BODY_FONT).pack(side="left")
        label(healing, "when HP below (%)", font=BODY_FONT).pack(side="left", padx=(12, 4))
        entry(healing, heal["hp"], width=5).pack(side="left")
        label(healing, "every (s)", font=BODY_FONT).pack(side="left", padx=(12, 4))
        entry(healing, heal["every"], width=5).pack(side="left")
        label(healing, "cast on your character", fg=MUTED, font=SMALL_FONT).pack(side="left", padx=8)

        bar = tk.Frame(win, bg=PANEL)
        bar.pack(fill="x", pady=(8, 0))
        button(bar, "+ Key", add_new, font=BODY_FONT).pack(side="left")
        if char in CLASSES:
            button(bar, f"Save as {char} default", save_default, font=BODY_FONT).pack(side="left", padx=8)
        button(bar, "Save", save, primary=True).pack(side="right")
        win.protocol("WM_DELETE_WINDOW", save)

    @staticmethod
    def show_window(hwnd):
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)

    def ask_window(self, callback):
        """Kysyy valikolla, mistä peli-ikkunasta kuva otetaan, jos ikkunoita on useampi."""
        wins = [h for h in self.game_windows if user32.IsWindow(h)]
        if not wins:
            self.set_status("No Ashen Empires window found. Start the game first.")
        elif len(wins) == 1:
            callback(wins[0])
        else:
            menu = tk.Menu(self.root, tearoff=0, bg=FIELD, fg=TEXT, activebackground=BUTTON_HOVER,
                           activeforeground=GOLD, font=BODY_FONT)
            for h in wins:
                menu.add_command(label=self.window_label(h), command=lambda h=h: callback(h))
            menu.tk_popup(*self.root.winfo_pointerxy())

    def grab(self, hwnd):
        img = vision.capture(hwnd) if user32.IsWindow(hwnd) else None
        if img is None:
            self.set_status("Couldn't get a picture of the game window. Is it minimized or closed?")
        return img

    # --- mobit -------------------------------------------------------------

    def refresh_mobs(self):
        keep = self.selected_mob()
        self.mob_list.delete(0, "end")
        self.mob_lines = []
        for name in self.mobs:
            ts = [t for t in self.targets if t.name == name]
            n_names = sum(1 for t in ts if t.key_color)
            n_images = len(ts) - n_names
            info = f"name {'✓' if n_names else '–'}, images {n_images}"
            self.mob_list.insert("end", f"☠ {name}    ({info})")
            self.mob_lines.append((name, None))
            for t in ts:
                kind = "name" if t.key_color else "image"
                extra = ""
                if t.key_color:
                    extra = (f"   click {t.click_offset[1]:+d} px from name" if t.click_offset
                             else "   click: default")
                self.mob_list.insert("end", f"        └ {kind}  {t.image.shape[1]}×{t.image.shape[0]}{extra}")
                self.mob_list.itemconfig("end", fg=MUTED)
                self.mob_lines.append((name, t))
        if keep in self.mobs:
            self.select_mob(keep)
        self.refresh_choices()

    def selected_mob(self):
        sel = self.mob_list.curselection() if hasattr(self, "mob_list") else ()
        return self.mob_lines[sel[0]][0] if sel and sel[0] < len(self.mob_lines) else None

    def select_mob(self, name):
        for i, (n, t) in enumerate(self.mob_lines):
            if n == name and t is None:
                self.mob_list.selection_clear(0, "end")
                self.mob_list.selection_set(i)
                self.mob_list.see(i)
                return

    def add_mob(self):
        name = simpledialog.askstring("New mob", "Mob name (e.g. Scary Spider):", parent=self.root)
        if not name or not name.strip():
            return None
        name = name.strip()
        if any(name in names for names in self.gather_names.values()):
            messagebox.showwarning("New mob", f"'{name}' is a rock or tree type on the Gathering tab. "
                                   "Choose another name.", parent=self.root)
            return None
        if name not in self.mobs:
            self.mobs.append(name)
            self.save_settings()
        self.refresh_mobs()
        self.select_mob(name)
        self.set_status(f"Mob '{name}' created. Add its name (+ Name) and/or images (+ Image).")
        return name

    def add_template(self, text):
        mob = self.selected_mob() or self.add_mob()
        if mob:
            self.ask_window(lambda h: self.crop_template(h, mob, text))

    def crop_template(self, hwnd, mob, text, hint=None):
        img = self.grab(hwnd)
        if img is None:
            return

        def on_select(rect):
            x, y, w, h = rect
            target = vision.Target.from_crop(mob, img[y:y + h, x:x + w], text_mode=text)
            if text and not target.key_color:
                messagebox.showwarning("Name", "No name color found in the selection.\n"
                                               "Select only the name text (e.g. the red 'Scary Spider').")
                return
            stem = re.sub(r"[^\w-]+", "_", f"{mob}_{'name' if text else 'image'}")
            path, n = TARGETS_DIR / f"{stem}.png", 2
            while path.exists():
                path, n = TARGETS_DIR / f"{stem}_{n}.png", n + 1
            try:
                TARGETS_DIR.mkdir(exist_ok=True)
                vision.save_png(path, target.image)
            except OSError as e:
                self.save_failed(f"the picture of '{mob}'", e)
                return
            target.file = path.name
            # Saman kivi- tai puutyypin aiempi seisontakohta koskee myös uutta kuvaa.
            target.click_offset = next((t.click_offset for t in self.targets if t.name == mob and not t.key_color
                                        and t.click_offset), None) if not text else None
            self.targets.append(target)
            self.save_settings()
            self.refresh_lists(mob)
            self.set_status(f"{'Name' if text else 'Picture'} added to '{mob}'.")
            if text:  # heti perään: mihin kohtaan mobia klikataan nimeen nähden
                found = vision.find_matches(img, [target], 0.9)
                if found:
                    near = min(found, key=lambda m: abs(m.center[0] - (x + w / 2)) + abs(m.center[1] - (y + h / 2)))
                    self.ask_click_point(img, mob, near)

        hint = hint or ((f"Select the name text of '{mob}'." if text else
                         f"Select the body or ship of '{mob}' tightly, without names or markers.") + "  (Esc cancels)")
        ImageWindow(self.root, img, "Add name" if text else "Add image", hint, on_select)

    def ask_click_point(self, img, mob, name_match):
        """Näyttää kuvan, jossa mobin nimi on merkitty, ja kysyy, mihin kohtaan mobia klikataan."""
        m = name_match
        shown = img.copy()
        cv2.rectangle(shown, (m.x - 2, m.y - 2), (m.x + m.w + 2, m.y + m.h + 2), (65, 164, 217), 2)

        def done(point):
            offset = (point[0] - m.center[0], point[1] - (m.y + m.h))
            for t in self.targets:
                if t.name == mob and t.key_color:
                    t.click_offset = offset
            self.save_settings()
            self.refresh_mobs()
            self.select_mob(mob)
            self.set_status(f"Click point of '{mob}' saved ({offset[1]} px below the name).")

        default = engine.to_float(self.settings.get("click_offset"), 25)
        ImageWindow(self.root, shown, "Click point",
                    f"Click the body of '{mob}': the program clicks that spot when it finds the name.  "
                    f"(Esc = default, {default:.0f} px below the name)", on_point=done)

    def set_click_point(self):
        """Asettaa valitun mobin klikkauskohdan peli-ikkunasta, jossa mobin nimi näkyy."""
        mob = self.selected_mob()
        names = [t for t in self.targets if t.name == mob and t.key_color]
        if not names:
            self.set_status("Select a mob that has a name (+ Name) added. Rocks and trees: Gathering tab.")
            return

        def pick(hwnd):
            img = self.grab(hwnd)
            if img is None:
                return
            found = vision.find_matches(img, names, float(self.settings["threshold"]), self.settings.get("region"))
            if not found:
                self.set_status(f"The name of '{mob}' wasn't found on screen. Try again when the mob is visible in the game.")
                return
            self.ask_click_point(img, mob, max(found, key=lambda m: m.score))
        self.ask_window(pick)

    def set_stand_point(self, mob, images):
        """Kuvakohteelle (puu, kivi) kohta, jonne hahmo kävelee, esim. puun rungon alaosa lehvästön alla.
        Tallennetaan siirtymänä kuvan keskikohdasta; klikkaus osuu edelleen kuvan keskelle."""
        def pick(hwnd):
            img = self.grab(hwnd)
            if img is None:
                return
            found = vision.find_matches(img, images, float(self.settings["threshold"]), self.settings.get("region"))
            if not found:
                self.set_status(f"No picture of '{mob}' was found on screen. Try again when one is in view "
                                "(check with Preview).")
                return
            m = max(found, key=lambda m: m.score)
            shown = img.copy()
            cv2.rectangle(shown, (m.x - 2, m.y - 2), (m.x + m.w + 2, m.y + m.h + 2), (65, 164, 217), 2)

            def done(point):
                offset = (point[0] - m.center[0], point[1] - m.center[1])
                for t in images:
                    t.click_offset = offset
                self.save_settings()
                self.refresh_lists(mob)
                self.set_status(f"Stand point of '{mob}' saved ({offset[1]} px below the middle of the picture).")

            ImageWindow(self.root, shown, "Stand point",
                        f"Click where your character should stand to use '{mob}' - for a tree, the bottom of "
                        "its trunk. The program still clicks the middle of the picture.  (Esc cancels)",
                        on_point=done)
        self.ask_window(pick)

    def delete_mob_item(self):
        sel = self.mob_list.curselection()
        if not sel:
            self.set_status("First select a mob, or one of its names or images, in the list.")
            return
        name, target = self.mob_lines[sel[0]]
        if target is not None:
            kind = "name" if target.key_color else "image"
            if not messagebox.askyesno("Delete", f"Delete this {kind} of '{name}'?"):
                return
            remove = [target]
        else:
            if not messagebox.askyesno("Delete", f"Delete mob '{name}' and all its names and images?"):
                return
            remove = [t for t in self.targets if t.name == name]
            self.mobs.remove(name)
        for t in remove:
            self.targets.remove(t)
            if t.file:
                (TARGETS_DIR / t.file).unlink(missing_ok=True)
        self.save_settings()
        self.refresh_mobs()

    def mob_targets(self, mob):
        if mob == ALL_MOBS:  # kivet ja puut eivät ole mobeja
            return [t for t in self.targets if t.name in self.mobs]
        return [t for t in self.targets if t.name == mob]

    def preview(self):
        """Näyttää jokaisesta peli-ikkunasta, mitä valittu mobi (tai kaikki mobit) -haku löytää."""
        mob = self.selected_mob()
        targets = self.mob_targets(mob or ALL_MOBS)
        if not targets:
            self.set_status("This mob has no name or images yet. Add them with + Name / + Image.")
            return
        cfg = hunt_config(self.settings)
        counts = []
        for hwnd in self.game_windows:
            img = vision.capture(hwnd)
            if img is None:
                counts.append(f"{self.window_label(hwnd)}: no picture")
                continue
            matches = without_own(vision.find_matches(img, targets, cfg["threshold"], cfg["region"]),
                                  region_center(img.shape, cfg["region"]), cfg["ignore_radius"])
            chosen = choose_target(matches, img.shape, cfg["region"])
            point = click_point(chosen, cfg["offset"], search_bounds(img.shape, cfg["region"])) if chosen else None
            shown = vision.draw_matches(img, matches, cfg["region"], chosen, point)
            if cfg["region"]:
                x, y, w, h = cfg["region"]
                shown = shown[max(0, y - 10):y + h + 10, max(0, x - 10):x + w + 10]
            ImageWindow(self.root, shown, f"Preview: {self.window_label(hwnd)}",
                        f"{len(matches)} matches.  Green = match, yellow = chosen, cross = click point.")
            counts.append(f"{self.window_label(hwnd)}: {len(matches)} matches")
        self.set_status("Preview - " + (", ".join(counts) if counts else "no game windows."))

    # --- makrot ------------------------------------------------------------

    def refresh_macros(self):
        self.macro_names = list_json(MACROS_DIR)
        self.macro_list.delete(0, "end")
        for name in self.macro_names:
            self.macro_list.insert("end", f"» {name}")
        self.refresh_choices()

    def delete_macro(self):
        sel = self.macro_list.curselection()
        if not sel:
            self.set_status("First select the macro to delete.")
            return
        name = self.macro_names[sel[0]]
        if messagebox.askyesno("Delete", f"Delete macro '{name}'?"):
            (MACROS_DIR / f"{name}.json").unlink(missing_ok=True)
            self.refresh_macros()

    def toggle_record(self):
        if self.recording:
            self.stop_record()
        elif self.running > 0:
            self.set_status("First stop the running windows (Ctrl+F10).")
        elif not self.game_windows:
            self.set_status("No Ashen Empires window found. Start the game first.")
        else:
            with self.lock:
                self.rec_events, self.rec_hwnd, self.rec_last, self.rec_down = [], None, None, set()
                self.rec_buttons = set()
                self.recording = True
            self.rec_btn.config(text="■ Stop (Ctrl+F9)")
            self.set_status("Recording... do your actions in a game window. Ctrl+F9 stops.")

    def stop_record(self):
        with self.lock:
            self.recording = False
            events = self.rec_events
            # Poistetaan lopusta painallukset, joita ei ehditty vapauttaa (esim. pikanäppäimen Ctrl).
            while events and events[-1]["type"] == "key" and events[-1]["down"] and events[-1]["vk"] in self.rec_down:
                self.rec_down.discard(events.pop()["vk"])
        self.rec_btn.config(text="● Record (Ctrl+F9)")
        if not events:
            self.set_status("The recording was empty. Do your actions in a game window while recording.")
            return
        length = sum(ev["t"] for ev in events)
        # Nostetaan sovellus hetkeksi päällimmäiseksi, jotta nimikysely ei jää pelin alle.
        self.root.attributes("-topmost", True)
        name = simpledialog.askstring("Save macro", f"Macro name ({len(events)} events, {length:.1f} s):",
                                      initialvalue=f"macro {len(self.macro_names) + 1}", parent=self.root)
        self.root.attributes("-topmost", False)
        if not name or not safe_name(name):
            self.set_status("Recording discarded.")
            return
        try:
            MACROS_DIR.mkdir(exist_ok=True)
            (MACROS_DIR / f"{safe_name(name)}.json").write_text(json.dumps({"version": 1, "events": events}),
                                                                encoding="utf-8")
        except OSError as e:
            self.save_failed(f"macro '{safe_name(name)}'", e)
            return
        self.refresh_macros()
        self.set_status(f"Macro '{safe_name(name)}' saved. Choose it on a game window's row.")

    def add_event(self, ev):
        now = time.perf_counter()
        with self.lock:
            if not self.recording:
                return
            ev["t"] = 0.0 if self.rec_last is None else round(now - self.rec_last, 4)
            self.rec_last = now
            self.rec_events.append(ev)

    def active_game_window(self):
        hwnd = user32.GetAncestor(user32.GetForegroundWindow(), GA_ROOT)
        return hwnd if hwnd in self.game_windows else None

    def client_point(self, x, y):
        """Piste nauhoitettavan peli-ikkunan koordinaateissa (ensimmäinen ikkuna, jossa painellaan)."""
        hwnd = self.rec_hwnd or self.active_game_window()
        if not hwnd:
            return None
        cx, cy = screen_to_client(hwnd, int(x), int(y))
        if not inside_client(hwnd, cx, cy):
            return None
        self.rec_hwnd = hwnd
        return cx, cy

    def on_move(self, x, y):
        # Liikkeet tallennetaan vain raahattaessa; muuten ne vain heiluttaisivat pelin kursoria toistossa.
        if self.recording and self.rec_buttons:
            p = self.client_point(x, y)
            if p:
                self.add_event({"type": "move", "x": p[0], "y": p[1]})

    def manual_input(self, kind, value, down, x=None, y=None):
        """Pelaajan oma syöte aktiiviseen peli-ikkunaan: liikenäppäin tai klikkaus pelinäkymässä keskeyttää
        ikkunan työt, kunnes pelaaja on lopettanut (engine.manual)."""
        hwnd = self.active_game_window()
        if not hwnd:
            return
        if kind == "key":
            engine.move_keys.key(hwnd, value, down)  # seuraajat kopioivat tämän ikkunan liikkeen
            if value in {k["vk"] for k in self.settings["follow_keys"].values()}:
                engine.manual.key(hwnd, value, down)
            return
        cx, cy = screen_to_client(hwnd, int(x), int(y))
        x0, y0, x1, y1 = search_bounds((10 ** 5, 10 ** 5), self.settings.get("region"))
        if inside_client(hwnd, cx, cy) and x0 <= cx < x1 and y0 <= cy < y1:
            engine.manual.key(hwnd, "mouse", down)
        elif not down:
            engine.manual.key(hwnd, "mouse", False)

    def on_click(self, x, y, button_, pressed):
        if button_ == mouse.Button.left:
            self.manual_input("mouse", None, pressed, x, y)
        if self.recording:
            p = self.client_point(x, y)
            if p:
                if pressed:
                    self.rec_buttons.add(button_.name)
                else:
                    self.rec_buttons.discard(button_.name)
                self.add_event({"type": "click", "x": p[0], "y": p[1], "button": button_.name, "down": pressed})

    def on_scroll(self, x, y, dx, dy):
        if self.recording:
            p = self.client_point(x, y)
            if p:
                self.add_event({"type": "scroll", "x": p[0], "y": p[1], "dy": dy})

    def on_press(self, key):
        if key in CTRL_KEYS:
            self.ctrl_down = True
        if self.ctrl_down and key in (HOTKEY_RECORD, HOTKEY_RUN):
            self.root.after(0, self.toggle_record if key == HOTKEY_RECORD else self.toggle_run)
            return
        vk = key_to_vk(key)
        if vk:
            self.manual_input("key", vk, True)
        # Näppäimet nauhoitetaan vain, kun peli on aktiivinen (ei esim. muuhun ohjelmaan kirjoitettaessa).
        if self.recording and (self.rec_hwnd or self.active_game_window()):
            vk = key_to_vk(key)
            if vk:
                self.rec_down.add(vk)
                self.add_event({"type": "key", "vk": vk, "down": True})

    def on_release(self, key):
        if key in CTRL_KEYS:
            self.ctrl_down = False
        vk = key_to_vk(key)
        if vk:
            self.manual_input("key", vk, False)
        if self.recording:
            vk = key_to_vk(key)
            if vk and vk in self.rec_down:  # vain nauhoitettujen painallusten vapautukset
                self.rec_down.discard(vk)
                self.add_event({"type": "key", "vk": vk, "down": False})

    # --- käynnistys --------------------------------------------------------

    def window_spec(self, h):
        """Ikkunan rivin valinnat ajettaviksi töiksi. Palauttaa (töiden tiedot tai None, virheviesti tai None)."""
        row = self.rows.get(h)
        if not row or not user32.IsWindow(h):
            return None, None
        if not row["on"].get():   # ikkuna otettu pois päältä rivin rastista
            return None, None
        mob, macro, when, role = (row[k].get() for k in ("mob", "macro", "when", "role"))
        label_ = self.window_label(h)
        events = None
        if macro != NO_TASK:
            events = load_macro(macro)
            if not events:
                return None, f"{label_}: couldn't load macro '{macro}'."
        targets = None
        gather = GATHER.get(row["gather"].get())
        mining = gather is not None
        if gather:
            g, title = gather, gather["title"]
            if mob != NO_TASK:
                return None, (f"{label_}: choose either a mob (Control tab) or {title.lower()} (Gathering tab), "
                              "not both.")
            if macro != NO_TASK:
                return None, (f"{label_}: set Macro to — while {title.lower()}. A macro's keys and clicks get in "
                              "the way - use Timed keys for heals.")
            if row["follow"].get():
                return None, f"{label_}: {title} and Follow can't be used together, both use the movement keys."
            if not self.gather_logs.get(h) or not self.map_regions.get(h):
                return None, f"{label_}: select Messages and Map on the Gathering tab."
            if not self.settings.get(g["key"]):
                return None, f"Set the {g['tool']} key on the Gathering tab ({title})."
            if not self.gather_targets(g):
                return None, f"Add pictures of the {g['noun']} on the Gathering tab ({title} > + Picture)."
            if self.load_mining_map(g) is None:
                return None, f"Select the {title.lower()} area on the map: Gathering tab ({title})."
        elif mob != NO_TASK:
            targets = self.mob_targets(mob)
            if not targets:
                return None, f"{label_}: mob '{mob}' has no name or images."
        if events and when == WHEN[1] and not targets:
            return None, f"{label_}: choose a mob when the macro runs '{WHEN[1]}'."
        if events and when == WHEN[2] and not self.combat_regions.get(h):
            return None, f"{label_}: select the Combat log to use '{WHEN[2]}'."
        follow = row["follow"].get()
        shape = None
        if follow:
            shape = self.load_leader_name()
            if shape is None:
                return None, "Select the leader's name first: untick and tick Follow, or ⚙ Settings > Following."
        spec = {"loop": events if when == WHEN[0] else None, "trigger": events if when == WHEN[1] else None,
                "attacked": events if when == WHEN[2] else None, "targets": targets, "role": role,
                "shape": shape, "mining": mining, "gather": gather, "timers": self.timer_keys.get(h) or []}
        if not (spec["loop"] or targets or spec["attacked"] or follow or mining or spec["timers"]):
            return None, None
        return spec, None

    def current_leader(self):
        """Ensimmäinen ikkuna, jonka rooli on Leader ja jolle on valittu mobi."""
        return next((h for h in self.game_windows if h in self.rows and self.rows[h]["role"].get() == ROLES[1]
                     and self.rows[h]["mob"].get() != NO_TASK and self.rows[h]["on"].get()), None)

    def toggle_run(self):
        if self.running > 0:
            self.restarting.clear()
            for e in self.stops.values():
                e.set()
            self.set_status("Stopping all windows...")
            return
        if self.recording:
            self.set_status("First stop recording (Ctrl+F9).")
            return
        specs = {}
        for h in self.game_windows:
            spec, error = self.window_spec(h)
            if error:
                self.set_status(error)
                return
            if spec:
                specs[h] = spec
        if not specs and self.rows and not any(r["on"].get() for r in self.rows.values()):
            self.set_status("All windows are turned off. Tick a window's name to turn it on.")
            return
        if not specs:
            self.set_status("Choose a mob, a macro, Follow, timed keys (Control tab) or gathering (Gathering tab) "
                            "for at least one game window.")
            return
        self.save_settings()
        self.parts = {}
        self.running = 0
        self.stops = {}
        self.window_jobs = {}
        self.restarting = set()
        self.leader = self.current_leader()
        self.shared = SharedTarget()
        for h, spec in specs.items():
            self.start_window(h, spec)
        for h, row in self.rows.items():
            if not row["on"].get():
                self.set_part(h, "Window", "off - tick the window's name to turn it back on")
        self.set_run_text("■  STOP  (Ctrl+F10)")
        followers = self.leader and any(s["targets"] and s["role"] == ROLES[2] for s in specs.values())
        self.set_status(f"To battle in {len(specs)} windows! Changes on a window's row apply right away."
                        + (" Followers attack the leader's target." if followers else ""))

    def start_window(self, h, spec):
        """Käynnistää ikkunan työt (seuraaminen, makro, mobien metsästys) ikkunan omalla pysäytyksellä."""
        stop = self.stops[h] = threading.Event()
        self.parts[h] = {}
        self.rows[h]["status"].set("")
        if spec["shape"] is not None:
            engine.move_keys.extra = {k["vk"]: d for d, k in self.settings["follow_keys"].items()}
            cfg = {"threshold": float(self.settings["threshold"]), "region": self.settings.get("region"),
                   "keys": self.settings["follow_keys"],
                   "others": [w for w in self.game_windows if w != h]}
            self.start_job(h, "Follow", run_follow,
                           (BackgroundPlayer(h), spec["shape"], cfg, stop, self.job_status(h, "Follow")))
        if spec["mining"]:
            g, st = spec["gather"], self.settings
            cfg = {"map": self.map_regions[h], "log": self.gather_logs[h], "region": st.get("region"),
                   "keys": st["follow_keys"], "mine_key": st[g["key"]], "profile": g["kind"],
                   "spot_distance": engine.to_float(st.get(g["next"]), 400),
                   "reach": engine.to_float(st.get(g["reach"]), 70),
                   "step_time": engine.to_float(st.get("mine_step"), 0.15),
                   "messages": load_mining_messages(g["kind"]),
                   "targets": self.gather_targets(g),
                   "threshold": float(st["threshold"]),
                   "ref": self.load_mining_map(g), "area": st[g["area"]]}
            self.start_job(h, g["job"], run_mining, (BackgroundPlayer(h), cfg, stop, self.job_status(h, g["job"])))
        if spec["timers"]:
            self.start_job(h, "Keys", run_timers,
                           (BackgroundPlayer(h), spec["timers"], stop, self.job_status(h, "Keys"), None, None,
                            self.combat_regions.get(h)))
        if spec["loop"]:
            pause = engine.to_float(self.settings.get("loop_pause"), 1.0)
            self.start_job(h, "Macro", run_macro,
                           (BackgroundPlayer(h), spec["loop"], pause, stop, self.job_status(h, "Macro")))
        if spec["targets"] or spec["attacked"]:
            is_leader = h == self.leader
            # Seuraaja käyttää johtajan kohdetta vain, jos johtaja on olemassa; muuten se toimii itsenäisesti.
            sh = self.shared if spec["targets"] and (is_leader or (spec["role"] == ROLES[2] and self.leader)) else None
            self.start_job(h, "Mob", run_hunt,
                           (BackgroundPlayer(h), spec["targets"] or [],
                            dict(hunt_config(self.settings, spec["trigger"], self.combat_regions.get(h),
                                             spec["attacked"]), stay=self.rows[h]["stay"].get()),
                            stop, self.job_status(h, "Mob"), sh, is_leader))

    def class_keys(self, name):
        """Luokan oletusnäppäimet (kopio): tallennetut tai maagille riimujen täyttö."""
        stored = (self.settings.get("class_keys") or {}).get(name)
        keys = stored if stored is not None else (MAGE_KEYS if name == "Mage" else [])
        return json.loads(json.dumps(keys))

    def on_class_chosen(self, h):
        """Rivin luokaksi valittiin Mage tai Warrior: ikkunan ajastetuiksi näppäimiksi luokan oletukset."""
        name = self.rows[h]["char"].get() if h in self.rows else NO_TASK
        if name not in CLASSES:
            return
        keys = self.class_keys(name)
        if keys:
            self.timer_keys[h] = keys
        else:
            self.timer_keys.pop(h, None)
        btn = self.row_buttons.get((h, "timers"))
        if btn is not None:
            self.show_timers(h, btn)
        self.save_settings()
        self.set_status(f"{self.window_label(h)}: {name} timed keys set ({len(keys)} keys). "
                        f"Change them with the Timed keys button.")

    def on_row_change(self, h, key):
        """Rivin valinta muuttui: ajon aikana ikkunan työt käynnistetään uudelleen uusilla valinnoilla.
        Pieni viive, jotta useampi peräkkäinen muutos käynnistää uudelleen vain kerran."""
        if self.running <= 0 or not self.stops or h not in self.rows:
            return
        pending = self.pending_changes.pop(h, None)
        if pending:
            self.root.after_cancel(pending)
        # Rooli tai johtajan/seuraajan päälle-rasti vaikuttaa yhteiseen kohteeseen: kaikki ikkunat uudelleen.
        everyone = key == "role" or (key == "on" and self.rows[h]["role"].get() != ROLES[0])
        self.pending_changes[h] = self.root.after(400, self.apply_row_change, h, everyone)

    def apply_row_change(self, h, all_windows):
        self.pending_changes.pop(h, None)
        if self.running <= 0:
            return
        self.save_settings()
        if all_windows:  # rooli vaikuttaa johtajan ja seuraajien yhteiseen kohteeseen
            self.leader = self.current_leader()
            self.shared = SharedTarget()
        windows = [w for w in self.game_windows if w in self.rows] if all_windows else [h]
        for w in windows:
            if self.window_jobs.get(w):
                self.restarting.add(w)
                self.stops[w].set()  # uudet työt käynnistyvät, kun vanhat ovat loppuneet (on_job_finished)
            else:
                self.restart_window(w)
        self.set_status(f"{self.window_label(h)}: changes applied." if not all_windows
                        else "Roles changed: all windows updated.")

    def restart_window(self, h):
        spec, error = self.window_spec(h)
        if h in self.rows and not self.rows[h]["on"].get():
            self.parts[h] = {}
            self.set_part(h, "Window", "off - tick the window's name to turn it back on")
        elif error:
            self.set_part(h, "Setup", error)
            self.set_status(error)
        elif spec:
            self.start_window(h, spec)

    def load_mining_map(self, g=None):
        """Kartta, jolle louhinta- tai hakkuualue on rajattu, tai None."""
        g = g or GATHER[MINING]
        path = TARGETS_DIR / g["map_file"]
        if not self.settings.get(g["area"]) or not path.exists():
            return None
        return vision.load_png(path)

    def load_leader_name(self):
        """Leaderin nimen muoto tiedostosta tai None, jos sitä ei ole vielä rajattu."""
        path = TARGETS_DIR / LEADER_NAME_FILE
        img = vision.load_png(path) if self.settings.get("follow_name") and path.exists() else None
        return None if img is None else img[:, :, 0]

    def pick_leader_name(self, hwnd=None, on_done=None):
        """Avaa peli-ikkunan kuvan, josta rajataan leaderin nimi. hwnd = ikkuna, josta kuva otetaan
        (None = kysytään, jos ikkunoita on useampi)."""
        def crop(h):
            img = self.grab(h)
            if img is None:
                return

            def done(rect):
                x, y, w, hh = rect
                shape = vision.name_shape(img[y:y + hh, x:x + w])
                if shape is None:
                    messagebox.showwarning("Leader's name", "No text found in the selection.\n"
                                                            "Select only the leader's name text.")
                    return
                TARGETS_DIR.mkdir(exist_ok=True)
                vision.save_png(TARGETS_DIR / LEADER_NAME_FILE, shape)
                self.settings["follow_name"] = LEADER_NAME_FILE
                self.save_settings()
                self.set_status("Leader's name saved. Following is ready: press START.")
                if on_done:
                    on_done()
            ImageWindow(self.root, img, "Leader's name",
                        "Drag a box tightly around the LEADER's name.  (Esc cancels)", done)
        if hwnd is not None and user32.IsWindow(hwnd):
            crop(hwnd)
        else:
            self.ask_window(crop)

    def on_follow_ticked(self, h):
        """Follow rastitettiin: jos leaderin nimeä ei ole vielä valittu, kysytään se heti tästä ikkunasta."""
        row = self.rows.get(h)
        if row is None or not row["follow"].get() or self.load_leader_name() is not None:
            return
        # Leaderin oma ikkuna näyttää nimen varmimmin keskellä; muuten tämän ikkunan kuva.
        leader = next((w for w in self.game_windows if w != h and w in self.rows
                       and self.rows[w]["role"].get() == ROLES[1]), h)
        self.set_status("Drag a box around the leader's name to finish setting up Follow.")
        self.root.after(50, self.pick_leader_name, leader)

    def start_job(self, hwnd, kind, fn, args):
        def worker():
            result = fn(*args)
            self.root.after(0, self.on_job_finished, hwnd, kind, result)

        self.running += 1
        self.window_jobs[hwnd] = self.window_jobs.get(hwnd, 0) + 1
        threading.Thread(target=worker, daemon=True).start()

    def job_status(self, hwnd, kind):
        return lambda text: self.root.after(0, self.set_part, hwnd, kind, text)

    def part_text(self, hwnd):
        return "   ".join(f"{k}: {v}" for k, v in self.parts.get(hwnd, {}).items())

    def set_part(self, hwnd, kind, text):
        self.parts.setdefault(hwnd, {})[kind] = text
        if hwnd in self.rows:
            self.rows[hwnd]["status"].set(self.part_text(hwnd))

    def on_job_finished(self, hwnd, kind, result):
        if not self.parts.get(hwnd, {}).get(kind, "").startswith(("game window", "error")):
            unit = {"Macro": "rounds", "Mob": "clicks", "Follow": "moves", "Mine": "ores", "Chop": "logs", "Keys": "presses"}[kind]
            self.set_part(hwnd, kind, f"stopped ({result} {unit})")
        self.running -= 1
        self.window_jobs[hwnd] = self.window_jobs.get(hwnd, 1) - 1
        if hwnd in self.restarting and self.window_jobs[hwnd] <= 0:
            self.restarting.discard(hwnd)
            self.restart_window(hwnd)
        if self.running <= 0 and not self.restarting:
            self.set_run_text("⚔  START  (Ctrl+F10)")
            self.set_status("All windows stopped.")
            self.refresh_rows()  # ajon aikana avatut/suljetut ikkunat näkyviin

    # --- asetukset ---------------------------------------------------------

    def open_settings(self):
        if self.settings_win and self.settings_win.winfo_exists():
            self.settings_win.lift()
            return
        win = self.settings_win = tk.Toplevel(self.root, bg=PANEL, padx=14, pady=10)
        win.title("Settings")
        win.transient(self.root)
        win.resizable(False, False)
        s = self.settings
        v = {k: tk.StringVar(value=str(s[k])) for k in
             ("click_count", "click_offset", "min_wait", "reclick", "max_time", "ignore_radius", "loop_pause")}
        threshold = tk.DoubleVar(value=float(s["threshold"]))
        click_target = tk.BooleanVar(value=s["click_target"])
        manual_pause = tk.BooleanVar(value=s.get("manual_pause", True))
        click_mode = tk.StringVar(value=s["click_mode"])
        region_text = tk.StringVar()

        def show_region():
            r = s.get("region")
            region_text.set(f"{r[2]}×{r[3]} at {r[0]},{r[1]}" if r else "whole window")

        def set_region(region):
            s["region"] = list(region) if region else None
            show_region()
            self.save_settings()

        def pick_region():
            def crop(hwnd):
                img = self.grab(hwnd)
                if img is not None:
                    ImageWindow(self.root, img, "Game area", "Select the Game Window panel, "
                                "so that chat text doesn't match.  (Esc cancels)", set_region)
            self.ask_window(crop)

        def section(text, row, col=0):
            label(win, text, fg=GOLD, font=HEAD_FONT).grid(row=row, column=col, columnspan=3, sticky="w",
                                                           pady=(8, 2))

        show_region()
        section("✦ Finding mobs", 0)
        label(win, "Game area:").grid(row=1, column=0, sticky="w")
        label(win, textvariable=region_text, fg=MUTED).grid(row=1, column=1, sticky="w")
        btns = tk.Frame(win, bg=PANEL)
        btns.grid(row=1, column=2, sticky="e")
        button(btns, "Select", pick_region, font=BODY_FONT).pack(side="left", padx=2)
        button(btns, "Whole window", lambda: set_region(None), font=BODY_FONT).pack(side="left", padx=2)
        label(win, "Accuracy:").grid(row=2, column=0, sticky="w")
        tk.Scale(win, from_=0.5, to=0.99, resolution=0.01, orient="horizontal", variable=threshold, length=200,
                 bg=PANEL, fg=TEXT, troughcolor=FIELD, highlightthickness=0, activebackground=GOLD,
                 font=BODY_FONT).grid(row=2, column=1, columnspan=2, sticky="w")
        label(win, "Ignore images near own character (px, 0 = off):").grid(row=3, column=0, columnspan=2, sticky="w")
        entry(win, v["ignore_radius"]).grid(row=3, column=2, sticky="w")

        section("✦ Attack", 4)
        checkbox(win, "Click the mob", click_target).grid(row=5, column=0, sticky="w")
        label(win, "Mouse button:").grid(row=6, column=0, sticky="w")
        combobox(win, click_mode, list(CLICK_BUTTONS), width=8).grid(row=6, column=2, sticky="w")
        fields = [("Clicks at a time:", "click_count"),
                  ("Click below name (px):", "click_offset"),
                  ("Wait after click (s):", "min_wait"),
                  ("Click again if no own hits (s, 0 = off):", "reclick"),
                  ("Give up on mob (s):", "max_time")]
        for i, (text, key) in enumerate(fields, start=7):
            label(win, text).grid(row=i, column=0, columnspan=2, sticky="w")
            entry(win, v[key]).grid(row=i, column=2, sticky="w", pady=1)

        section("✦ Macros", 12)
        label(win, "Pause between macro rounds (s):").grid(row=13, column=0, columnspan=2, sticky="w")
        entry(win, v["loop_pause"]).grid(row=13, column=2, sticky="w")

        section("✦ Following", 14)
        leader_text = tk.StringVar(value="selected" if self.load_leader_name() is not None else "not selected")

        def pick_leader():
            self.pick_leader_name(on_done=lambda: leader_text.set("selected"))

        def capture_key(direction, btn):
            btn.config(text="press a key")

            def got(e):
                win.unbind("<Key>")
                key = {"vk": e.keycode, "name": e.keysym}
                s["follow_keys"] = {**s["follow_keys"], direction: key}
                btn.config(text=e.keysym)
                self.save_settings()
            win.bind("<Key>", got)
            win.focus_set()

        label(win, "Leader's name:").grid(row=15, column=0, sticky="w")
        label(win, textvariable=leader_text, fg=MUTED).grid(row=15, column=1, sticky="w")
        button(win, "Change", pick_leader, font=BODY_FONT).grid(row=15, column=2, sticky="w")
        label(win, "Tick Follow on a window's row. Nothing else to set.", fg=MUTED, font=SMALL_FONT).grid(
            row=16, column=0, columnspan=3, sticky="w")
        # Liikenäppäimet ovat yhteiset seuraamiselle ja keräämiselle (oletuksena nuolinäppäimet).
        section("✦ Movement keys", 21)
        keys_row = tk.Frame(win, bg=PANEL)
        keys_row.grid(row=22, column=0, columnspan=3, sticky="w")
        for direction in ("up", "down", "left", "right"):
            label(keys_row, f"{direction.capitalize()}:").pack(side="left", padx=(4, 1))
            key_btn = button(keys_row, s["follow_keys"][direction]["name"], None, font=BODY_FONT)
            key_btn.config(command=lambda d=direction, b=key_btn: capture_key(d, b))
            key_btn.pack(side="left")

        def save_and_close():
            s.update({k: var.get() for k, var in v.items()})
            s.update(threshold=round(threshold.get(), 2), click_target=click_target.get(),
                     click_mode=click_mode.get(), manual_pause=manual_pause.get())
            engine.manual.enabled = manual_pause.get()
            self.save_settings()
            win.destroy()
            self.set_status("Settings saved.")

        section("✦ Your own control", 18)
        checkbox(win, "Pause a window while I move its character myself\n(movement keys or clicks in the game view)",
                 manual_pause).grid(row=19, column=0, columnspan=3, sticky="w")
        label(win, "Mining and lumberjacking are set on the Gathering tab.", fg=MUTED, font=SMALL_FONT).grid(
            row=20, column=0, columnspan=3, sticky="w", pady=(8, 0))
        button(win, "Save", save_and_close, primary=True).grid(row=30, column=0, columnspan=3, pady=(12, 0))
        win.protocol("WM_DELETE_WINDOW", save_and_close)

    def save_settings(self):
        data = {
            "targets": [{"name": t.name, "file": t.file, "key_color": t.key_color,
                         "click": list(t.click_offset) if t.click_offset else None} for t in self.targets],
            "mobs": self.mobs,
            "gather": self.gather_names,
            "settings": self.settings,
            "windows": self.row_settings(),
        }
        try:
            SETTINGS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            self.set_status(f"Saving settings failed: {e}")
            if not self.save_warned:  # vain kerran: asetukset tallennetaan usein
                self.save_warned = True
                self.save_failed("the settings (settings.json)", e)

    def load_settings(self):
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        for t in data.get("targets", []):
            path = TARGETS_DIR / t["file"]
            img = vision.load_png(path) if path.exists() else None
            if img is not None:
                self.targets.append(vision.Target(t["name"], img, t.get("key_color"), t["file"], t.get("click")))
        self.mobs = list(data.get("mobs", []))
        # Vanhassa versiossa asetukset olivat suoraan juuritasolla.
        stored = data.get("settings", {k: data[k] for k in DEFAULT_SETTINGS if k in data})
        self.settings = {**DEFAULT_SETTINGS, **stored}
        saved_gather = data.get("gather") or {}
        for g in GATHER.values():
            names = self.gather_names[g["kind"]] = list(saved_gather.get(g["kind"], []))
            chosen = self.settings.get(g["target"])  # aiemmin kivi ja puu olivat mobeja
            if chosen and chosen not in names and "gather" not in data:
                names.append(chosen)
        gather_all = {n for names in self.gather_names.values() for n in names}
        self.mobs = [m for m in self.mobs if m not in gather_all]
        for t in self.targets:  # vanhan version kohteet: jokainen nimi on mobi
            if t.name not in self.mobs and t.name not in gather_all:
                self.mobs.append(t.name)
        mode = self.settings["click_mode"]
        self.settings["click_mode"] = LEGACY_CLICK_MODES.get(mode, mode)
        if "class_keys" not in self.settings:
            first = (data.get("windows") or [{}])[0].get("timers") or []
            self.settings["class_keys"] = {"Mage": MAGE_KEYS, "Warrior": first}
        self.saved_rows = []
        for row in data.get("windows", []):
            row = {k: LEGACY_ROW_VALUES.get(v, v) if k in ("mob", "when", "role") else v for k, v in row.items()}
            if row.get("mob") in LEGACY_GATHER:  # keräily valittiin aiemmin Mob-listasta
                row["gather"] = LEGACY_GATHER[row["mob"]]
                row["mob"] = NO_TASK
            if "gather_log" not in row and row.get("combat"):
                row["gather_log"] = row["combat"]
            self.saved_rows.append(row)

    # --- apurit ------------------------------------------------------------

    def set_status(self, text):
        self.status.set(text)

    @staticmethod
    def make_state_icons():
        """Tilakuvakkeet tehtäväpalkkiin. Jos icon.png puuttuu, tila näkyy vain ikkunan otsikossa."""
        try:
            base = cv2.imdecode(np.fromfile(str(asset("icon.png")), np.uint8), cv2.IMREAD_UNCHANGED)
        except (OSError, ValueError):
            base = None
        if base is None or base.ndim != 3 or base.shape[2] != 4:
            return {}
        return {state: [to_photo(cv2.resize(state_icon(base, state), (n, n), interpolation=cv2.INTER_AREA))
                        for n in ICON_SIZES] for state in STATE_TEXT}

    def current_state(self):
        if self.running <= 0:
            return "stopped"
        active = [h for h, n in self.window_jobs.items() if n > 0]
        if active and all(engine.manual.active(h) for h in active):
            return "paused"
        return "running"

    def update_app_state(self):
        """Tila tehtäväpalkin kuvakkeeseen ja ikkunan otsikkoon (näkyy, kun hiiri on palkin napin päällä)."""
        try:
            state = self.current_state()
            if state != self.app_state:
                self.app_state = state
                self.root.title(f"AeMacroFriend ({STATE_TEXT[state]})")
                if self.state_icons:
                    self.root.iconphoto(False, *self.state_icons[state])
        finally:
            self.root.after(500, self.update_app_state)

    def save_failed(self, what, error):
        self.set_status(f"Couldn't save {what}: {error}")
        messagebox.showerror("Saving failed", f"Couldn't save {what}.\n\n{error}\n\nFolder: {engine.DATA_DIR}\n\n"
                             "Move the program folder to a normal folder such as C:\\Games\\AeMacroFriend. If "
                             "Windows Security has Controlled folder access on, allow AeMacroFriend.exe or use "
                             "a folder outside Documents and Desktop.", parent=self.root)

    def callback_error(self, exc, value, tb):
        """Exe:ssä ei ole konsolia: muuten käsittelemätön virhe näytetään, ettei se jää huomaamatta."""
        import traceback
        text = "".join(traceback.format_exception(exc, value, tb))
        try:
            (engine.DATA_DIR / "error_log.txt").open("a", encoding="utf-8").write(
                time.strftime("%Y-%m-%d %H:%M:%S\n") + text + "\n")
        except OSError:
            pass
        if isinstance(value, OSError):
            self.save_failed("a file", value)
        else:
            self.set_status(f"Error: {value} (details in error_log.txt)")

    def on_close(self):
        for e in self.stops.values():
            e.set()
        self.save_settings()
        self.mouse_listener.stop()
        self.key_listener.stop()
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
