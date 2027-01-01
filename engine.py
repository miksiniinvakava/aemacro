"""AeMacroFriend - moottori: peli-ikkunoiden ohjaus taustalla, makrojen toisto ja tunnistussilmukka.

Tapahtumat lähetetään suoraan peli-ikkunalle ikkunaviesteinä (PostMessage), joten oikea hiiri
ja näppäimistö jäävät vapaiksi. Käyttöliittymä on tiedostossa main.py.
"""

import ctypes
import ctypes.wintypes as wt
import json
import math
import sys
import threading
import time
from collections import deque
from pathlib import Path

# DPI-tietoisuus ennen muita importteja, jotta kaikki koordinaatit ovat samassa mittakaavassa.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from pynput import keyboard  # noqa: E402

import vision  # noqa: E402

DATA_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
TARGETS_DIR = DATA_DIR / "targets"
MACROS_DIR = DATA_DIR / "macros"
SETTINGS_FILE = DATA_DIR / "settings.json"


def data_dir_problem():
    """Tarkistaa, voiko ohjelman kansioon tallentaa pysyvästi. Palauttaa ongelman kuvauksen tai None."""
    folder = str(DATA_DIR)
    low = folder.lower()
    if ".zip" in low or "\\temp\\" in low or "\\appdata\\local\\temp" in low:
        return (f"The program is running from a temporary folder:\n{folder}\n\nMobs, macros and settings saved "
                "here are lost. Extract the zip into a normal folder (for example C:\\Games\\AeMacroFriend) and "
                "run the program from there.")
    test = DATA_DIR / ".write_test"
    try:
        for d in (TARGETS_DIR, MACROS_DIR):
            d.mkdir(exist_ok=True)
        test.write_text("ok", encoding="utf-8")
        test.unlink()
    except OSError as e:
        return (f"Windows doesn't allow this program to save files in its folder:\n{folder}\n\n({e})\n\n"
                "Mobs, macros and settings can't be saved. Move the program folder to for example "
                "C:\\Games\\AeMacroFriend. If Windows Security has Controlled folder access turned on, it blocks "
                "saving in Documents and Desktop: either use another folder or allow AeMacroFriend.exe there.")
    return None

# ---------------------------------------------------------------------------
# Win32
# ---------------------------------------------------------------------------

user32 = ctypes.WinDLL("user32", use_last_error=True)

user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.PostMessageW.restype = wt.BOOL
user32.ScreenToClient.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.IsWindow.argtypes = [wt.HWND]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.ChildWindowFromPointEx.argtypes = [wt.HWND, wt.POINT, wt.UINT]
user32.ChildWindowFromPointEx.restype = wt.HWND
user32.MapWindowPoints.argtypes = [wt.HWND, wt.HWND, ctypes.POINTER(wt.POINT), wt.UINT]
user32.MapVirtualKeyW.argtypes = [wt.UINT, wt.UINT]
user32.VkKeyScanW.argtypes = [wt.WCHAR]
user32.VkKeyScanW.restype = ctypes.c_short

WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.GetForegroundWindow.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.GetAncestor.restype = wt.HWND
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.IsIconic.argtypes = [wt.HWND]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
GA_ROOT = 2
SW_RESTORE = 9

WM_KEYDOWN, WM_KEYUP = 0x0100, 0x0101
WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0104, 0x0105
WM_MOUSEMOVE = 0x0200
WM_MOUSEWHEEL = 0x020A
BUTTON_MSGS = {  # nappi: (down, up, MK-lippu)
    "left": (0x0201, 0x0202, 0x0001),
    "right": (0x0204, 0x0205, 0x0002),
    "middle": (0x0207, 0x0208, 0x0010),
}
CWP_SKIPINVISIBLE, CWP_SKIPDISABLED = 0x0001, 0x0002
ALT_VKS = {0x12, 0xA4, 0xA5}
CTRL_KEYS = {keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r}
EXTENDED_VKS = {
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,  # PgUp PgDn End Home nuolet
    0x2D, 0x2E,  # Insert Delete
    0x5B, 0x5C, 0x5D,  # Win, Apps
    0x6F, 0x90,  # Numpad /, NumLock
    0xA3, 0xA5,  # oikea Ctrl, oikea Alt
}
NO_TASK = "—"
CLICK_BUTTONS = {"Left": "left", "Right": "right"}
# Kuinka kauas (px) kohteen nimi saa siirtyä tarkistusten välillä, jotta sitä pidetään samana mobina.
TRACK_RADIUS = 60
# Kuinka usein (s) ruutu tarkistetaan uudelleen, kun mobia ei näy.
IDLE_POLL = 0.1
# Suurin uskottava nopeus ruudulla (px/s); tätä suuremmat ovat virhehavaintoja.
MAX_SPEED = 1500
# Kuinka paljon (px) mobin ympäriltä haetaan seurannassa, ennustetun paikan lisäksi.
TRACK_MARGIN = 120
# Kuinka usein (s) seurattavan mobin paikka tarkistetaan.
TRACK_POLL = 0.1
# Monesti samaa mobia yritetään klikata, ennen kuin vaihdetaan toiseen (jos hyökkäys ei ala).
SAME_MOB_ATTEMPTS = 3
# Kuinka kauan (s) hylätyn mobin kohtaa ei valita uudelleen.
ABANDON_TIME = 10.0
# Kuinka kauan (s) mobia odotetaan, jos se katoaa näkyvistä (esim. nimi peittyy hetkeksi).
LOST_GRACE = 1.0
# Nimellä löydetty mobi katsotaan kuolleeksi (vaikka nimi vielä näkyisi), kun omia osumia ei ole
# tullut tähän aikaan (s) ja ruudussa on toinen mobi.
NAME_DEAD_TIME = 5.0
# Mobi hyökkää, jos punainen rivi on tullut tämän ajan (s) sisällä eikä omia osumia ole näkynyt.
UNDER_ATTACK_TIME = 3.0
# --- Seuraaminen: kiinteät arvot, käyttäjän ei tarvitse säätää mitään ---------------------------
# Lyhin tauko (s) kierrosten välillä. Kierros (kuva + nimen haku) vie itsessään n. 50-80 ms.
FOLLOW_POLL = 0.02
# Välimatkaa korjataan vasta, kun leader on tätä kauempana (px), ja tavoitteena on tämä välimatka.
FOLLOW_GO = 180
FOLLOW_TARGET = 110
# Nimi näin lähellä hakualueen reunaa (px): korjataan heti, ettei leader katoa ruudulta.
FOLLOW_EDGE = 80
# Korjauspainalluksen kesto (s): vähintään/enintään, ja ruudun reunalla vähintään.
FOLLOW_PULSE_MIN, FOLLOW_PULSE_MAX = 0.15, 1.6
FOLLOW_EDGE_PULSE = 0.5
# Painalluksen jälkeen odotetaan näin kauan (s): pelin viive (n. 0,45 s) + pysähtyminen + marginaali.
FOLLOW_SETTLE = 0.9
# Pelissä mitattu: Left/Right liikuttavat suoraan sivulle, Up/Down vinottain ruudukon mukaan (Up = yksi
# askel oikealle kahta ylös kohden, Down päinvastoin), n. 300 px/s. Yhdistelmä liikkuu näiden summan
# suuntaan ja nopeammin. Tarkat arvot opitaan ajon aikana.
FOLLOW_KEY_VECTORS = {"right": (1.0, 0.0), "left": (-1.0, 0.0), "up": (0.5, -1.0), "down": (-0.5, 1.0)}
FOLLOW_SPEED = 300.0  # px/s näppäinvektorin pituutta 1 kohden
FOLLOW_LEARN_RATE = 0.4
# Leaderin liikenäppäimet vapautettu näin kauan sitten (s): leader seisoo (sen liike on näkynyt loppuun).
FOLLOW_LEADER_QUIET = 1.0
# Nimen paikka saa hypätä yhdessä kuvassa korkeintaan näin paljon (px). Suurempi hyppy (esim. väärä
# osuma muualla ruudulla) hyväksytään vasta, kun se toistuu FOLLOW_CONFIRM peräkkäisessä kuvassa.
FOLLOW_JUMP = 120
FOLLOW_CONFIRM = 3
# Seuraajan tai leaderin oma liike siirtää nimeä enintään tämän verran (px/s); nopeutta ei käytetä
# ohjaukseen (viive tekee siitä harhaanjohtavan), vain väärien osumien suodatukseen.
FOLLOW_VEL_WINDOW = 0.4
FOLLOW_MAX_SPEED = 900.0
# Nimeä haetaan ensin tämän verran (px) edellisen paikan ympäriltä (nopeaa), vasta sitten koko alueelta.
FOLLOW_NEAR = 160
# Nimi saa kadota hetkeksi (esim. jonkin alle) ennen kuin sitä aletaan pitää kadonneena (s).
FOLLOW_FLICKER = 0.5
# Jos nimi katosi hakualueen reunalle, leader meni ruudun ulkopuolelle: sitä kohti painetaan (s).
FOLLOW_LOST_KEEP = 6.0
# Leader on kaukana tai välimatka kasvoi edellisestä korjauksesta: leader liikkuu, painetaan pidempään (s).
FOLLOW_CHASE = 260
FOLLOW_CHASE_EXTRA = 0.4
FOLLOW_LOST_PULSE = 0.8
# Leaderin nimen paikka leaderin hahmoon/laivaan nähden (px), kunnes se mitataan leaderin ikkunasta.
NAME_OFFSET = (0, -96)
# Kuinka usein (s) nimen paikka mitataan uudelleen leaderin omasta ikkunasta (laiva vs. jalan).
CALIBRATE_EVERY = 3.0
# 8 suuntaa myötäpäivään oikealta (ruudun y kasvaa alaspäin): sektori -> näppäimet.
SECTOR_KEYS = ({"right"}, {"right", "down"}, {"down"}, {"down", "left"},
               {"left"}, {"left", "up"}, {"up"}, {"up", "right"})
FOLLOW_KEYS = {"up": {"vk": 0x26, "name": "Up"}, "down": {"vk": 0x28, "name": "Down"},
               "left": {"vk": 0x25, "name": "Left"}, "right": {"vk": 0x27, "name": "Right"}}


def makelparam(x, y):
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


def window_title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def list_windows():
    result = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            title = window_title(hwnd)
            if title.strip():
                result.append((title, hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return result


def screen_to_client(hwnd, x, y):
    pt = wt.POINT(x, y)
    user32.ScreenToClient(hwnd, ctypes.byref(pt))
    return pt.x, pt.y


def client_to_screen(hwnd, x, y):
    pt = wt.POINT(x, y)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y


def inside_client(hwnd, cx, cy):
    rc = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rc))
    return 0 <= cx < rc.right and 0 <= cy < rc.bottom


def child_at(hwnd, cx, cy):
    """Palauttaa syvimmän lapsi-ikkunan pisteessä ja koordinaatit sen suhteen."""
    target, x, y = hwnd, cx, cy
    while True:
        child = user32.ChildWindowFromPointEx(
            target, wt.POINT(x, y), CWP_SKIPINVISIBLE | CWP_SKIPDISABLED)
        if not child or child == target:
            return target, x, y
        pt = wt.POINT(x, y)
        user32.MapWindowPoints(target, child, ctypes.byref(pt), 1)
        target, x, y = child, pt.x, pt.y


def key_to_vk(key):
    if isinstance(key, keyboard.Key):
        return key.value.vk
    if getattr(key, "vk", None):
        return key.vk
    if getattr(key, "char", None):
        return user32.VkKeyScanW(key.char) & 0xFF
    return None


def key_lparam(vk, down, repeat=False):
    scan = user32.MapVirtualKeyW(vk, 0)
    lp = 1 | (scan << 16)
    if vk in EXTENDED_VKS:
        lp |= 1 << 24
    if not down:
        lp |= (1 << 30) | (1 << 31)
    elif repeat:  # näppäin oli jo pohjassa: toisto, kuten näppäimistön automaattinen toisto
        lp |= 1 << 30
    return lp


# ---------------------------------------------------------------------------
# Toisto
# ---------------------------------------------------------------------------

class BackgroundPlayer:
    """Lähettää tapahtumat ikkunaviesteinä - ei liikuta oikeaa hiirtä."""

    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.buttons = 0  # MK-liput painetuille napeille
        self.pressed_keys = set()

    def play(self, ev):
        h = self.hwnd
        t = ev["type"]
        if t == "move":
            target, x, y = child_at(h, ev["x"], ev["y"])
            user32.PostMessageW(target, WM_MOUSEMOVE, self.buttons, makelparam(x, y))
        elif t == "click":
            down_msg, up_msg, flag = BUTTON_MSGS.get(ev["button"], BUTTON_MSGS["left"])
            target, x, y = child_at(h, ev["x"], ev["y"])
            if ev["down"]:
                self.buttons |= flag
                user32.PostMessageW(target, WM_MOUSEMOVE, self.buttons & ~flag, makelparam(x, y))
                user32.PostMessageW(target, down_msg, self.buttons, makelparam(x, y))
            else:
                self.buttons &= ~flag
                user32.PostMessageW(target, up_msg, self.buttons, makelparam(x, y))
        elif t == "scroll":
            sx, sy = client_to_screen(h, ev["x"], ev["y"])
            delta = (int(ev["dy"]) * 120) & 0xFFFF
            user32.PostMessageW(h, WM_MOUSEWHEEL, (delta << 16) | self.buttons, makelparam(sx, sy))
        elif t == "key":
            vk, down = ev["vk"], ev["down"]
            move_keys.key(h, vk, down)  # seuraajat voivat kopioida tämän ikkunan liikkeen
            repeat = down and vk in self.pressed_keys
            if down:
                self.pressed_keys.add(vk)
            else:
                self.pressed_keys.discard(vk)
            alt = vk in ALT_VKS or bool(self.pressed_keys & ALT_VKS)
            if alt:
                msg = WM_SYSKEYDOWN if down else WM_SYSKEYUP
            else:
                msg = WM_KEYDOWN if down else WM_KEYUP
            user32.PostMessageW(h, msg, vk, key_lparam(vk, down, repeat))

    def restore_cursor(self):
        """Jos pelaaja käyttää tätä ikkunaa, palauttaa pelin kursorin oikean hiiren kohdalle.

        Peli piirtää kursorin viimeisimmän hiiriviestin kohtaan, joten ilman tätä kursori jäisi
        klikatun mobin päälle ja näyttäisi hyppivän.
        """
        if user32.GetAncestor(user32.GetForegroundWindow(), GA_ROOT) != self.hwnd:
            return
        pt = wt.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        x, y = screen_to_client(self.hwnd, pt.x, pt.y)
        if inside_client(self.hwnd, x, y):
            target, cx, cy = child_at(self.hwnd, x, y)
            user32.PostMessageW(target, WM_MOUSEMOVE, self.buttons, makelparam(cx, cy))

    def release_all(self):
        for _, up_msg, flag in BUTTON_MSGS.values():
            if self.buttons & flag:
                user32.PostMessageW(self.hwnd, up_msg, 0, 0)
        self.buttons = 0
        for vk in list(self.pressed_keys):
            self.play({"type": "key", "vk": vk, "down": False})


HOVER_MOVES = 2
HOVER_WAIT = 0.03
HOVER_TIME = HOVER_MOVES * HOVER_WAIT  # aika klikkauksen aloituksesta napin painallukseen


_mouse_locks = {}
_mouse_locks_guard = threading.Lock()


def mouse_lock(hwnd):
    """Ikkunan hiirivuoro: saman ikkunan työt (mob, louhinta, side) eivät klikkaa toistensa väliin.
    RLock, jotta vuoron pitäjä voi itse kutsua click_at:ia."""
    with _mouse_locks_guard:
        return _mouse_locks.setdefault(hwnd, threading.RLock())


def click_at(player, x, y, button, count, stop_event):
    """Vie hiiren kohteen päälle, odottaa että peli huomaa sen (hover) ja klikkaa count kertaa."""
    with mouse_lock(getattr(player, "hwnd", None)):
        _click_at(player, x, y, button, count, stop_event)


def _click_at(player, x, y, button, count, stop_event):
    for _ in range(HOVER_MOVES):
        player.play({"type": "move", "x": x, "y": y})
        if stop_event.wait(HOVER_WAIT):
            return
    for i in range(count):
        player.play({"type": "click", "x": x, "y": y, "button": button, "down": True})
        stop_event.wait(0.06)
        player.play({"type": "click", "x": x, "y": y, "button": button, "down": False})
        if i + 1 < count and stop_event.wait(0.15):
            break
    player.restore_cursor()


def region_center(shape, region):
    """Hakualueen keskikohta, jossa pelaajan oma hahmo on."""
    if region:
        x, y, w, h = region
        return x + w / 2, y + h / 2
    return shape[1] / 2, shape[0] / 2


def choose_target(matches, shape, region):
    """Valitsee osuman, joka on lähimpänä hakualueen keskikohtaa (pelaajan hahmoa)."""
    if not matches:
        return None
    cx, cy = region_center(shape, region)
    return min(matches, key=lambda m: math.hypot(m.center[0] - cx, m.center[1] - cy))


class Track:
    """Seurattavan mobin sijainti ruudulla ja nopeus (px/s).

    Kun oma hahmo liikkuu, kamera liikkuu sen mukana ja mobit liikkuvat ruudulla. Nopeuden avulla
    ennustetaan, missä mobi on klikkaushetkellä, ja haetaan sitä oikeasta kohdasta.
    """

    def __init__(self, match, t):
        self.match = match
        self.time = t
        self.vel = None  # tuntematon, kunnes mobi on nähty kahdesti

    def update(self, match, t):
        dt = t - self.time
        if dt > 0.02:
            vx = (match.center[0] - self.match.center[0]) / dt
            vy = (match.center[1] - self.match.center[1]) / dt
            speed = math.hypot(vx, vy)
            if speed > MAX_SPEED:
                vx, vy = vx * MAX_SPEED / speed, vy * MAX_SPEED / speed
            if self.vel is None:
                self.vel = (vx, vy)
            else:  # tasoitetaan, ettei yksittäinen epätarkka havainto heitä ennustetta
                self.vel = (0.6 * vx + 0.4 * self.vel[0], 0.6 * vy + 0.4 * self.vel[1])
        self.match = match
        self.time = t

    def predict(self, t):
        """Mobin keskikohdan ennustettu paikka hetkellä t."""
        cx, cy = self.match.center
        if self.vel is None:
            return cx, cy
        dt = t - self.time
        return cx + self.vel[0] * dt, cy + self.vel[1] * dt


def grab_frame(hwnd):
    """Kuvakaappaus ja sen ottohetki."""
    t0 = time.monotonic()
    frame = vision.capture(hwnd)
    return frame, (t0 + time.monotonic()) / 2


class SharedTarget:
    """Johtajaikkunan valitsema kohde, jonka seuraajaikkunat klikkaavat myös.

    Sijainti tallennetaan suhteessa johtajan hahmoon (hakualueen keskikohtaan), koska
    jokaisen ikkunan kamera keskittyy omaan hahmoonsa.
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.id = 0
        self.offset = None

    def set(self, pos, center, new=False):
        with self.lock:
            if new:
                self.id += 1
            self.offset = (pos[0] - center[0], pos[1] - center[1])
            return self.id

    def clear(self):
        with self.lock:
            if self.offset is not None:
                self.id += 1
                self.offset = None

    def get(self):
        with self.lock:
            return self.id, self.offset


def search_bounds(shape, region):
    """Hakualueen rajat (x0, y0, x1, y1)."""
    if region:
        x, y, w, h = region
        return x, y, x + w, y + h
    return 0, 0, shape[1], shape[0]


def click_point(match, offset, bounds):
    """Klikkauskohta. Nimelle: nimen alapuolella, jossa mobin hahmo on. Kuvakohteelle (esim. laiva):
    kohteen keskellä, kuitenkin hakualueen sisällä, jos kohde on osittain ruudun ulkopuolella."""
    if match.text:
        if match.click:  # mobille tallennettu oma klikkauskohta (esim. laivan runko kauempana nimestä)
            return match.center[0] + int(match.click[0]), match.y + match.h + int(match.click[1])
        return match.center[0], match.y + match.h + int(offset)
    x0, y0, x1, y1 = bounds
    margin = 10
    x = max(match.x, x0) + (min(match.x + match.w, x1) - max(match.x, x0)) // 2
    y = max(match.y, y0) + (min(match.y + match.h, y1) - max(match.y, y0)) // 2
    return min(max(x, x0 + margin), x1 - margin), min(max(y, y0 + margin), y1 - margin)


# Uudelleenklikkausten siirtymät klikkauskohdasta (kerrottuna kohteen koon mukaisella askeleella),
# jotta uusi yritys osuu vähän eri kohtaan mobia kuin edellinen.
JITTER = [(0, 0), (0, -1), (1, 0.5), (-1, 0.5), (0, 1), (1, -0.6), (-1, -0.6)]


def jittered_point(match, offset, bounds, attempt):
    """Klikkauskohta yrityksen numero attempt mukaan: 0 = normaali kohta, sitten sen ympäriltä."""
    x, y = click_point(match, offset, bounds)
    jx, jy = JITTER[attempt % len(JITTER)]
    if match.text:  # isompi mobi (klikkauskohta kaukana nimestä) -> isommat askeleet
        step_x = step_y = max(10, 0.2 * math.hypot(*match.click)) if match.click else 10
    else:
        step_x, step_y = max(8, match.w * 0.18), max(8, match.h * 0.18)
    x0, y0, x1, y1 = bounds
    return (min(max(int(x + jx * step_x), x0 + 5), x1 - 5),
            min(max(int(y + jy * step_y), y0 + 5), y1 - 5))


def without_own(matches, center, radius):
    """Poistaa kuvaosumat, jotka ovat oman hahmon/laivan päällä (keskikohdan lähellä).

    Nimiosumia ei poisteta: oma nimi on eri värinen, joten nimi keskellä on aina vihollinen,
    esim. mobi aivan oman laivan alla.
    """
    if radius <= 0:
        return matches
    return [m for m in matches
            if m.text or math.hypot(m.center[0] - center[0], m.center[1] - center[1]) >= radius]


def window_pid(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def find_game_windows():
    """Kaikki Ashen Empires -ikkunat prosessin mukaan järjestettynä, jotta numerointi pysyy samana."""
    return sorted((h for t, h in list_windows() if t.lower().strip("[#] ") == "ashen empires"),
                  key=window_pid)


def to_float(value, default):
    try:
        return max(0.0, float(str(value).replace(",", ".")))
    except ValueError:
        return default


def load_macro(name):
    """Lataa tallennetun makron tapahtumat macros-kansiosta. Palauttaa None, jos ei onnistu."""
    if not name or name == NO_TASK:
        return None
    try:
        return json.loads((MACROS_DIR / f"{name}.json").read_text(encoding="utf-8"))["events"]
    except (OSError, ValueError, KeyError):
        return None


def hunt_config(v, trigger_events=None, combat_region=None, attacked_events=None):
    """Muuntaa tallennetut asetukset tunnistussilmukan asetuksiksi.

    trigger_events: makro, joka ajetaan kerran aina, kun uusi mobi löytyy (tai None).
    combat_region: peli-ikkunan COMBAT-loki (x, y, w, h). Jos annettu, mobia klikataan uudelleen
    vain, kun omia (vihreitä) osumia ei näy, eli hyökkäys ei alkanut tai katkesi.
    attacked_events: makro, joka ajetaan, kun mobi hyökkää (punaista lokissa, ei omia osumia),
    mutta yhtään tunnettua mobia ei näy ruudulla (esim. lähimmän vihollisen valinta).
    """
    return {
        "click": v.get("click_target", True),
        "trigger_events": trigger_events,
        "attacked_events": attacked_events,
        "combat_region": combat_region,
        "threshold": float(v.get("threshold", 0.75)),
        "region": v.get("region"),
        "button": CLICK_BUTTONS.get(v.get("click_mode"), "left"),
        "count": max(1, int(to_float(v.get("click_count"), 2))),
        "min_wait": to_float(v.get("min_wait"), 2.0),
        "reclick": to_float(v.get("reclick"), 3.0),
        "max_time": to_float(v.get("max_time"), 30.0),
        "offset": to_float(v.get("click_offset"), 25),
        "ignore_radius": to_float(v.get("ignore_radius"), 0),
        "stay": False,   # Stay on target: klikataan vain, kun pelissä ei ole kohdetta (ikkunan rivin rasti)
    }


def play_events(player, events, stop, status=None):
    """Toistaa makron kerran. Palauttaa False, jos toisto keskeytettiin tai ikkuna suljettiin.

    Hiiren liikkeet toistetaan vain raahattaessa (nappi pohjassa). Muuten ne vain liikuttelisivat
    pelin kursoria turhaan; klikkaus vie kursorin itse oikeaan kohtaan.
    """
    held = set()
    delay = 0.0
    for ev in events:
        delay += ev["t"]
        if ev["type"] == "move" and not held:
            continue
        if stop.wait(delay) or not user32.IsWindow(player.hwnd):
            return False
        delay = 0.0
        if wait_manual(player, stop, status or (lambda _t: None)):
            held.clear()
            if stop.is_set():
                return False
            if status:
                status("playing")
        player.play(ev)
        if ev["type"] == "click":
            if ev["down"]:
                held.add(ev["button"])
            else:
                held.discard(ev["button"])
                if not held:
                    player.restore_cursor()
    return True


# --- Pelaajan oma ohjaus -------------------------------------------------------

MANUAL_RESUME = 2.0  # jatketaan, kun pelaaja ei ole ohjannut hahmoa näin pitkään aikaan (s)


class ManualControl:
    """Pelaajan oma ohjaus ikkunoittain: liikenäppäimet ja klikkaukset pelinäkymään. Ohjelman omat
    näppäimet ja klikkaukset (PostMessage) eivät näy näppäimistö- ja hiirikoukuissa, joten tänne tulee
    vain pelaajan oma syöte."""

    def __init__(self):
        self.lock = threading.Lock()
        self.last = {}   # hwnd -> viimeisimmän oman syötteen aika
        self.held = {}   # hwnd -> pohjassa olevat liikenäppäimet
        self.enabled = True

    def key(self, hwnd, vk, down):
        with self.lock:
            keys = self.held.setdefault(hwnd, set())
            (keys.add if down else keys.discard)(vk)
            self.last[hwnd] = time.monotonic()

    def touch(self, hwnd):
        with self.lock:
            self.last[hwnd] = time.monotonic()

    def active(self, hwnd):
        if not self.enabled:
            return False
        with self.lock:
            return bool(self.held.get(hwnd)) or time.monotonic() - self.last.get(hwnd, -1e9) < MANUAL_RESUME


manual = ManualControl()

# Liikenäppäimet suunnittain: nuolet, W, S ja D (A vaihtaa pelissä hyökkäystilaa). Käyttäjän omat liikenäppäimet lisätään (MoveKeys.extra).
MOVE_VKS = {0x26: "up", 0x28: "down", 0x25: "left", 0x27: "right",
            0x57: "up", 0x53: "down", 0x44: "right"}
MOVE_KEY_STALE = 1.5  # pohjassa oleva näppäin toistuu (autorepeat); näin kauan (s) ilman toistoa = vapautettu


class MoveKeys:
    """Liikenäppäimet, joita kukin peli-ikkuna pitää juuri nyt pohjassa: ohjelman lähettämät (makro) ja
    pelaajan omat. Seuraaja kopioi näistä leaderin liikkeen samalla hetkellä, ilman reagointiviivettä."""

    def __init__(self):
        self.lock = threading.Lock()
        self.held = {}   # hwnd -> {vk: viimeisin painallus (aika)}
        self.extra = {}  # vk -> suunta (käyttäjän asettamat liikenäppäimet)

    def direction(self, vk):
        return self.extra.get(vk) or MOVE_VKS.get(vk)

    def key(self, hwnd, vk, down):
        if not self.direction(vk):
            return
        with self.lock:
            keys = self.held.setdefault(hwnd, {})
            if down:
                keys[vk] = time.monotonic()
            else:
                keys.pop(vk, None)

    def directions(self, hwnd):
        now = time.monotonic()
        with self.lock:
            keys = self.held.get(hwnd, {})
            return {self.direction(vk) for vk, t in keys.items() if now - t < MOVE_KEY_STALE}


move_keys = MoveKeys()


def wait_manual(player, stop, status):
    """Jos pelaaja ohjaa hahmoa itse, vapautetaan ohjelman näppäimet ja odotetaan, kunnes hän lopettaa.
    Palauttaa True, jos odotettiin (kutsujan tila, esim. pohjassa olevat näppäimet, kannattaa nollata)."""
    if not manual.active(player.hwnd):
        return False
    player.release_all()
    status("paused - you are moving the character")
    while manual.active(player.hwnd) and not stop.is_set():
        stop.wait(0.2)
    return True


TIMER_MIN_EVERY = 0.5   # lyhin sallittu painallusväli (s)
TIMER_GAP = 0.3         # samaan aikaan erääntyvien näppäinten väli (s)


BAR_POLL = 0.5          # kuinka usein (s) HP ja stamina luetaan, kun jokin näppäin riippuu niistä
STAMINA_REARM = 5.0     # staminan pitää nousta näin monta %-yksikköä rajan yli, jotta uusi lasku painaa heti
STAMINA_RETRY = 3.0     # jos staminapalkkia ei näy (esim. merellä), sitä etsitään uudelleen näin harvoin (s)
BAR_NAMES = {"hp": "HP", "stamina": "stamina"}   # ajastetun näppäimen rajan avain -> nimi tilarivillä
RUNE_BELOW = 2          # riimun täyttö: oletusraja, kun paikan riimuja on vähemmän kuin tämä
MODIFIER_VKS = {"Ctrl": 0x11, "Shift": 0x10, "Alt": 0x12}   # ajastetun näppäimen kanssa pohjassa pidettävät
NO_TARGET_WAIT = 2.0    # "only when no target": kohdemerkkiä ei ole näkynyt näin pitkään (s) ennen painallusta
                        # (loitsut ja tuli voivat peittää merkin noin sekunnin ajan)
FIGHT_HOLD = 3.0        # "only when no target": COMBAT-lokiin on tullut oma osuma näin äskettäin (s) -> taistelu
                        # jatkuu, vaikka mobi seisoisi hahmon päällä ja peittäisi kohdemerkin


class BarReader:
    """Lukee ikkunan HP:n (hahmon tai laivan) ja staminan palkeista. Palkit löytyvät kuvakkeistaan itsestään."""
    heart = stamina = rune_label = spell = None

    def __init__(self, hwnd, bars=tuple(BAR_NAMES), combat=None):
        self.hwnd = hwnd
        self.combat = combat    # COMBAT-lokin alue, jos "combat" luetaan
        self.bars = bars    # mitkä palkit luetaan
        self.pos = {}
        self.stamina_at = -math.inf     # milloin staminapalkkia saa taas etsiä
        self.runes_at = -math.inf       # milloin riimupaneelia saa taas etsiä
        if BarReader.heart is None:
            base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "assets"
            BarReader.stamina = vision.load_png(base / "stamina_icon.png")
            BarReader.heart = vision.load_png(base / "hp_heart.png")[:, :, :3]
            BarReader.rune_label = vision.load_png(base / "rune_slots_label.png")[:, :, :3]
            BarReader.spell = vision.spell_cursor_parts(vision.load_png(base / "spell_cursor.png")[:, :, :3])

    def read(self):
        """{"hp": %, "stamina": %, "target": bool, "runes": [paikkojen 1-8 määrät]}; arvo on None, jos palkkia
        ei näy (esim. ikkuna pienennetty tai palkki peitossa; merellä staminapalkkia ei ole, riimupaneeli vain
        maagilla). "target" ja "runes" luetaan, jos ne ovat bars-listassa."""
        values = dict.fromkeys(self.bars)
        frame = vision.capture(self.hwnd)
        if frame is None:
            return values
        if "target" in values:
            values["target"] = vision.has_target(frame[:, :, :3])
        if "target_at" in values:   # valitun mobin klikkauskohta (loitsu valittuun mobiin)
            values["target_at"] = vision.target_point(frame[:, :, :3])
        if "combat" in values and self.combat:   # (oma osuma, mobin osuma, rivin tunniste)
            values["combat"] = vision.combat_last_line(frame, self.combat)
        if "spell" in values:   # True = loitsu valittu, False = nuoli (ei loitsua), None = kursoria ei näy
            values["spell"] = vision.spell_cursor(frame, BarReader.spell)
        if "runes" in values and time.monotonic() >= self.runes_at:
            pos = self.pos["runes"] = vision.find_rune_panel(frame, BarReader.rune_label, self.pos.get("runes"))
            values["runes"] = vision.read_runes(frame, pos) if pos else None
            if values["runes"] is None:
                self.runes_at = time.monotonic() + STAMINA_RETRY
        for bar, find, icon, percent in (("hp", vision.find_hp_bar, BarReader.heart, vision.hp_percent),
                                         ("stamina", vision.find_stamina_bar, BarReader.stamina,
                                          vision.stamina_percent)):
            if bar in values and (bar == "hp" or time.monotonic() >= self.stamina_at):
                pos = self.pos[bar] = find(frame, icon, self.pos.get(bar))
                values[bar] = percent(frame, pos) if pos else None
                if bar == "stamina" and not pos:
                    self.stamina_at = time.monotonic() + STAMINA_RETRY
        return values


def rune_count(timer, values):
    """Ajastetun näppäimen riimupaikan nykyinen määrä tai None, jos paneelia tai paikkaa ei saa luettua."""
    runes, slot = values.get("runes"), int(timer.get("rune") or 0)
    return runes[slot - 1] if runes and 1 <= slot <= len(runes) else None


def bar_low(timer, values):
    """Pitääkö näppäin painaa palkkien perusteella? Rajaton näppäin: aina. Jos useampi raja on annettu,
    riittää, että yksi alittuu. Jos HP-palkkia ei näy, painetaan ajastettuna, ettei hahmo jää ilman
    parannusta; puuttuva staminapalkki taas tarkoittaa, ettei staminaa tarvita (esim. merellä).
    Riimu: painetaan, kun paikan määrä on alle rajan (tyhjä paikka = 0); ilman paneelia ei painetaan."""
    limits = [b for b in BAR_NAMES if timer.get(b)]
    low = [values.get(b) < timer[b] if values.get(b) is not None else b == "hp" for b in limits]
    if timer.get("rune"):
        count = rune_count(timer, values)
        low.append(count is not None and count < timer.get("rune_below", RUNE_BELOW))
    return not low or any(low)


SELF_CLICK_WAIT = 0.5   # näppäimen jälkeen ennen hahmon klikkausta (s): peli reagoi näppäimiin ~0,45 s viiveellä


class CharacterSpot:
    """Oman hahmon paikka ikkunassa: "Game Window" -paneelin keskikohta (paneeli löytyy otsikostaan)."""
    title = None

    def __init__(self, hwnd):
        self.hwnd = hwnd
        if CharacterSpot.title is None:
            base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "assets"
            CharacterSpot.title = vision.load_png(base / "game_window_title.png")

    def find(self):
        frame = vision.capture(self.hwnd)
        return None if frame is None else vision.find_game_view(frame, CharacterSpot.title)


RETARGET_WAIT = 0.5     # oman hahmon klikkauksen jälkeen ennen mobin uudelleenvalintaa (s)
RETARGET_SEARCH = 40    # kuinka kauas (px) mobin nimeä etsitään, jos mobi on liikkunut
RETARGET_SCORE = 0.8    # muistetun nimen pikseleistä näin suuri osa löytyy -> mobi on yhä elossa
NAME_ABOVE = 60         # mobin oranssia nimeä haetaan näin korkealta merkin yläreunan yläpuolelta (px)
NAME_WIDE = 110         # ... ja näin leveältä keskikohdan molemmin puolin
AFTER_KEY_WAIT = 0.6    # riimun täytön jälkeen ennen loitsun valintanäppäintä (s): peli reagoi ~0,45 s viiveellä


def press_key(player, key, stop):
    """Painaa näppäimen {"vk", "mods"}; muokkausnäppäimet (esim. Ctrl+F1) pidetään pohjassa sen ympärillä."""
    mods = [MODIFIER_VKS[m] for m in key.get("mods", ()) if m in MODIFIER_VKS]
    for vk in mods:
        player.play({"type": "key", "vk": vk, "down": True})
        stop.wait(0.03)
    player.play({"type": "key", "vk": key["vk"], "down": True})
    stop.wait(0.05)
    player.play({"type": "key", "vk": key["vk"], "down": False})
    for vk in reversed(mods):
        stop.wait(0.03)
        player.play({"type": "key", "vk": vk, "down": False})


def mob_name_pixels(img):
    """Vihamielisen mobin nimen oranssi teksti (BGR 0, 90, 255)."""
    b, g, r = (img[:, :, i].astype(np.int16) for i in range(3))
    return (b <= 10) & (np.abs(g - 90) <= 10) & (r >= 245)


def remember_target(frame):
    """Valitun mobin kohta ja sen nimen tekstikuvio, jotta mobi voidaan valita uudelleen, tai None.
    Nimi ei elä animaation mukana ja katoaa, kun mobi kuolee, joten sillä tunnistetaan, onko mobi yhä elossa."""
    if frame is None:
        return None
    img = frame[:, :, :3]
    box = vision.target_box(img)
    point = vision.target_point(img)
    if box is None or point is None:
        return None
    x0, y0 = max(0, point[0] - NAME_WIDE), max(0, box[1] - NAME_ABOVE)
    names = mob_name_pixels(img[y0:box[1] + 10, x0:point[0] + NAME_WIDE])
    ys, xs = np.nonzero(names)
    if len(xs) < 15:
        return None
    nx, ny = x0 + xs.min(), y0 + ys.min()
    return point, (nx, ny), names[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float32)


def find_remembered(frame, memory):
    """Onko muistettu mobi yhä elossa lähellä samaa kohtaa? Palauttaa klikkauskohdan (siirtyneenä yhtä paljon
    kuin nimi) tai None, jolloin ei klikata: kuolleen mobin nimi on kadonnut, eikä maahan klikata."""
    if frame is None or memory is None:
        return None
    (px, py), (nx, ny), name = memory
    img = frame[:, :, :3]
    s = RETARGET_SEARCH
    x0, y0 = max(0, nx - s), max(0, ny - s)
    area = mob_name_pixels(img[y0:ny + name.shape[0] + s, x0:nx + name.shape[1] + s]).astype(np.float32)
    if area.shape[0] < name.shape[0] or area.shape[1] < name.shape[1]:
        return None
    score = cv2.matchTemplate(area, name, cv2.TM_CCORR) / name.sum()
    _, best, _, (bx, by) = cv2.minMaxLoc(score)
    if best < RETARGET_SCORE:
        return None
    return int(px + x0 + bx - nx), int(py + y0 + by - ny)


def press_timer_key(player, t, stop, find_self=None, grab=None):
    """Painaa ajastetun näppäimen. click_self: sen jälkeen klikataan omaa hahmoa (side tai parannusloitsu
    hahmoon). Hahmon klikkaus vie kohteen mobilta, joten mobi muistetaan ennen näppäintä ja valitaan
    klikkaamalla uudelleen, jos se on yhä paikallaan. after: lopuksi painetaan toinen näppäin (hyökkäysloitsu
    valitaan uudelleen riimun täytön, juoman tai parannuksen jälkeen; vasta klikkausten jälkeen, ettei
    hyökkäystä loitsita omaan hahmoon). Palauttaa viestin tai None."""
    grab = grab or (lambda: vision.capture(player.hwnd))
    with mouse_lock(player.hwnd):   # muut työt eivät klikkaa näppäimen ja hahmon klikkauksen väliin
        memory = remember_target(grab()) if t.get("click_self") else None
        press_key(player, t, stop)
        message = None
        if t.get("click_self"):
            if stop.wait(SELF_CLICK_WAIT):
                return None
            message = click_self_and_retarget(player, stop, find_self, grab, memory)
        if t.get("after") and t["after"].get("vk"):
            if stop.wait(AFTER_KEY_WAIT):
                return message
            press_key(player, t["after"], stop)
        return message


def click_self_and_retarget(player, stop, find_self, grab, memory):
    spot = (find_self or CharacterSpot(player.hwnd).find)()
    if spot is None:
        return "Game Window panel not found - character not clicked"
    click_at(player, spot[0], spot[1], "left", 1, stop)
    if memory is None or stop.wait(RETARGET_WAIT):
        return None
    mob = find_remembered(grab(), memory)
    if mob is None:
        return "the mob was gone - not re-targeted"
    click_at(player, mob[0], mob[1], "left", 1, stop)
    return "re-targeted the mob"


SPELL_EVERY = 2.0   # loitsunäppäin painetaan enintään näin usein, kun tähtäintä ei näy
CAST_EVERY = 0.4    # loitsua spämmätään valittuun mobiin näin usein (s), niin kauan kuin mobi on valittuna
CAST_KEY_WAIT = 0.08  # loitsunäppäimen ja mobin klikkauksen väli (s)


def spell_key_of(timers):
    """Ikkunan loitsunäppäin (aktiivisen loitsun pikanäppäin) tai None. Tallennettu omana ajastimenaan
    (spell_key), vanhemmissa asetuksissa spell_off-rivinä tai riimurivien after-näppäimenä."""
    for t in timers:
        if (t.get("spell_key") or t.get("spell_off")) and t.get("vk"):
            return {k: t[k] for k in ("vk", "name", "mods") if k in t}
    return next((dict(t["after"]) for t in timers if t.get("after") and t["after"].get("vk")), None)


def with_spell_key(timers, key):
    """Lisää loitsunäppäimen: se painetaan jokaisen muun näppäimen jälkeen (riimun täyttö ja juomat poistavat
    loitsun) ja aina, kun kursori ei ole loitsun tähtäin (enintään SPELL_EVERY välein)."""
    rest = [{k: v for k, v in t.items() if k != "after"} for t in timers
            if not (t.get("spell_key") or t.get("spell_off"))]
    if not key or not key.get("vk"):
        return rest
    spell = dict(key, every=SPELL_EVERY, spell_off=True, spell_key=True)
    heal = next((t for t in rest if t.get("heal_spell") and t.get("hp")), None)
    if heal:   # HP alle parannusrajan: parannetaan eikä valita hyökkäysloitsua
        spell["hp_above"] = heal["hp"]
    return [dict(t, after=dict(key)) for t in rest] + [spell]


def target_now(hwnd):
    """Valitun mobin klikkauskohta tuoreesta kuvasta tai None."""
    frame = vision.capture(hwnd)
    return vision.target_point(frame[:, :, :3]) if frame is not None else None


def run_timers(player, timers, stop, status, read_bars=None, find_self=None, combat=None, find_target=None):
    """Painaa pikanäppäimiä (esim. parannus, totemit): timers = [{"vk", "name", "mods", "every", "hp", "stamina",
    "no_target", "rune", "rune_below", "spell_off"}]. rune: riimupaikka 1-8, jonka täyttönäppäin painetaan, kun määrä
    on alle rune_below. spell_off (loitsunäppäin, katso with_spell_key): painetaan, kun kursori ei ole loitsun
    tähtäin (nuoli tai kursoria ei näy), mutta ei HP:n ollessa alle hp_above (parannusloitsun raja).
    heal_spell: parannusloitsu (hp-raja + click_self), jonka jälkeen hyökkäysloitsu valitaan uudelleen.
    Ilman rajaa näppäin painetaan heti alussa ja sitten every sekunnin välein. Jos hp tai stamina on annettu,
    näppäin painetaan vain, kun palkki on alle rajan (%), ja enintään every sekunnin välein (juoman
    odotusaika). Palkin puuttuminen: katso bar_low. no_target: painetaan vain, kun pelissä ei ole valittua
    kohdetta (esim. automaattinen kohteen valinta, joka ei vaihda kohdetta kesken taistelun).
    Palauttaa painallusten määrän."""
    timers = with_spell_key(timers, spell_key_of(timers))
    timers = [dict(t, every=max(TIMER_MIN_EVERY, to_float(t.get("every"), 30.0))) for t in timers if t.get("vk")]
    if not timers:
        return 0
    presses = 0
    now = time.monotonic()
    due = [now + i * TIMER_GAP for i in range(len(timers))]
    rearmed = [False] * len(timers)   # stamina on käynyt rajan yli painalluksen jälkeen
    needs = {**{b: b for b in BAR_NAMES}, "target": "no_target", "runes": "rune", "spell": "spell_off"}
    used = [b for b, key in needs.items() if any(t.get(key) for t in timers)]
    reads = used + (["combat"] if combat and "target" in used else [])   # taistelu jatkuu -> ei kohteen vaihtoa
    # Maagi: kun loitsu on valittuna (tähtäin) ja mobi on valittu, loitsu klikataan mobiin.
    caster = next((t for t in timers if t.get("spell_key")), None)
    if caster:
        reads.append("target_at")
    if used and read_bars is None:
        read_bars = BarReader(player.hwnd, reads, combat).read
    if not used:
        status(", ".join(f"{t['name']} every {t['every']:g} s" for t in timers))
    values, read_at, last_press = {}, -math.inf, -math.inf
    last_cast, casts = -math.inf, 0
    target_seen = -math.inf   # milloin kohdemerkki viimeksi näkyi
    own_hit_at, combat_line = -math.inf, None   # milloin COMBAT-lokiin tuli viimeksi uusi oma osuma

    def show(bar):
        if bar == "target":
            if values.get("target"):
                return "target on"
            return "fighting" if time.monotonic() - own_hit_at < FIGHT_HOLD else "no target"
        if bar == "spell":
            return {True: "spell ready", False: "spell off"}.get(values.get("spell"), "cursor not seen")
        if bar == "runes":
            runes = values.get("runes")
            return ("runes " + " ".join("?" if v is None else str(v) for v in runes) if runes
                    else "rune panel not found")
        if values.get(bar) is not None:
            return f"{BAR_NAMES[bar]} {values[bar]:.0f}%"
        return "HP bar not visible - pressing by time" if bar == "hp" else "stamina bar not visible"
    while not stop.is_set():
        if not user32.IsWindow(player.hwnd):
            status("game window closed.")
            return presses
        now = time.monotonic()
        if used and now - read_at >= BAR_POLL:
            values, read_at = read_bars(), now
            if values.get("target"):
                target_seen = now
            own, _, line = values.get("combat") or (False, False, None)
            if line is not None:
                if combat_line is not None and line != combat_line and own:
                    own_hit_at = now
                combat_line = line
            # Stamina: kun se laskee rajan alle uudelleen (käytyään selvästi yli), näppäin painetaan heti,
            # vaikka edellisestä painalluksesta ei olisi kulunut every sekuntia. Rajan alla pysyessä every.
            stamina = values.get("stamina")
            for i, t in enumerate(timers):
                if t.get("stamina") and stamina is not None:
                    if stamina >= t["stamina"] + STAMINA_REARM:
                        rearmed[i] = True
                    elif rearmed[i] and stamina < t["stamina"]:
                        due[i] = min(due[i], now)
            status(", ".join(show(b) for b in used) + f" ({presses} presses"
                   + (f", {casts} casts)" if caster else ")"))
        no_target = (values.get("target") is False and now - target_seen >= NO_TARGET_WAIT
                     and now - own_hit_at >= FIGHT_HOLD)
        ready = [i for i, t in enumerate(timers)
                 if due[i] <= now and bar_low(t, values) and (no_target or not t.get("no_target"))
                 and (values.get("spell") is not True or not t.get("spell_off"))
                 and not (t.get("hp_above") and values.get("hp") is not None and values["hp"] < t["hp_above"])
                 and not (t.get("spell_off") and caster and values.get("target_at"))]   # loitsuspämmi hoitaa
        if ready and now - last_press >= TIMER_GAP:
            i = min(ready, key=due.__getitem__)
            t = timers[i]
            problem = press_timer_key(player, t, stop, find_self)
            presses += 1
            last_press = time.monotonic()
            rearmed[i] = False
            seen = [show(b) for b in used if b in BAR_NAMES and t.get(b) and values.get(b) is not None]
            if t.get("rune") and rune_count(t, values) is not None:
                seen.append(f"rune slot {t['rune']} {rune_count(t, values)}")
            # Ajastettu näppäin pysyy aikataulussaan; rajallisen odotus alkaa painalluksesta.
            limited = t.get("hp") or t.get("stamina") or t.get("no_target") or t.get("rune") or t.get("spell_off")
            due[i] = now + t["every"] if limited else max(due[i] + t["every"], now + TIMER_GAP)
            if t.get("after") and t["after"].get("vk"):   # loitsu valittiin juuri: ei heti uudelleen
                for j, other in enumerate(timers):
                    if other.get("spell_off"):
                        due[j] = max(due[j], last_press + other["every"])
            then = f" then {t['after']['name']}" if t.get("after") and t["after"].get("vk") else ""
            clicked = t.get("click_self") and (not problem or "mob" in problem)
            status(f"pressed {t['name']}{then}" + (" and clicked the character" if clicked else "")
                   + (f" at {', '.join(seen)}" if seen else "") + (f" - {problem}" if problem else "")
                   + f" ({presses} presses)")
            continue
        hp = values.get("hp")
        # Maagi: niin kauan kuin mobi on valittuna, loitsu valitaan ja klikataan mobiin yhä uudelleen (spämmi).
        # Kohta luetaan tuoreesta kuvasta joka kerta, koska mobi liikkuu.
        if caster and values.get("target_at") and now - last_cast >= CAST_EVERY and now - last_press >= TIMER_GAP \
                and not (caster.get("hp_above") and hp is not None and hp < caster["hp_above"]):
            last_cast = now   # tahti lasketaan alusta: kuvan luku (~0.2 s) ei hidasta spämmiä
            point = (find_target or (lambda: target_now(player.hwnd)))()
            if point is None:   # mobi kuoli tai valinta katosi
                values["target_at"] = None
                continue
            with mouse_lock(player.hwnd):
                press_key(player, caster, stop)
                if stop.wait(CAST_KEY_WAIT):
                    break
                click_at(player, int(point[0]), int(point[1]), "left", 1, stop)
            casts += 1
            status(f"casting on the target ({casts} casts, {presses} presses)")
            continue
        # Seuraava tapahtuma: palkkien luku tai seuraava erääntyvä näppäin.
        wake = [last_press + TIMER_GAP] if ready else []
        wake += [d for d in due if d > now]
        if used:
            wake.append(read_at + BAR_POLL)
        if caster and values.get("target_at"):   # seuraava loitsu heti vuorossa, ei vasta seuraavalla luvulla
            wake += [w for w in (last_cast + CAST_EVERY, last_press + TIMER_GAP) if w > now]
        stop.wait(max(0.02, min(wake) - time.monotonic()) if wake else BAR_POLL)
    return presses


def run_macro(player, events, pause, stop, status):
    """Toistaa makroa silmukassa, kunnes stop asetetaan. Palauttaa kierrosten määrän."""
    rounds = 0
    try:
        while not stop.is_set():
            rounds += 1
            status(f"playing, round {rounds}")
            if not play_events(player, events, stop, status):
                if not user32.IsWindow(player.hwnd):
                    status("game window closed.")
                return rounds
            if stop.wait(pause):
                return rounds
    except Exception as e:
        status(f"error: {e}")
    finally:
        player.release_all()
    return rounds


def sector_of(dx, dy):
    """Lähin kahdeksasta suunnasta (0 = oikea, myötäpäivään) suunnalle (dx, dy)."""
    return round(math.degrees(math.atan2(dy, dx)) / 45.0) % 8


def angle_off(dx, dy, sector):
    """Kuinka monta astetta suunta (dx, dy) poikkeaa sektorin keskisuunnasta."""
    diff = (math.degrees(math.atan2(dy, dx)) - sector * 45.0) % 360.0
    return min(diff, 360.0 - diff)


def directions_to(dx, dy):
    """Näppäinsuunnat (8 suuntaa), joilla liikutaan kohti (dx, dy)."""
    if dx == 0 and dy == 0:
        return set()
    return set(SECTOR_KEYS[sector_of(dx, dy)])


class LeaderTrack:
    """Leaderin paikka ja suhteellinen nopeus seuraajan ruudulla.

    Hylkää yksittäiset väärät osumat: uusi paikka, joka on yli FOLLOW_JUMP px edellisestä, hyväksytään
    vasta, kun se toistuu FOLLOW_CONFIRM peräkkäisessä kuvassa. Paikkaa ei tasoiteta (tasoitus viivästäisi
    reagointia); nopeus lasketaan viimeisten FOLLOW_VEL_WINDOW sekunnin havainnoista suoran sovituksella."""

    def __init__(self):
        self.samples = deque()   # (t, x, y)
        self.pending = []

    def reset(self):
        self.samples.clear()
        self.pending = []

    def update(self, pos, t):
        """Palauttaa hyväksytyn paikan tai None, jos havainto odottaa vahvistusta."""
        if self.samples and math.dist(pos, self.samples[-1][1:]) > FOLLOW_JUMP:
            if self.pending and math.dist(pos, self.pending[-1][1:]) <= FOLLOW_JUMP:
                self.pending.append((t, *pos))
            else:
                self.pending = [(t, *pos)]
            if len(self.pending) < FOLLOW_CONFIRM:
                return None
            self.samples.clear()
            self.samples.extend(self.pending)
            self.pending = []
        else:
            self.pending = []
            self.samples.append((t, *pos))
        while self.samples and t - self.samples[0][0] > FOLLOW_VEL_WINDOW:
            self.samples.popleft()
        return pos

    def velocity(self):
        """Suhteellinen nopeus (px/s) tai (0, 0), jos havaintoja on liian vähän."""
        if len(self.samples) < 3 or self.samples[-1][0] - self.samples[0][0] < 0.12:
            return 0.0, 0.0
        ts = [p[0] for p in self.samples]
        tm = sum(ts) / len(ts)
        den = sum((t - tm) ** 2 for t in ts)
        v = []
        for i in (1, 2):
            vals = [p[i] for p in self.samples]
            m = sum(vals) / len(vals)
            v.append(sum((t - tm) * (x - m) for t, x in zip(ts, vals)) / den)
        speed = math.hypot(*v)
        if speed > FOLLOW_MAX_SPEED:
            v = [c * FOLLOW_MAX_SPEED / speed for c in v]
        return v[0], v[1]


def leader_name_offset(hwnds, shape, cfg):
    """Mittaa leaderin nimen paikan leaderin omasta ikkunasta: siellä nimi on keskikohdan yläpuolella.
    Muissa (seuraajien) ikkunoissa leader voi myös näkyä lähellä keskikohtaa, joten valitaan mittaus,
    joka on lähimpänä suoraan yläpuolella olevaa. Palauttaa (dx, dy, leaderin ikkuna) tai None."""
    best = None
    for h in hwnds:
        frame = vision.capture(h) if user32.IsWindow(h) else None
        if frame is None:
            continue
        m = vision.find_name_shape(frame, shape, cfg["threshold"], cfg["region"])
        if not m:
            continue
        cx, cy = region_center(frame.shape, cfg["region"])
        dx, dy = m.center[0] - cx, m.center[1] - cy
        if abs(dx) <= 40 and -220 <= dy <= 20 and (best is None or abs(dx) < abs(best[0])):
            best = (dx, dy, h)
    return best


def run_follow(player, shape, cfg, stop, status):
    """Pitää hahmon (tai laivan) leaderin lähellä.

    Pelissä mitattua (laiva): näppäin vaikuttaa n. 0,45 s viiveellä sekä painettaessa että vapautettaessa,
    liukumaa ei ole, Up/Down liikuttavat vinottain (ruudukko), ja kahden näppäimen yhdistelmä on
    nopeampi kuin yksi näppäin. Viiveen takia jatkuva ohjaus heiluu, joten:
      - Kun leader liikkuu tämän ohjelman makrolla tai pelaajan näppäimillä, sen liikenäppäimet kopioidaan
        samalla hetkellä: molemmilla on sama viive ja nopeus, joten välimatka pysyy.
      - Muuten välimatkaa korjataan lyhyillä painalluksilla: painetaan leaderia kohti juuri sen ajan, joka
        matkaan arvioidaan kuluvan, vapautetaan ja odotetaan, että liike on näkynyt (viive + pysähtyminen).
        Vasta sitten päätetään uudestaan. Pieniä eroja ei korjata.
      - Jokaisen näppäinyhdistelmän todellinen suunta ja nopeus opitaan siitä, kuinka paljon leaderin nimi
        siirtyi painalluksen aikana (leader seisoi paikallaan).
    Palauttaa liikkeellelähtöjen määrän.
    """
    keys = cfg.get("keys") or FOLLOW_KEYS
    track = LeaderTrack()
    held = set()
    sector = None              # pohjassa oleva näppäinyhdistelmä (SECTOR_KEYS-indeksi) tai None
    moves = 0
    mode = "idle"              # idle | pulse (painetaan) | settle (odotetaan liikkeen loppumista) | copy
    pulse = {}                 # painalluksen tiedot: sector, start, end, before, length
    settle_end = 0.0
    dirs = [None] * 8          # opitut suunnat (yksikkövektorit) ruudulla
    speeds = [None] * 8        # opitut nopeudet (px/s)
    leader_key_at = -math.inf  # milloin leaderin liikenäppäin viimeksi oli pohjassa
    last_seen = -math.inf
    last_pos = None            # leaderin paikka viimeksi nähtynä (dx, dy)
    last_edge = False          # oliko nimi silloin hakualueen reunalla
    last_match = None          # nimen paikka ikkunassa (lähihakua varten)
    name_offset = NAME_OFFSET
    next_calibration = 0.0
    prev_offset = None
    leader_hwnd = None         # leaderin oma ikkuna (sen liikenäppäimet kopioidaan), löytyy nimen mittauksesta
    lost_pulses = 0
    last_decision = None       # välimatka edellisellä korjauskerralla

    def key_vector(sec):
        vx = sum(FOLLOW_KEY_VECTORS[d][0] for d in SECTOR_KEYS[sec])
        vy = sum(FOLLOW_KEY_VECTORS[d][1] for d in SECTOR_KEYS[sec])
        return vx, vy

    def direction(sec):
        if dirs[sec] is not None:
            return dirs[sec]
        vx, vy = key_vector(sec)
        n = math.hypot(vx, vy) or 1.0
        return vx / n, vy / n

    def speed(sec):
        if speeds[sec] is not None:
            return speeds[sec]
        return FOLLOW_SPEED * math.hypot(*key_vector(sec))

    def choose(vec):
        n = math.hypot(*vec) or 1.0
        return max(range(8), key=lambda s: (direction(s)[0] * vec[0] + direction(s)[1] * vec[1]) / n)

    def press(new_sector):
        nonlocal held, sector
        wanted = set(SECTOR_KEYS[new_sector]) if new_sector is not None else set()
        for d in held - wanted:
            player.play({"type": "key", "vk": keys[d]["vk"], "down": False})
        # Painallus kerrataan joka kierroksella, kuten näppäimistö tekee, kun näppäin on pohjassa.
        for d in wanted:
            player.play({"type": "key", "vk": keys[d]["vk"], "down": True})
        held, sector = wanted, new_sector

    def start_pulse(sec, length, now, pos):
        nonlocal mode, pulse, moves
        moves += 1
        mode = "pulse"
        pulse = {"sector": sec, "start": now, "end": now + length, "before": pos, "length": length}
        press(sec)

    def learn(pos):
        """Painallus on päättynyt ja liike näkynyt: leaderin nimi siirtyi oman liikkeen verran vastakkaiseen
        suuntaan (leader seisoi). Siitä opitaan yhdistelmän suunta ja nopeus."""
        before = pulse.get("before")
        # Opitaan vain, kun tiedetään leaderin seisseen (sen ikkuna on tässä ohjelmassa eikä se painanut
        # liikenäppäimiä): muuten leaderin oma liike sotkisi mittauksen.
        if (before is None or pos is None or not leader_hwnd
                or leader_key_at >= pulse["start"] - FOLLOW_LEADER_QUIET):
            return
        mx, my = before[0] - pos[0], before[1] - pos[1]
        dist = math.hypot(mx, my)
        if dist < 25:
            return
        sec = pulse["sector"]
        ux, uy = mx / dist, my / dist
        old = direction(sec)
        sp = dist / pulse["length"]
        # Mittaus kelpaa vain, jos se on lähellä odotettua: muuten jokin muu liikutti laivaa (törmäys, isku).
        if ux * old[0] + uy * old[1] < math.cos(math.radians(50)) or not 0.4 < sp / speed(sec) < 2.5:
            return
        r = FOLLOW_LEARN_RATE if dirs[sec] is not None else 0.7
        nx, ny = old[0] + (ux - old[0]) * r, old[1] + (uy - old[1]) * r
        n = math.hypot(nx, ny) or 1.0
        dirs[sec] = (nx / n, ny / n)
        speeds[sec] = sp if speeds[sec] is None else speeds[sec] + (sp - speeds[sec]) * FOLLOW_LEARN_RATE

    def near_region(frame):
        """Hakualue edellisen nimen ympäriltä (nopea haku) tai None."""
        if last_match is None:
            return None
        rx, ry, rw, rh = cfg["region"] or (0, 0, frame.shape[1], frame.shape[0])
        mx, my = last_match
        x0, y0 = max(rx, mx - FOLLOW_NEAR), max(ry, my - FOLLOW_NEAR)
        x1, y1 = min(rx + rw, mx + FOLLOW_NEAR), min(ry + rh, my + FOLLOW_NEAR)
        if x1 - x0 <= shape.shape[1] or y1 - y0 <= shape.shape[0]:
            return None
        return x0, y0, x1 - x0, y1 - y0

    try:
        while not stop.is_set():
            if not user32.IsWindow(player.hwnd):
                status("game window closed.")
                return moves
            if wait_manual(player, stop, status):
                held, sector, mode = set(), None, "idle"
                track.reset()
                continue
            now = time.monotonic()
            # Leaderin nimen paikka ja leaderin ikkuna mitataan muista ikkunoista vain paikallaan ollessa.
            if cfg.get("others") and mode == "idle" and now >= next_calibration:
                next_calibration = now + CALIBRATE_EVERY
                measured = leader_name_offset(cfg["others"], shape, cfg)
                if measured:
                    leader_hwnd = measured[2]
                    measured = measured[:2]
                # Hyväksytään vain, kun kaksi peräkkäistä mittausta täsmää.
                if measured and prev_offset and math.dist(measured, prev_offset) <= 15:
                    name_offset = measured
                prev_offset = measured
            frame, seen_at = grab_frame(player.hwnd)
            if frame is None:
                press(None)
                mode = "idle"
                status("window is minimized - waiting...")
                stop.wait(1.0)
                continue
            near = near_region(frame)
            match = vision.find_name_shape(frame, shape, cfg["threshold"], near) if near else None
            if match is None:
                match = vision.find_name_shape(frame, shape, cfg["threshold"], cfg["region"])
            now = time.monotonic()
            pos = None
            if match:
                if now - last_seen > 1.0:
                    track.reset()  # pitkän tauon jälkeen uusi paikka hyväksytään heti
                cx, cy = region_center(frame.shape, cfg["region"])
                pos = track.update((match.center[0] - name_offset[0] - cx, match.center[1] - name_offset[1] - cy),
                                   seen_at)
                if pos is not None:
                    rx, ry, rw, rh = cfg["region"] or (0, 0, frame.shape[1], frame.shape[0])
                    mx, my = match.center
                    last_match = match.center
                    last_seen, last_pos = now, pos
                    last_edge = min(mx - rx, rx + rw - mx, my - ry, ry + rh - my) < FOLLOW_EDGE
                    lost_pulses = 0

            # 1) Leader liikkuu omilla näppäimillään: kopioidaan ne samalla hetkellä.
            lead_dirs = move_keys.directions(leader_hwnd) if leader_hwnd else set()
            if lead_dirs:
                leader_key_at = now
            copy = next((i for i, k in enumerate(SECTOR_KEYS) if k == lead_dirs), None)
            if copy is not None:
                if mode != "copy":
                    moves += 1
                mode = "copy"
                press(copy)
                status("copying the leader's movement: " + "+".join(keys[d]["name"] for d in sorted(lead_dirs)))
            elif mode == "copy":
                # Leader pysähtyi: pysähdytään samalla hetkellä ja odotetaan, että molemmat ovat pysähtyneet.
                press(None)
                mode, settle_end, pulse = "settle", now + FOLLOW_SETTLE, {}
            # 2) Korjauspainallus: painetaan suunniteltu aika, sitten odotetaan liikkeen näkymistä.
            elif mode == "pulse":
                if now >= pulse["end"]:
                    press(None)
                    mode, settle_end = "settle", now + FOLLOW_SETTLE
            elif mode == "settle":
                if now >= settle_end:
                    if pos is not None:
                        learn(pos)
                    mode, pulse = "idle", {}
            elif mode == "idle":
                if pos is not None:
                    dist = math.hypot(*pos)
                    if dist > FOLLOW_GO or (last_edge and dist > FOLLOW_TARGET):
                        sec = choose(pos)
                        length = (dist - FOLLOW_TARGET) / speed(sec)
                        # Leader liikkuu poispäin (välimatka kasvoi korjauksesta huolimatta tai on suuri):
                        # se ehtii viiveen aikana kauemmas, joten painetaan pidempään.
                        if dist > FOLLOW_CHASE or (last_decision is not None and dist > last_decision + 40):
                            length += FOLLOW_CHASE_EXTRA
                        if last_edge:
                            length = max(length, FOLLOW_EDGE_PULSE)
                        last_decision = dist
                        start_pulse(sec, min(FOLLOW_PULSE_MAX, max(FOLLOW_PULSE_MIN, length)), now, pos)
                        status(f"leader {int(dist)} px away: moving "
                               + "+".join(keys[d]["name"] for d in sorted(SECTOR_KEYS[sec]))
                               + f" for {pulse['length']:.1f} s")
                    else:
                        last_decision = None
                        status(f"leader {int(dist)} px away: staying")
                elif (last_pos and math.hypot(*last_pos) > FOLLOW_TARGET and now - last_seen > FOLLOW_FLICKER
                      and now - last_seen <= FOLLOW_LOST_KEEP and lost_pulses < 6):
                    # Nimi katosi kauempana (ruudun ulkopuolelle tai jonkin alle): painallus viimeksi nähtyä
                    # paikkaa kohti, sitten katsotaan uudestaan.
                    lost_pulses += 1
                    start_pulse(choose(last_pos), FOLLOW_LOST_PULSE, now, None)
                    status("leader out of sight - moving towards where it was...")
                elif now - last_seen > FOLLOW_FLICKER:
                    last_match = None
                    status("leader not visible - waiting...")
            if cfg.get("debug"):  # testausta varten: kierroksen tila talteen
                cfg["debug"]({"t": now, "seen": pos is not None, "pos": pos or last_pos, "mode": mode,
                              "sector": sector, "dirs": list(dirs), "speeds": list(speeds), "leader": leader_hwnd,
                              "edge": last_edge, "offset": name_offset})
            stop.wait(FOLLOW_POLL)
    except Exception as e:
        status(f"error: {e}")
    finally:
        player.release_all()
    return moves


STAY_POLL = 0.5      # Stay on target: kohdemerkin tarkistusväli (s)
STAY_CONFIRM = 2.5   # klikkauksen jälkeen kohdemerkkiä odotetaan enintään näin kauan (s)
STAY_SKIP = 5.0      # mobi, johon merkki ei tullut, ohitetaan näin kauan (s)


def wait_for_target(hwnd, stop, timeout):
    """Odottaa, että pelissä näkyy kohdemerkki. True, jos se ilmestyi ajoissa."""
    until = time.monotonic() + timeout
    while not stop.is_set() and time.monotonic() < until:
        frame = vision.capture(hwnd)
        if frame is not None and vision.has_target(frame[:, :, :3]):
            return True
        stop.wait(0.2)
    return False


def run_hunt(player, targets, cfg, stop, status, shared=None, leader=True):
    """Tunnistussilmukka yhdelle ikkunalle. Palauttaa klikkausten määrän.

    Mobin paikkaa seurataan peräkkäisistä kuvista, ja klikkaus tehdään kohtaan, jossa mobin
    ennustetaan olevan klikkaushetkellä. Näin klikkaus osuu, vaikka oma hahmo liikkuisi.

    Jos shared on annettu, johtaja (leader) valitsee kohteen ja kertoo sen sijainnin
    suhteessa omaan hahmoonsa. Seuraajat valitsevat omasta näkymästään osuman, joka on
    lähimpänä samaa kohtaa, ja vaihtavat kohdetta, kun johtaja vaihtaa.
    """
    follower = shared is not None and not leader
    clicks = 0
    stay = cfg.get("stay") and cfg["click"]
    free_since = None   # Stay on target: milloin kohdemerkki katosi
    abandoned = []  # [(paikka, vanhenemisaika)]: kuolleiden/vastaamattomien mobien kohdat
    combat = cfg["combat_region"]
    log = {"line": None, "own": -math.inf, "hostile": -math.inf, "macro": -math.inf}

    def read_combat(frame):
        """Lukee COMBAT-lokin. Palauttaa True, jos lokiin tuli uusi oma (vihreä) osuma."""
        if not combat:
            return False
        own, hostile, line = vision.combat_last_line(frame, combat)
        if line == log["line"]:
            return False
        log["line"] = line
        now = time.monotonic()
        if hostile:
            log["hostile"] = now
        if own:
            log["own"] = now
        return own

    def handle_no_target(frame, waiting):
        """Kun kohdetta ei ole: jos mobi hyökkää (punaista lokissa eikä omia osumia), ajetaan
        hyökkäysmakro tai kerrotaan, ettei hyökkääjää tunnisteta. Palauttaa True, jos makro ajettiin."""
        read_combat(frame)
        now = time.monotonic()
        attacked = now - log["hostile"] < UNDER_ATTACK_TIME and now - log["own"] > UNDER_ATTACK_TIME
        if not attacked:
            status(waiting)
            return False
        if cfg["attacked_events"] and now - log["macro"] >= max(1.0, cfg["reclick"]):
            status("under attack and no known mob on screen - playing the attacked macro...")
            player.release_all()
            play_events(player, cfg["attacked_events"], stop)
            player.release_all()
            log["macro"] = time.monotonic()
            return True
        if not cfg["attacked_events"]:
            status("under attack, but no known mob is on screen! Add its name or image, "
                   "or choose a 'When attacked' macro.")
        return False

    def dist(m, p):
        return math.hypot(m.center[0] - p[0], m.center[1] - p[1])

    def same_spot(m, p):
        return dist(m, p) < max(TRACK_RADIUS, min(m.w, m.h) // 2)

    def skip_abandoned(matches):
        """Jättää pois hetki sitten hylättyjen mobien kohdat (esim. uppoava laiva tai ruumis)."""
        now = time.monotonic()
        abandoned[:] = [(p, until) for p, until in abandoned if until > now]
        return [m for m in matches if not any(same_spot(m, p) for p, _ in abandoned)]

    def all_matches(frame, center):
        return skip_abandoned(without_own(vision.find_matches(frame, targets, cfg["threshold"], cfg["region"]),
                                          center, cfg["ignore_radius"]))

    def refresh(track, same, bounds):
        """Ottaa uuden kuvan ja hakee mobin sen ennustetun paikan ympäriltä. Palauttaa kuvan tai None,
        jos mobia ei enää löydy (kuoli, katosi ruudulta tai ikkuna pienennettiin)."""
        frame, t = grab_frame(player.hwnd)
        if frame is None:
            return None
        px, py = track.predict(t)
        m = track.match
        x0, y0, x1, y1 = bounds
        rx0 = int(max(x0, px - m.w / 2 - TRACK_MARGIN))
        ry0 = int(max(y0, py - m.h / 2 - TRACK_MARGIN))
        rx1 = int(min(x1, px + m.w / 2 + TRACK_MARGIN))
        ry1 = int(min(y1, py + m.h / 2 + TRACK_MARGIN))
        # Sallittu poikkeama ennusteesta: ennen kuin nopeus tunnetaan, koko haettu alue; sen jälkeen
        # mobin koon mukainen säde, joka kasvaa nopeuden mukana (ennuste on sitä epätarkempi).
        if track.vel is None:
            allowed = TRACK_MARGIN + max(m.w, m.h) / 2
        else:
            allowed = max(TRACK_RADIUS, min(m.w, m.h) // 2) + 0.3 * math.hypot(*track.vel) * (t - track.time)
        near = []
        if rx1 - rx0 > m.w // 2 and ry1 - ry0 > m.h // 2:
            near = [c for c in vision.find_matches(frame, same, cfg["threshold"], (rx0, ry0, rx1 - rx0, ry1 - ry0),
                                                   outer=bounds)
                    if dist(c, (px, py)) < allowed]
        if not near:
            return None
        track.update(min(near, key=lambda c: dist(c, (px, py))), t)
        return frame

    def click_track(track, attempt, bounds):
        """Klikkaa mobia kohtaan, jossa se ennustetaan olevan, kun nappi painetaan alas."""
        x, y = jittered_point(track.match, cfg["offset"], bounds, attempt)
        if track.vel is not None:
            lead = time.monotonic() - track.time + HOVER_TIME
            x0, y0, x1, y1 = bounds
            x = int(min(max(x + track.vel[0] * lead, x0 + 5), x1 - 5))
            y = int(min(max(y + track.vel[1] * lead, y0 + 5), y1 - 5))
        click_at(player, x, y, cfg["button"], cfg["count"], stop)

    try:
        while not stop.is_set():
            if not user32.IsWindow(player.hwnd):
                status("game window closed.")
                return clicks
            if wait_manual(player, stop, status):
                continue
            frame, t = grab_frame(player.hwnd)
            if frame is None:
                status("window is minimized - waiting...")
                stop.wait(1.0)
                continue
            center = region_center(frame.shape, cfg["region"])
            bounds = search_bounds(frame.shape, cfg["region"])
            if stay:
                # Kohde valittuna tai omia osumia yhä tulossa: ei klikata, vaan odotetaan, että mobi kuolee.
                read_combat(frame)
                now = time.monotonic()
                if vision.has_target(frame[:, :, :3]) or now - log["own"] < FIGHT_HOLD:
                    free_since = None
                    status(f"target on - staying on it until it dies ({clicks} clicks)")
                    stop.wait(STAY_POLL)
                    continue
                free_since = free_since or now
                if now - free_since < NO_TARGET_WAIT:   # merkki voi peittyä hetkeksi
                    status(f"no target - picking the next mob soon ({clicks} clicks)")
                    stop.wait(STAY_POLL)
                    continue
            matches = all_matches(frame, center)
            shared_id = None
            if follower:
                shared_id, offset = shared.get()
                if offset is None:
                    if not handle_no_target(frame, f"waiting for the leader's target... ({clicks} clicks)"):
                        stop.wait(0.2)
                    continue
                want = (center[0] + offset[0], center[1] + offset[1])
                target = min(matches, key=lambda m: dist(m, want)) if matches else None
            else:
                target = choose_target(matches, frame.shape, cfg["region"])
            if not target:
                if not handle_no_target(frame, f"searching for mobs... ({clicks} clicks)"):
                    stop.wait(IDLE_POLL)
                continue
            if shared and leader:
                shared_id = shared.set(target.center, center, new=True)

            same = [t for t in targets if t.name == target.name]
            track = Track(target, t)
            read_combat(frame)  # tästä eteenpäin lokiin tulevat rivit koskevat tätä mobia
            attempt = 0
            if cfg["click"]:
                # Toinen, tuore havainto juuri ennen klikkausta: saadaan mobin nopeus ja ajantasainen paikka.
                if refresh(track, same, bounds) is None:
                    continue
                click_track(track, attempt, bounds)
                clicks += 1
                status(f"clicked {target.name} ({target.score:.2f}). {clicks} clicks.")
            last_click = time.monotonic()
            # Kohde löytyi: ajetaan siihen liitetty makro kerran.
            if cfg["trigger_events"]:
                status(f"{target.name} found - playing macro...")
                player.release_all()
                if not play_events(player, cfg["trigger_events"], stop):
                    continue
                player.release_all()
                status(f"{target.name}: macro played. {clicks} clicks.")
            if stay:
                # Ei seurata kuvaa: kohdemerkki kertoo, onko mobi valittu. Jos merkkiä ei tule, mobi jätetään
                # hetkeksi, jotta seuraavaksi valitaan toinen.
                if wait_for_target(player.hwnd, stop, STAY_CONFIRM):
                    free_since = None
                    status(f"{target.name} targeted - staying on it until it dies ({clicks} clicks)")
                else:
                    abandoned.append((track.match.center, time.monotonic() + STAY_SKIP))
                    status(f"{target.name} didn't get targeted - trying another mob ({clicks} clicks)")
                continue

            # Seurataan kohdetta, kunnes se katoaa (kuollut) tai aikaraja täyttyy.
            last_hit = None  # milloin COMBAT-lokiin tuli viimeksi oma osuma
            deadline = time.monotonic() + cfg["max_time"]
            wait_until = time.monotonic() + cfg["min_wait"]
            while not stop.is_set() and time.monotonic() < deadline:
                if follower and shared.get()[0] != shared_id:
                    break  # johtaja vaihtoi kohdetta
                frame = refresh(track, same, bounds)
                if frame is None:
                    # Nimi voi peittyä hetkeksi (toinen nimi tai laiva päällä): mobia ei hylätä heti,
                    # ettei hyökkäys siirry toiseen mobiin kesken taistelun.
                    if time.monotonic() - track.time > LOST_GRACE:
                        break
                    stop.wait(TRACK_POLL)
                    continue
                current = track.match
                last = current.center
                if shared and leader:
                    shared.set(current.center, center)
                # Onko COMBAT-lokiin tullut uusi oma (vihreä) osuma?
                if read_combat(frame):
                    if last_hit is None:
                        status(f"attacking {current.name}. {clicks} clicks.")
                    last_hit = time.monotonic()
                    # Luovutusaika lasketaan viimeisestä omasta osumasta: kestävää mobia ei jätetä kesken.
                    deadline = last_hit + cfg["max_time"]
                # Mobi on yhä ruudussa, mutta omia osumia ei näy (tai COMBAT-lokia ei ole rajattu):
                # klikataan uudelleen, joka kerta vähän eri kohtaan.
                if cfg["click"] and cfg["reclick"] > 0 and time.monotonic() >= wait_until and \
                        time.monotonic() - max(last_click, last_hit or 0) >= cfg["reclick"]:
                    # Jos osumat loppuivat (mobi todennäköisesti kuoli) tai hyökkäys ei ala usean
                    # yrityksen jälkeen, ja ruudussa on toinen mobi, vaihdetaan siihen. Kuolleen mobin
                    # kuva (uppoava laiva, ruumis) voi näkyä vielä hetken, eikä sitä kannata klikata.
                    # Nimellä löydetty mobi on elossa niin kauan kuin nimi näkyy, joten sitä ei pidetä
                    # kuolleena ennen kuin osumia ei ole tullut NAME_DEAD_TIME sekuntiin.
                    if last_hit is not None and current.text:
                        died = time.monotonic() - last_hit >= NAME_DEAD_TIME
                    else:
                        died = last_hit is not None
                    if combat and (died or (last_hit is None and attempt >= SAME_MOB_ATTEMPTS)):
                        others = [m for m in all_matches(frame, center) if not same_spot(m, last)]
                        if others:
                            abandoned.append((last, time.monotonic() + ABANDON_TIME))
                            why = "mob died" if last_hit is not None else "attack won't start"
                            status(f"{why} - switching to the next mob.")
                            break
                    attempt += 1
                    if refresh(track, same, bounds) is None:  # tuore paikka juuri ennen klikkausta
                        stop.wait(TRACK_POLL)
                        continue  # nimi peittyi hetkeksi: yritetään seuraavalla kierroksella
                    click_track(track, attempt, bounds)
                    clicks += 1
                    last_click = time.monotonic()
                    why = "attack didn't start" if last_hit is None else "no hits for a while"
                    status(f"{why} - clicking {current.name} again at a different spot (attempt {attempt}).")
                stop.wait(TRACK_POLL)
            if shared and leader:
                shared.clear()
    except Exception as e:
        status(f"error: {e}")
    finally:
        if shared and leader:
            shared.clear()
        player.release_all()
    return clicks


# --- Louhinta -----------------------------------------------------------------

MINE_PROMPT_WAIT = 2.0    # odotus kysymykselle "Where would you like to mine?" näppäimen jälkeen
MINE_RESULT_WAIT = 20.0   # odotus louhinnan tulokselle klikkauksen jälkeen
MINE_BAD_RADIUS = 3       # paikka, johon ei päässyt tai jossa ei voi louhia, ohitetaan tämän säteeltä
MINE_SCALE = 10.0         # oletus: pelinäkymän px / kartan px, kunnes se on mitattu kävellessä
MINE_SCALE_MIN_WALK = 15  # kartan px, jotka pitää kävellä ennen kuin mitattuun mittakaavaan luotetaan
MINE_MISSES_FOUND = 6     # malmia antanut kivi: näin monta epäonnistumista ("cannot", ei vastausta) peräkkäin ennen kuin lähdetään
MINE_DONE_MIN = 8         # tyhjennetyn kiven ohitussäde vähintään (kartan px), vaikka mittakaava heittäisi
MINE_FAILURES = 2         # epäonnistuneita yrityksiä peräkkäin (ei vastausta, "nothing", "cannot"), sitten kivestä lähdetään
MINE_SIDESTEPS = 4        # sivuaskelia jumiutuessa ennen kuin kohde vaihdetaan
MINE_MOVED = 5.0          # näin paljon (pelinäkymän px) näkymän pitää siirtyä, jotta askel liikutti hahmoa
MINE_NO_PROGRESS_STEPS = 6  # askelia, joilla matka kohteeseen ei lyhene, ennen kuin kierretään
MINE_SETTLE_MAX = 0.8     # askeleen jälkeen odotetaan enintään näin kauan (s), että hahmo pysähtyy
MINE_RESPAWN = 600        # tyhjennetty kivi ohitetaan näin kauan (s), sitten se voi taas olla louhittavissa
MINE_EXPLORE_CELL = 400   # alueen kiertämisen ruudun koko (pelinäkymän px)
MINE_TARGET_LOST = 1.5    # näin kauan (s) valittua kiveä odotetaan, jos se katoaa hetkeksi näkyvistä
MINE_AREA_MARGIN = 15     # reitti saa kulkea näin paljon (kartan px) alueen ulkopuolella
# Keräilytyöt: louhinta ja puunhakkuu toimivat samalla tavalla, vain viestit, sanat ja klikkauskohta eroavat.
# click_y: klikkauskohta kuvan korkeudesta (0.5 = keskellä; puulla runko kuvan alaosassa).
GATHER_PROFILES = {
    "mine": {"files": "mining", "messages": {"nothing": "red", "cannot": "red", "prompt": "green"},
             "verb": "mine", "verbing": "mining", "noun": "rock", "product": "ore", "click_y": 0.5},
    "chop": {"files": "chop", "messages": {"nothing": "red", "cannot": "red", "prompt": "green"},
             "verb": "chop", "verbing": "chopping", "noun": "tree", "product": "logs", "click_y": 0.85},
}
MINE_MESSAGES = GATHER_PROFILES["mine"]["messages"]
MINE_JITTER_MAX = 16      # uusintayritysten siirtymä enintään (px), myös isolle kuvalle (puu)
MINE_REPLY_WAIT = 3.0     # jos klikkaukseen ei tule mitään vastausta näin pitkään, yritetään uudelleen


def load_mining_messages(kind="mine"):
    """Pelin louhinta- tai hakkuuviestien muodot ja värit: ohjelman mukana tulevat kuvat."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "assets"
    prof = GATHER_PROFILES[kind]
    out = {}
    for name, color in prof["messages"].items():
        img = vision.load_png(base / f"{prof['files']}_{name}.png")
        if img is not None:
            out[name] = (img[:, :, 0], color)
    return out


def gather_points_for(mt, bounds, profile="mine"):
    """(seisontakohta, klikkauskohta) kuvasta. Klikataan kuvan keskelle (kivi, puun lehvästö).
    Seisontakohta - johon hahmo kävelee ja josta etäisyys mitataan - on kuvalle asetettu Stand point
    (esim. puun rungon alaosa lehvästön alla); muuten kivellä keskellä ja puun kuvassa sen alaosassa."""
    click = click_point(mt, 0, bounds)
    if mt.click and not mt.text:
        return (mt.center[0] + int(mt.click[0]), mt.center[1] + int(mt.click[1])), click
    click_y = GATHER_PROFILES[profile]["click_y"]
    if click_y != 0.5:
        return (click[0], int(mt.y + click_y * mt.h)), click
    return click, click


def run_mining(player, cfg, stop, status):
    """Louhii valitun näköisiä kiviä käyttäjän kartalle rajaamalta alueelta.

    Oma paikka saadaan vertaamalla karttaa tallennettuun karttaan (cfg["ref"]), jolla louhinta-alue
    (cfg["area"]) on rajattu. Kivet etsitään pelinäkymästä kuvista (cfg["targets"]). Lähimmän kiven
    viereen kävellään, kivi klikataan ja sitä louhitaan, kunnes se on tyhjä. Tyhjennetyn kiven
    ympäriltä (cfg["spot_distance"] pelinäkymän px) ei valita uutta kiveä. Jos kiviä ei näy,
    aluetta kierretään järjestyksessä. Jos kävely jumittuu, kokeillaan sivuaskelia.
    cfg: map, log, region, keys, mine_key, spot_distance, reach, messages, targets, threshold, ref, area.
    Palauttaa onnistuneiden louhintojen määrän.
    """
    keys = cfg["keys"]
    P = GATHER_PROFILES[cfg.get("profile", "mine")]
    noun, verb = P["noun"], P["verb"]
    held = set()
    mined = 0
    pos = [0.0, 0.0]          # kartan siirtymistä laskettu paikka (jumittumisen ja mittakaavan seurantaan)
    prev_map = [None]
    prev_game = [None]
    last_game = [None]        # uusin pelinäkymä (pienennetty): askeleen liikkeen tarkistukseen
    calib = [0.0, 0.0]        # kävellyt matkat: pelinäkymän px, kartan px
    ref = vision.remove_map_icons(cfg["ref"])
    ax, ay, aw, ah = cfg["area"]
    # Reitit suunnitellaan tallennetulla kartalla: nykyisellä kartalla oma merkki peittää maaston aivan
    # hahmon vieressä, jolloin kivi näyttäisi kuljettavalta.
    ref_walk = vision.map_terrain(cfg["ref"])[1]
    # Reitille vain vähintään 3 px leveät kulkuväylät: kapeampi rako kartalla ei yleensä ole kuljettava.
    ref_plan = cv2.erode(ref_walk.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    field = {"goal": None, "dist": None}
    done = []                 # (x, y, aika) tyhjennetyt kivet tallennetun kartan koordinaateissa
    bad = []                  # (x, y, aika) kivet, joihin ei päässyt tai joita ei voi louhia
    visited = set()           # käydyt ruudut alueen kiertämiseen
    drive_state = {"ref": None, "sidesteps": 0, "idle": 0, "flip": 1}

    def hold(wanted):
        for d in held - wanted:
            player.play({"type": "key", "vk": keys[d]["vk"], "down": False})
        for d in wanted:
            player.play({"type": "key", "vk": keys[d]["vk"], "down": True})
        held.clear()
        held.update(wanted)

    def look():
        """Kuvakaappaus ja kartta; päivittää liikkeen seurannan ja mittakaavan.

        Siirtymä lasketaan viimeksi kirjattuun karttaan (ei edelliseen kuvaan): pienet askeleet
        kertyvät, mutta paikallaan olon kohina ei."""
        frame, _ = grab_frame(player.hwnd)
        if frame is None:
            return None, None
        x, y, w, h = cfg["map"]
        m = frame[y:y + h, x:x + w]
        gx, gy, gw, gh = cfg["region"] or (0, 0, frame.shape[1], frame.shape[0])
        game = cv2.resize(frame[gy:gy + gh, gx:gx + gw], None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
        last_game[0] = game
        if prev_map[0] is None or prev_map[0].shape != m.shape:
            prev_map[0], prev_game[0] = m, game
            return frame, m
        dx, dy, response = vision.map_shift(prev_map[0], m)
        if response > 0.05 and abs(dx) < 25 and abs(dy) < 25 and math.hypot(dx, dy) >= 0.5:
            pos[0] -= dx  # sisältö siirtyy vastakkaiseen suuntaan kuin hahmo
            pos[1] -= dy
            gdx, gdy, gresponse = vision.map_shift(prev_game[0], game)
            moved = 4 * math.hypot(gdx, gdy)
            if gresponse > 0.05 and moved < 400:
                calib[0] += moved
                calib[1] += math.hypot(dx, dy)
            prev_map[0], prev_game[0] = m, game
        elif response <= 0.05 or abs(dx) >= 25 or abs(dy) >= 25:
            prev_map[0], prev_game[0] = m, game  # kartta vaihtui (esim. peitettiin): aloitetaan alusta
        return frame, m

    def scale():
        """Pelinäkymän px kartan pikseliä kohti (mitattu, kun on kävelty tarpeeksi)."""
        if calib[1] >= MINE_SCALE_MIN_WALK:
            return min(64.0, max(2.0, calib[0] / calib[1]))
        return MINE_SCALE

    def where(m):
        """Oma paikka tallennetulla kartalla tai None."""
        h, w = m.shape[:2]
        center = vision.find_marker(m) or (w // 2, h // 2)
        return vision.locate_on_map(ref, vision.remove_map_icons(m), center)

    def in_area(p, margin=0.0):
        return ax - margin <= p[0] <= ax + aw + margin and ay - margin <= p[1] <= ay + ah + margin

    def near(spots, p, radius):
        return any(math.hypot(p[0] - x, p[1] - y) < radius for x, y, _ in spots)

    def drive(way):
        """Yksi askel reittiä pitkin: way = (dx, dy, jäljellä oleva matka). Näppäintä painetaan lyhyesti
        (yksi ruutu), päästetään irti ja odotetaan, että hahmo pysähtyy - sitten pääsilmukka katsoo
        ruudun uudelleen ennen seuraavaa askelta. Jos askel ei liikuta hahmoa, kokeillaan sivuaskelia
        vuorotellen kummallekin puolelle. Palauttaa False, kun mikään ei auta: kohde kannattaa vaihtaa."""
        dx, dy, left = way
        st = drive_state
        if st["sidesteps"]:
            # Edellinen askel ei liikuttanut: sivulle, vähän eteenpäin vinottain, puolta vaihdellen.
            n = math.hypot(dx, dy) or 1.0
            sx, sy = -dy / n * st["flip"], dx / n * st["flip"]
            dx, dy = sx + 0.3 * dx / n, sy + 0.3 * dy / n
            status(f"stuck - stepping around ({st['sidesteps']}/{MINE_SIDESTEPS})")
        before = last_game[0]
        step_once(dx, dy)
        # Liikkuiko hahmo: pelinäkymä on tarkempi kuin kartta (askel voi olla alle kartan pikselin).
        gdx, gdy, response = vision.map_shift(before, last_game[0])
        moved = response > 0.05 and 4 * math.hypot(gdx, gdy) >= MINE_MOVED
        if moved and (st["ref"] is None or left < st["ref"]):
            st["ref"], st["idle"], st["sidesteps"] = left, 0, 0  # edistystä
            return True
        if moved:
            st["idle"] += 1  # liikkui, mutta matka ei lyhentynyt
            if st["idle"] < MINE_NO_PROGRESS_STEPS:
                return True
        # Ei liikettä, tai monta askelta ilman edistystä: seuraavaksi sivuaskel, puolta vaihtaen.
        st["idle"] = 0
        st["sidesteps"] += 1
        st["flip"] = -st["flip"]
        if st["sidesteps"] > MINE_SIDESTEPS:
            reset_drive()
            return False
        return True

    def step_once(dx, dy):
        """Lyhyt painallus suuntaan (dx, dy) ja odotus, kunnes kartta ei enää liiku."""
        hold(directions_to(dx, dy))
        stop.wait(cfg["step_time"])
        hold(set())
        end = time.monotonic() + MINE_SETTLE_MAX
        still = 0
        last = (pos[0], pos[1])
        while not stop.is_set() and time.monotonic() < end:
            stop.wait(0.1)
            look()
            if math.hypot(pos[0] - last[0], pos[1] - last[1]) < 0.2:
                still += 1
                if still >= 2:
                    break
            else:
                still = 0
            last = (pos[0], pos[1])

    def path_dir(me, goal):
        """Suunta ja jäljellä oleva matka (dx, dy, matka) reittiä pitkin tallennetulla kartalla kohti goal-kohtaa. Jos kohde tai oma paikka
        on kartan ulkopuolella, suoraan kohti. None, jos kohteeseen ei pääse kävellen."""
        h, w = ref_walk.shape
        direct = (goal[0] - me[0], goal[1] - me[1], math.hypot(goal[0] - me[0], goal[1] - me[1]))
        if not (0 <= me[0] < w and 0 <= me[1] < h and 0 <= goal[0] < w and 0 <= goal[1] < h):
            return direct
        for attempt in (0, 1):
            g = field["goal"]
            if attempt or g is None or math.hypot(g[0] - goal[0], g[1] - goal[1]) > 2:
                field["dist"] = vision.distance_field(ref_plan, goal, until=me)
                field["goal"] = goal
            step = vision.descend(field["dist"], me)
            if step is not None:
                if step[2] <= 1:
                    return direct
                return step[0] - me[0], step[1] - me[1], step[2]
        return None

    def reset_drive():
        drive_state.update(ref=None, sidesteps=0, idle=0)

    def read_log(frame):
        return vision.mining_log(frame, cfg["log"], cfg["messages"])

    def wait_log(prev_id, timeout, accept):
        end = time.monotonic() + timeout
        last_id = prev_id
        while time.monotonic() < end and not stop.is_set():
            frame, _ = look()
            if frame is not None:
                kind, key = read_log(frame)
                if key is not None and key != prev_id:
                    last_id = key
                    if accept(kind):
                        return kind, key
            stop.wait(0.2)
        return None, last_id

    def mine_once(frame, x, y):
        _, id0 = read_log(frame)
        vk = cfg["mine_key"]["vk"]
        player.play({"type": "key", "vk": vk, "down": True})
        stop.wait(0.05)
        player.play({"type": "key", "vk": vk, "down": False})
        kind, id1 = wait_log(id0, MINE_PROMPT_WAIT, lambda k: k == "prompt")
        if kind is None:
            return "stopped" if stop.is_set() else "timeout"
        click_at(player, int(x), int(y), "left", 1, stop)
        # Vastaus tulee heti ("You begin to mine...", tai punainen viesti); louhinnan tulos vasta myöhemmin.
        kind, id2 = wait_log(id1, MINE_REPLY_WAIT, lambda k: k != "prompt")
        if kind == "other":
            kind, _ = wait_log(id2, MINE_RESULT_WAIT, lambda k: k not in ("other", "prompt"))
        return kind or ("stopped" if stop.is_set() else "timeout")

    def gather_points(mt, bounds):
        return gather_points_for(mt, bounds, cfg.get("profile", "mine"))

    def rock_point(frame, near_xy):
        """Kiven klikkauskohta: lähin kiven kuva annetun kohdan lähellä (kivi voi näkyä vähän eri kohdassa)."""
        matches = vision.find_matches(frame, cfg["targets"], cfg["threshold"], cfg["region"])
        bounds = search_bounds(frame.shape, cfg["region"])
        best = None
        for mt in matches:
            p = gather_points(mt, bounds)[1]
            d = math.hypot(p[0] - near_xy[0], p[1] - near_xy[1])
            if d < 60 and (best is None or d < best[0]):
                best = (d, p, mt)
        return best

    def mine_rock(frame, point, size):
        """Louhii kiveä. Kun klikkaus tuottaa malmia, sama klikkauskohta lukitaan ja hahmo pysyy paikallaan,
        kunnes peli sanoo "There is nothing to mine here.". "You cannot mine there." tai vastauksen puuttuminen
        ei lopeta louhintaa: kokeillaan lukitun kohdan vierestä ja palataan siihen. Ennen ensimmäistä malmia
        kokeillaan muutamaa kohtaa kivestä. Palauttaa (tulos, syy): tulos on "nothing" (tyhjennetty),
        "cannot" (ei louhittavissa), "paused" tai "stopped"."""
        nonlocal mined
        found = False
        step = min(MINE_JITTER_MAX, max(6, min(size) // 4))
        tries = [(0, 0), (0, -1), (0, 1), (-1, 0), (1, 0)]
        attempt = 0
        misses = 0      # epäonnistumiset peräkkäin ("cannot", ei vastausta, muu punainen)
        while not stop.is_set():
            if manual.active(player.hwnd):
                return "paused", ""
            if not found:
                hit = rock_point(frame, point)
                if hit:
                    point = hit[1]
            jx, jy = tries[attempt % len(tries)]
            x, y = point[0] + jx * step, point[1] + jy * step
            status(f"got {P['product']} {mined} times - staying on this {noun}" if found
                   else f"{P['verbing']}... ({mined} done)")
            result = mine_once(frame, x, y)
            if result == "stopped":
                return "stopped", ""
            if result == "green":
                mined += 1
                if not found:
                    found, point = True, (x, y)  # lukitaan kohta, josta malmia tuli
                attempt = misses = 0
            elif result == "nothing" and (found or misses + 1 >= MINE_FAILURES):
                return "nothing", f"the game said there is nothing to {verb}"
            else:
                misses += 1
                attempt += 1  # seuraava yritys vähän eri kohtaan; onnistunut kohta on listan ensimmäinen
                limit = MINE_MISSES_FOUND if found else MINE_FAILURES
                if misses >= limit:
                    what = {"cannot": f"the game said you cannot {verb} there", "timeout": "no reply from the game"}
                    why = f"{what.get(result, 'no ' + P['product'])} {misses} times in a row"
                    return ("nothing" if found else "cannot"), why
            frame, _ = look()
            if frame is None:
                return "stopped", ""
        return "stopped", ""

    def next_cell(me):
        """Seuraava käymätön ruutu alueella (lähin), tai None, kun kaikki on käyty."""
        cell = max(4.0, MINE_EXPLORE_CELL / scale())
        nx, ny = max(1, int(aw // cell)), max(1, int(ah // cell))
        best = None
        for i in range(nx):
            for j in range(ny):
                if (i, j) in visited:
                    continue
                c = (ax + (i + 0.5) * aw / nx, ay + (j + 0.5) * ah / ny)
                cx_, cy_ = int(c[0]), int(c[1])
                if 0 <= cy_ < ref_walk.shape[0] and 0 <= cx_ < ref_walk.shape[1] and not ref_walk[cy_, cx_]:
                    visited.add((i, j))  # kiveä tai vettä: sinne ei voi kävellä
                    continue
                d = math.hypot(c[0] - me[0], c[1] - me[1])
                if best is None or d < best[0]:
                    best = (d, (i, j), c)
        return best

    def mark_visited(me):
        cell = max(4.0, MINE_EXPLORE_CELL / scale())
        nx, ny = max(1, int(aw // cell)), max(1, int(ah // cell))
        i, j = int((me[0] - ax) / (aw / nx)), int((me[1] - ay) / (ah / ny))
        if 0 <= i < nx and 0 <= j < ny:
            visited.add((i, j))

    target = None             # valittu kivi tallennetun kartan koordinaateissa
    lost = 0.0                # milloin valittu kivi viimeksi nähtiin
    explore = None            # kierroksen seuraava ruutu: ((i, j), (x, y))
    try:
        while not stop.is_set():
            if not user32.IsWindow(player.hwnd):
                status("game window closed.")
                return mined
            if wait_manual(player, stop, status):
                held.clear()
                reset_drive()
                target = explore = None
                continue
            frame, m = look()
            if frame is None:
                hold(set())
                status("window is minimized - waiting...")
                stop.wait(1.0)
                continue
            now = time.monotonic()
            done[:] = [d for d in done if now - d[2] < MINE_RESPAWN]
            bad[:] = [b for b in bad if now - b[2] < MINE_RESPAWN]
            me = where(m)
            if me is None:
                hold(set())
                reset_drive()
                status(f"can't find the {P['verbing']} area on the map - is the map visible and at the same zoom?")
                stop.wait(1.0)
                continue
            mark_visited(me)
            k = scale()
            cx, cy = region_center(frame.shape, cfg["region"])
            bounds = search_bounds(frame.shape, cfg["region"])
            rocks = []
            for mt in vision.find_matches(frame, cfg["targets"], cfg["threshold"], cfg["region"]):
                p, hit_at = gather_points(mt, bounds)
                world = (me[0] + (p[0] - cx) / k, me[1] + (p[1] - cy) / k)
                chosen = target is not None and math.hypot(world[0] - target[0], world[1] - target[1]) < 60 / k
                # Valittu kivi pidetään, vaikka se rajojen tuntumassa näyttäisi hetken olevan rajan väärällä puolella.
                if not chosen and (not in_area(world) or near(done, world, max(MINE_DONE_MIN, cfg["spot_distance"] / k))
                                   or near(bad, world, MINE_BAD_RADIUS)):
                    continue
                rocks.append((math.hypot(p[0] - cx, p[1] - cy), p, world, mt, hit_at))
            if target is not None:
                # Sama kivi kuin ennen (lähin aiempaa paikkaa), jotta kävely ei poukkoile kivien välillä.
                same = [r for r in rocks if math.hypot(r[2][0] - target[0], r[2][1] - target[1]) < 60 / k]
                if same:
                    rocks = same
                    lost = now
                elif now - lost > MINE_TARGET_LOST:
                    target = None
            if rocks:
                dist, p, world, mt, hit_at = min(rocks, key=lambda r: r[0])
                if target is None:
                    reset_drive()
                    lost = now
                target = world
                explore = None
                if dist <= cfg["reach"]:
                    hold(set())
                    reset_drive()
                    stop.wait(0.3)
                    frame, _ = look()
                    if frame is None:
                        continue
                    result, why = mine_rock(frame, hit_at, (mt.w, mt.h))
                    if result == "nothing":
                        done.append((world[0], world[1], time.monotonic()))
                        status(f"left the {noun}: {why} ({mined} done)")
                        stop.wait(2.0)  # viesti ehtii näkyä
                    elif result == "cannot":
                        bad.append((world[0], world[1], time.monotonic()))
                        status(f"couldn't {verb} that {noun}: {why}")
                        stop.wait(2.0)
                    target = None
                    continue
                way = path_dir(me, world)
                if way is None or not drive(way):
                    bad.append((world[0], world[1], now))
                    target = None
                    status(f"can't get to that {noun} - trying another")
                    continue
                status(f"walking to a {noun} {int(dist)} px away ({mined} done)")
                continue
            if target is not None:
                # Kivi katosi hetkeksi näkyvistä (esim. jonkin takana): jatketaan sen viimeistä paikkaa kohti.
                way = path_dir(me, target)
                if way is None or not drive(way):
                    bad.append((target[0], target[1], now))
                    target = None
                continue
            if (explore is None and not in_area(me)) or not in_area(me, 3 * MINE_AREA_MARGIN):
                goal = (ax + aw / 2, ay + ah / 2)
                what = f"walking to the {P['verbing']} area"
            else:
                if explore is None:
                    nxt = next_cell(me)
                    if nxt is None:
                        visited.clear()  # koko alue kierretty: uusi kierros
                        nxt = next_cell(me)
                    if nxt is None:
                        hold(set())
                        status(f"no place to walk in the {P['verbing']} area - waiting...")
                        stop.wait(1.0)
                        continue
                    explore = (nxt[1], nxt[2])
                    reset_drive()
                if explore[0] in visited:
                    explore = None
                    continue
                goal = explore[1]
                what = f"looking for {noun}s in the area"
            way = path_dir(me, goal)
            if way is None or not drive(way):
                if explore:
                    visited.add(explore[0])  # sinne ei päässyt: seuraava ruutu
                    explore = None
                status("way blocked - trying another way")
                continue
            status(f"{what} ({mined} done)")
    except Exception as e:
        status(f"error: {e}")
    finally:
        player.release_all()
    return mined
