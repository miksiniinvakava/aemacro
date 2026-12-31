"""Peli-ikkunan kuvakaappaus taustalta ja kohteiden etsintä kuvasta (OpenCV)."""

import ctypes
import ctypes.wintypes as wt
import math
from collections import Counter, deque
from dataclasses import dataclass

import cv2
import numpy as np

V = ctypes.c_void_p
user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

user32.GetDC.argtypes = [V]
user32.GetDC.restype = V
user32.ReleaseDC.argtypes = [V, V]
user32.PrintWindow.argtypes = [V, V, ctypes.c_uint]
user32.IsIconic.argtypes = [V]
user32.GetClientRect.argtypes = [V, ctypes.POINTER(wt.RECT)]
gdi32.CreateCompatibleDC.argtypes = [V]
gdi32.CreateCompatibleDC.restype = V
gdi32.CreateCompatibleBitmap.argtypes = [V, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = V
gdi32.SelectObject.argtypes = [V, V]
gdi32.SelectObject.restype = V
gdi32.GetDIBits.argtypes = [V, V, ctypes.c_uint, ctypes.c_uint, V, V, ctypes.c_uint]
gdi32.DeleteObject.argtypes = [V]
gdi32.DeleteDC.argtypes = [V]

PW_CLIENTONLY, PW_RENDERFULLCONTENT = 0x1, 0x2
TEXT_COLOR_TOLERANCE = 40


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


def capture(hwnd):
    """Kaappaa ikkunan client-alueen BGR-kuvaksi, vaikka ikkuna olisi muiden alla.

    Palauttaa None, jos ikkuna on pienennetty tai kaappaus epäonnistuu.
    """
    if user32.IsIconic(hwnd):
        return None
    rc = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rc))
    w, h = rc.right, rc.bottom
    if w <= 0 or h <= 0:
        return None
    hdc = user32.GetDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    old = gdi32.SelectObject(mdc, bmp)
    try:
        if not user32.PrintWindow(hwnd, mdc, PW_CLIENTONLY | PW_RENDERFULLCONTENT):
            return None
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = np.empty((h, w, 4), np.uint8)
        gdi32.GetDIBits(mdc, bmp, 0, h, buf.ctypes.data, ctypes.byref(bi), 0)
        return np.ascontiguousarray(buf[:, :, :3])
    finally:
        gdi32.SelectObject(mdc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(hwnd, hdc)


# ---------------------------------------------------------------------------
# Tunnistus
# ---------------------------------------------------------------------------

def dominant_text_color(img):
    """Palauttaa kuvan yleisimmän kirkkaan ja värikylläisen värin (BGR) tai None."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).reshape(-1, 3)
    px = img.reshape(-1, 3)[(hsv[:, 1] > 120) & (hsv[:, 2] > 120)]
    if len(px) < 10:
        return None
    color, _ = Counter(map(tuple, px.tolist())).most_common(1)[0]
    return list(color)


def color_mask(img, color, tol=TEXT_COLOR_TOLERANCE):
    diff = np.abs(img.astype(np.int16) - np.array(color, np.int16)).max(axis=2)
    return np.where(diff <= tol, 255, 0).astype(np.uint8)


@dataclass
class Match:
    name: str
    x: int
    y: int
    w: int
    h: int
    score: float
    text: bool = True  # True = nimi (klikataan alle), False = kuva, esim. laiva (klikataan keskelle)
    click: tuple = None  # nimelle: mobin vartalon paikka (dx, dy) nimen alareunan keskikohdasta

    @property
    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2


# Kuvakohteet (laivat, vartalot) haetaan puolikkaalla resoluutiolla: nopeampaa, eikä tarkkuus kärsi.
IMAGE_SCALE = 0.5
# Puolikkaat haetaan vain, jos kohde on tarpeeksi iso (px alkuperäisessä koossa).
MIN_PART_SIZE = 40


def template_parts(img):
    """Kuvakohde ja sen puolikkaat (vasen, oikea, ylä, ala) sekä niiden paikka kokonaisuudessa.

    Puolikkaiden avulla löytyy myös kohde, joka on osittain ruudun reunan ulkopuolella.
    """
    h, w = img.shape[:2]
    parts = [(img, 0, 0)]
    if w >= MIN_PART_SIZE * IMAGE_SCALE:
        parts += [(img[:, :w // 2], 0, 0), (img[:, w // 2:], w // 2, 0)]
    if h >= MIN_PART_SIZE * IMAGE_SCALE:
        parts += [(img[:h // 2], 0, 0), (img[h // 2:], 0, h // 2)]
    return [(np.ascontiguousarray(p), dx, dy) for p, dx, dy in parts]


class Target:
    """Etsittävä kohde. Tekstitilassa verrataan vain tekstin väriä, jolloin tausta ei haittaa."""

    def __init__(self, name, image, key_color=None, file=None, click_offset=None):
        self.name = name
        self.image = image
        self.key_color = key_color
        self.file = file
        self.click_offset = tuple(click_offset) if click_offset else None
        if key_color:
            self.template = color_mask(image, key_color)
            self.parts = [(self.template, 0, 0)]
            self.scale = 1.0
        else:
            self.scale = IMAGE_SCALE
            self.template = cv2.resize(image, None, fx=self.scale, fy=self.scale, interpolation=cv2.INTER_AREA)
            self.parts = template_parts(self.template)

    @classmethod
    def from_crop(cls, name, crop, text_mode=True):
        """Luo kohteen rajauksesta. Tekstitilassa rajaus tiivistetään tekstin ympärille."""
        color = dominant_text_color(crop) if text_mode else None
        if color:
            ys, xs = np.nonzero(color_mask(crop, color))
            crop = crop[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        return cls(name, np.ascontiguousarray(crop), color)


def edge_strips(src_shape, full_shape, part_shape, dx, dy):
    """Alueet (x0, y0, x1, y1 tulosmatriisin koordinaateissa), joissa puolikkaan osuma tarkoittaisi,
    että koko kohde ulottuu kuvan reunan yli. Muualla puolikasta ei tarvitse etsiä, mikä nopeuttaa
    hakua moninkertaisesti."""
    area_h, area_w = src_shape[:2]
    full_h, full_w = full_shape[:2]
    part_h, part_w = part_shape[:2]
    res_w, res_h = area_w - part_w + 1, area_h - part_h + 1
    strips = [
        (0, 0, min(dx, res_w), res_h),                              # kohde vasemman reunan yli
        (max(0, area_w - full_w + dx + 1), 0, res_w, res_h),        # oikean reunan yli
        (0, 0, res_w, min(dy, res_h)),                              # yläreunan yli
        (0, max(0, area_h - full_h + dy + 1), res_w, res_h),        # alareunan yli
    ]
    return [s for s in strips if s[2] > s[0] and s[3] > s[1]]


def match_area(src, tpl, area, threshold):
    """matchTemplate rajatulle alueelle. Palauttaa (xs, ys, pisteet) koko kuvan koordinaateissa tai None."""
    x0, y0, x1, y1 = area
    th, tw = tpl.shape[:2]
    res = cv2.matchTemplate(src[y0:y1 + th - 1, x0:x1 + tw - 1], tpl, cv2.TM_CCOEFF_NORMED)
    res = np.nan_to_num(res, nan=0.0, posinf=0.0, neginf=0.0)
    ys, xs = np.nonzero(res >= threshold)
    if len(ys) == 0:
        return None
    return xs + x0, ys + y0, res[ys, xs]


def find_matches(frame, targets, threshold, region=None, max_per_target=30, outer=None):
    """Etsii kohteet kuvasta. Palauttaa osumat ikkunan koordinaateissa.

    outer: näkyvän pelialueen rajat (x0, y0, x1, y1), jos region on vain osa siitä (esim. haku
    mobin ympäriltä). Puolikkaat hyväksytään vain, kun kohde ulottuu outer-alueen reunan yli.
    """
    ox = oy = 0
    if region:
        x, y, w, h = region
        frame = frame[y:y + h, x:x + w]
        ox, oy = x, y
    if outer is None:
        outer = (ox, oy, ox + frame.shape[1], oy + frame.shape[0])
    masks = {}
    small = None
    results = []
    for t in targets:
        if t.key_color:
            key = tuple(t.key_color)
            if key not in masks:
                masks[key] = color_mask(frame, t.key_color)
            src = masks[key]
        else:
            if small is None:
                small = cv2.resize(frame, None, fx=IMAGE_SCALE, fy=IMAGE_SCALE, interpolation=cv2.INTER_AREA)
            src = small
        full_h, full_w = t.image.shape[:2]
        # Ehdokkaat kokonaisen kohteen koordinaateissa (alkuperäinen resoluutio).
        cand_scores, cand_x, cand_y = [], [], []
        for part_index, (tpl, dx, dy) in enumerate(t.parts):
            th, tw = tpl.shape[:2]
            if src.shape[0] < th or src.shape[1] < tw:
                continue
            if part_index == 0:
                areas = [(0, 0, src.shape[1] - tw + 1, src.shape[0] - th + 1)]
            else:
                areas = edge_strips(src.shape, t.template.shape, tpl.shape, dx, dy)
            found = [match_area(src, tpl, area, threshold) for area in areas]
            found = [f for f in found if f is not None]
            if not found:
                continue
            xs = np.concatenate([f[0] for f in found])
            ys = np.concatenate([f[1] for f in found])
            scores = np.concatenate([f[2] for f in found])
            top = np.argsort(-scores)[:2000]
            fx = ((xs[top] - dx) / t.scale).astype(int) + ox
            fy = ((ys[top] - dy) / t.scale).astype(int) + oy
            sc = scores[top]
            if part_index > 0:
                # Puolikas kelpaa vain, jos koko kohde ulottuu pelialueen ulkopuolelle. Muuten
                # kokonaisen kuvan olisi pitänyt osua, ja puolikas on todennäköisesti väärä osuma.
                outside = ((fx < outer[0]) | (fy < outer[1]) |
                           (fx + full_w > outer[2]) | (fy + full_h > outer[3]))
                fx, fy, sc = fx[outside], fy[outside], sc[outside]
            cand_scores.append(sc)
            cand_x.append(fx)
            cand_y.append(fy)
        if not cand_scores:
            continue
        scores, xs, ys = np.concatenate(cand_scores), np.concatenate(cand_x), np.concatenate(cand_y)
        kept = []
        for i in np.argsort(-scores):
            px, py = int(xs[i]), int(ys[i])
            if all(abs(px - k.x) > full_w // 2 or abs(py - k.y) > full_h // 2 for k in kept):
                kept.append(Match(t.name, px, py, full_w, full_h, float(scores[i]), bool(t.key_color),
                                  t.click_offset))
                if len(kept) >= max_per_target:
                    break
        results.extend(kept)
    return results


# --- Seurattavan pelaajan nimi: väri saa vaihdella ------------------------------

SHAPE_MIN_BRIGHTNESS = 110
SHAPE_CANDIDATES = 8  # kuinka monen parhaan ehdokkaan väri ja muoto tarkistetaan


def name_shape(crop):
    """Tekee rajatusta nimestä kirjainten muodon (mustavalkoinen maski) tai None, jos tekstiä ei löydy."""
    px = crop.reshape(-1, 3)[crop.max(axis=2).reshape(-1) >= SHAPE_MIN_BRIGHTNESS]
    if len(px) < 10:
        return None
    color, _ = Counter(map(tuple, px.tolist())).most_common(1)[0]
    mask = color_mask(crop, color)
    ys, xs = np.nonzero(mask)
    if len(ys) < 10:
        return None
    return np.ascontiguousarray(mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1])


def find_name_shape(frame, shape, threshold, region=None):
    """Etsii nimen, jonka väriä ei tiedetä. Palauttaa parhaan osuman tai None.

    Kirkkauskuvasta haetaan ehdokkaat (itseisarvo: tumma teksti vaalealla pohjalla antaa negatiivisen
    tuloksen). Jokaisesta ehdokkaasta luetaan sen oma tekstin väri, ja kirjainten muotoa verrataan sillä.
    """
    ox = oy = 0
    if region:
        x, y, w, h = region
        frame = frame[y:y + h, x:x + w]
        ox, oy = x, y
    th, tw = shape.shape[:2]
    if frame.shape[0] < th or frame.shape[1] < tw:
        return None
    res = cv2.matchTemplate(frame.max(axis=2), shape, cv2.TM_CCOEFF_NORMED)
    res = np.abs(np.nan_to_num(res, nan=0.0, posinf=0.0, neginf=0.0))
    glyphs = shape > 0
    best = None
    for _ in range(SHAPE_CANDIDATES):
        _, _, _, (x, y) = cv2.minMaxLoc(res)
        res[max(0, y - th // 2):y + th // 2 + 1, max(0, x - tw // 2):x + tw // 2 + 1] = -1
        area = frame[y:y + th, x:x + tw]
        mask = color_mask(area, np.median(area[glyphs], axis=0))
        score = float(cv2.matchTemplate(mask, shape, cv2.TM_CCOEFF_NORMED)[0, 0])
        if score >= threshold and (best is None or score > best.score):
            best = Match("leader", x + ox, y + oy, tw, th, score)
    return best


# --- HP- ja stamina-palkki: kuvake ja värillinen palkki sen oikealla puolella -----

HP_HEART_SCORE = 0.85     # kuinka tarkasti sydämen pitää vastata mallikuvaa
HP_BAR_X, HP_BAR_Y = 16, 6  # palkin täytön alku ja rivi sydänkuvan vasemmasta yläkulmasta (px)
HP_BAR_WIDTH = 74         # luettavan rivin leveys (px)
HP_BAR_LEFT = 3           # palkista jää rivin vasemmalle puolelle (px); mitattu pelin luvuista
BAR_FULL = 76             # täyden palkin leveys (px), sama molemmissa palkeissa
STAMINA_MAX_DIFF = 20     # kuvakkeen kultapikselien suurin keskiero malliin (oikea 0, väärä paikka noin 50)
STAMINA_BAR_X, STAMINA_BAR_Y = 17, 9  # kuten HP_BAR_X, Y; täytön ensimmäinen pikseli on vaalea reuna, se ohitetaan
STAMINA_BAR_LEFT = 2      # kuten HP_BAR_LEFT


def find_hp_bar(frame, heart, near=None):
    """Sydänkuvakkeen paikka (x, y) ikkunassa tai None. near = edellinen paikka: katsotaan ensin siitä."""
    h, w = heart.shape[:2]
    if near:
        x, y = near
        area = frame[y:y + h, x:x + w]
        if area.shape == heart.shape and cv2.matchTemplate(area, heart, cv2.TM_CCOEFF_NORMED)[0, 0] >= HP_HEART_SCORE:
            return near
    res = cv2.matchTemplate(frame, heart, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv2.minMaxLoc(res)
    return (x, y) if score >= HP_HEART_SCORE else None


def find_stamina_bar(frame, icon, near=None):
    """Staminakuvakkeen paikka (x, y) tai None. Palkki leijuu pelimaailman päällä, joten verrataan vain
    kuvakkeen kultapikseleitä (mustat kohdat ohitetaan). Merellä palkkia ei ole."""
    h, w = icon.shape[:2]
    gold = icon.max(axis=2) > 60

    def fits(x, y):
        area = frame[y:y + h, x:x + w, :3]
        if area.shape[:2] != (h, w):
            return False
        diff = np.abs(area.astype(np.int16) - icon).max(axis=2)
        return diff[gold].mean() <= STAMINA_MAX_DIFF
    if near and fits(*near):
        return near
    if frame.shape[0] < h or frame.shape[1] < w:
        return None
    res = cv2.matchTemplate(cv2.cvtColor(frame[:, :, :3], cv2.COLOR_BGR2GRAY),
                            cv2.cvtColor(icon, cv2.COLOR_BGR2GRAY),
                            cv2.TM_SQDIFF, mask=gold.astype(np.uint8))
    _, _, (x, y), _ = cv2.minMaxLoc(res)
    return (x, y) if fits(x, y) else None


def hp_percent(frame, pos):
    """HP prosentteina (hahmon tai laivan); pos = sydämen paikka."""
    return bar_percent(frame, pos[0] + HP_BAR_X, pos[1] + HP_BAR_Y, HP_BAR_LEFT)


def stamina_percent(frame, pos):
    """Stamina prosentteina; pos = staminakuvakkeen paikka."""
    return bar_percent(frame, pos[0] + STAMINA_BAR_X, pos[1] + STAMINA_BAR_Y, STAMINA_BAR_LEFT)


def bar_percent(frame, x, y, left):
    """Palkin täyttö prosentteina. Täyttö on rivillä tasavärinen, joten lasketaan, kuinka pitkälle alun väri
    jatkuu; näin palkin läpi näkyvä peli tai muu täyttöväri ei haittaa."""
    row = frame[y, x:x + HP_BAR_WIDTH].astype(np.int16)
    if len(row) < HP_BAR_WIDTH:
        return None
    start = row[2]
    if start.max() < 120 or start.max() - start.min() < 60:
        return 0.0  # ei täyttöä edes alussa
    same = np.abs(row[2:] - start).max(axis=1) < 45
    filled = len(same) if same.all() else int(np.argmin(same))
    return min(100.0, 100.0 * (filled + 2 + left) / BAR_FULL)


# --- "Game Window" -paneeli: oma hahmo on sen keskellä ---------------------------

GAME_TITLE_SCORE = 0.8    # kuinka tarkasti otsikon "Game Window" pitää vastata mallikuvaa
GAME_BORDER_ROWS = 200    # kuinka pitkältä matkalta otsikon alta reunaviivat etsitään (px)
GAME_BORDER_FILL = 0.9    # reunasarakkeesta näin suuren osan pitää olla kultaa
CHARACTER_OFFSET = (15, -14)  # hahmon vartalon keskikohta paneelin keskeltä (px); mitattu, paneelin keskellä on vartalon reuna


def gold_mask(img):
    """Paneelien kultaiset reunaviivat."""
    b, g, r = (img[:, :, i].astype(np.int16) for i in range(3))
    return (r > 120) & (g > 90) & (b < 120) & (r - b > 50)


def find_game_view(frame, title):
    """Oman hahmon paikka (x, y): "Game Window" -paneelin keskikohta + CHARACTER_OFFSET, tai None jos paneelia ei löydy.
    Otsikko on paneelin yläreunan keskellä. Sivureunat ovat kultaisia pystyviivoja, jotka ovat yhtä kaukana
    otsikosta; pelimaailman keltaiset valot eivät ole symmetrisiä eivätkä yhtä pitkiä. Alareuna on kohta,
    johon vasen reunaviiva loppuu."""
    th, tw = title.shape[:2]
    if frame.shape[0] < th + GAME_BORDER_ROWS + 10 or frame.shape[1] < tw:
        return None
    _, score, _, (tx, ty) = cv2.minMaxLoc(cv2.matchTemplate(frame[:, :, :3], title, cv2.TM_CCOEFF_NORMED))
    if score < GAME_TITLE_SCORE:
        return None
    cx = tx + tw / 2
    top = ty + th + 5
    gold = gold_mask(frame[:, :, :3])
    cols = np.where(gold[top:top + GAME_BORDER_ROWS].mean(axis=0) >= GAME_BORDER_FILL)[0]
    lefts, rights = cols[cols < tx], cols[cols > tx + tw]
    pairs = [(r - l, l, r) for l in lefts for r in rights if abs(l + r - 2 * cx) <= 6]
    if not pairs:
        return None
    _, left, right = min(pairs)
    # Alareuna: vasen reunaviiva jatkuu (enintään 3 px aukkoja) otsikon alta alas asti.
    run = gold[top:, left]
    gaps = np.where(~run)[0]
    bottom = top + len(run)
    for i in range(len(gaps) - 3):
        if gaps[i + 3] - gaps[i] == 3:
            bottom = top + gaps[i]
            break
    return (int((left + right) / 2) + CHARACTER_OFFSET[0],
            int((max(0, ty - 2) + bottom) / 2) + CHARACTER_OFFSET[1])


# --- Valittu kohde: punaiset kulmasulkeet mobin ympärillä -----------------------

# Pelin kohdemerkki on neljä L-kulmaa tai lähes yhtenäinen suorakaide: punainen, valkoinen, punainen, punainen
# viiva rinnakkain (alareunassa ja oikeassa reunassa peilattuna). Punaisen sävy vaihtelee (r 173-206).
# Kulmat ovat usein hahmon, ruumiiden tai loitsujen peitossa, joten yksikin selvästi näkyvä sakara riittää:
# tätä raidoitusta ei muualla pelissä ole (ilman kohdetta paras osuma oli 0.42, oikealla sakaralla 1.0).
TARGET_ARM_LENGTH = 11   # tarkistettavan sakaran pituus pikseleinä
TARGET_ARM_SCORE = 0.8   # sakaran jokaisesta viivasta (punaiset ja valkoinen) näin suuri osa oikein


def _target_arms():
    """Neljä sakaraa (ylä, ala, vasen, oikea), kukin punaisena ja valkoisena osana."""
    arms = []
    for white_row in (1, 2):  # yläreunassa valkoinen on 2. viiva ulkoa, alareunassa peilattuna 3.
        red = np.ones((4, TARGET_ARM_LENGTH), np.float32)
        red[white_row] = 0
        white = 1 - red
        arms += [(red, white), (np.ascontiguousarray(red.T), np.ascontiguousarray(white.T))]
    return arms


TARGET_ARMS = _target_arms()


TARGET_SIDES = ("top", "left", "bottom", "right")   # TARGET_ARMS-järjestyksessä


def target_parts(frame):
    """Kohdemerkin näkyvät sakarat: {"top"|"left"|"bottom"|"right": (x0, y0, x1, y1)}; tyhjä, jos ei merkkiä."""
    b, g, r = (frame[:, :, i].astype(np.int16) for i in range(3))
    red = ((r >= 120) & (g <= 30) & (b <= 30)).astype(np.float32)
    # Nopea karsinta: sakarassa on vähintään 9 px pitkä punainen vaaka- tai pystyviiva.
    near = cv2.erode(red, np.ones((1, 9), np.uint8)) + cv2.erode(red, np.ones((9, 1), np.uint8))
    ys, xs = np.nonzero(near)
    if not len(xs):
        return {}
    x0, y0 = max(0, xs.min() - 15), max(0, ys.min() - 15)
    x1, y1 = xs.max() + 15, ys.max() + 15
    red = red[y0:y1, x0:x1]
    if min(red.shape) < TARGET_ARM_LENGTH:
        return {}
    white = ((r[y0:y1, x0:x1] > 200) & (g[y0:y1, x0:x1] > 200) & (b[y0:y1, x0:x1] > 200)).astype(np.float32)
    parts = {}
    for side, (red_part, white_part) in zip(TARGET_SIDES, TARGET_ARMS):
        score = np.minimum(cv2.matchTemplate(red, red_part, cv2.TM_CCORR) / red_part.sum(),
                           cv2.matchTemplate(white, white_part, cv2.TM_CCORR) / white_part.sum())
        hy, hx = np.nonzero(score >= TARGET_ARM_SCORE)
        if len(hx):
            h, w = red_part.shape
            parts[side] = (x0 + hx.min(), y0 + hy.min(), x0 + hx.max() + w, y0 + hy.max() + h)
    return parts


def target_box(frame):
    """Kohdemerkin rajaama alue (x0, y0, x1, y1) eli valitun mobin kohta, tai None, jos merkkiä ei näy.
    Alue lasketaan kaikista näkyvistä sakaroista, joten osittain peitetty merkki antaa pienemmän alueen."""
    parts = target_parts(frame)
    if not parts:
        return None
    return (min(p[0] for p in parts.values()), min(p[1] for p in parts.values()),
            max(p[2] for p in parts.values()), max(p[3] for p in parts.values()))


def target_point(frame):
    """Valitun mobin keskikohta (x, y) klikattavaksi tai None. Jos vain merkin ylä- tai alareuna näkyy (hahmo
    peittää loput), keskikohta arvioidaan leveydestä: merkki on suunnilleen yhtä korkea kuin leveä."""
    parts = target_parts(frame)
    if not parts:
        return None
    x0, y0 = min(p[0] for p in parts.values()), min(p[1] for p in parts.values())
    x1, y1 = max(p[2] for p in parts.values()), max(p[3] for p in parts.values())
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    w, h = x1 - x0, y1 - y0
    if h < w / 2:   # litteä kaistale: vain ylä- tai alakulmat näkyvät (kulmien pystysakarat ovat lyhyitä)
        if "bottom" in parts and "top" not in parts:
            cy = y1 - w // 2
        elif "top" in parts and "bottom" not in parts:
            cy = y0 + w // 2
    if w < h / 2:
        if "right" in parts and "left" not in parts:
            cx = x1 - h // 2
        elif "left" in parts and "right" not in parts:
            cx = x0 + h // 2
    return int(cx), int(cy)


def has_target(frame):
    """Onko pelissä valittu kohde, eli näkyykö punaisista kulmasulkeista ainakin yksi sakara."""
    return target_box(frame) is not None


# --- Riimupaneeli: maagin riimujen määrät ---------------------------------------

# Paneeli löytyy "Rune Slots:" -tekstistä. Paikat ovat kiinteässä ruudukossa tekstin oikealla puolella:
# ylärivillä paikat 1-4, alarivillä 5-8. Määrä on keskitetty riimun alle vaaleankeltaisin 5x7-numeroin
# (BGR 123, 255, 255), samalla fontilla kuin pikapalkin F1...F10.
RUNE_LABEL_SCORE = 0.85
RUNE_SLOT_PITCH = 35
RUNE_ROWS = ((126.5, -24), (91.5, 13))   # (ensimmäisen paikan numeron keskikohta x, numerorivin yläreuna y)
RUNE_SLOTS_PER_ROW = 4                   # tekstin vasemmasta yläkulmasta mitattuna
RUNE_DIGIT_MAX_DIFF = 4                  # numeron 35 pikselistä näin moni saa poiketa mallista
RUNE_DIGITS = {
    0: ".###. #...# #...# #...# #...# #...# .###.",
    1: "..#.. ###.. ..#.. ..#.. ..#.. ..#.. #####",
    2: ".###. #...# ....# ...#. ..#.. .#... #####",
    3: ".###. #...# ....# ..##. ....# #...# .###.",
    4: "...#. ..##. .#.#. #..#. ##### ...#. ...#.",
    5: "##### #.... ####. ....# ....# #...# .###.",
    6: "..##. .#... #.... ####. #...# #...# .###.",
    7: "##### ....# ...#. ...#. ..#.. ..#.. .#...",
    8: ".###. #...# #...# .###. #...# #...# .###.",
    9: ".###. #...# #...# .#### ....# ...#. .##..",
}
RUNE_DIGIT_MASKS = {d: np.array([[c == "#" for c in row] for row in text.split()]) for d, text in RUNE_DIGITS.items()}


def rune_digit_pixels(img):
    b, g, r = (img[:, :, i].astype(np.int16) for i in range(3))
    return (np.abs(b - 123) <= 20) & (g >= 235) & (r >= 235)


def find_rune_panel(frame, label, near=None):
    """"Rune Slots:" -tekstin vasen yläkulma (x, y) tai None, jos riimupaneeli ei ole näkyvissä."""
    img = frame[:, :, :3]
    lh, lw = label.shape[:2]
    if near:
        x, y = near
        if 0 <= x and 0 <= y and y + lh <= img.shape[0] and x + lw <= img.shape[1]:
            s = cv2.matchTemplate(img[y:y + lh, x:x + lw], label, cv2.TM_CCOEFF_NORMED)
            if s.max() >= RUNE_LABEL_SCORE:
                return near
    s = cv2.matchTemplate(img, label, cv2.TM_CCOEFF_NORMED)
    _, score, _, loc = cv2.minMaxLoc(s)
    return loc if score >= RUNE_LABEL_SCORE else None


def read_rune_number(mask):
    """Yhden paikan määrä numerorivin maskista: 0, jos numeroa ei ole (paikka tyhjä), None, jos ei saa selvää."""
    cols = np.nonzero(mask.any(axis=0))[0]
    if not len(cols):
        return 0
    value, x = 0, cols[0]
    while x < mask.shape[1] and mask[:, x:x + 5].any():
        cell = np.zeros((7, 5), bool)
        part = mask[:, x:x + 5]
        cell[:, :part.shape[1]] = part
        diffs = {d: int((cell != m).sum()) for d, m in RUNE_DIGIT_MASKS.items()}
        digit = min(diffs, key=diffs.get)
        if diffs[digit] > RUNE_DIGIT_MAX_DIFF:
            return None
        value, x = value * 10 + digit, x + 6
    return value


def read_runes(frame, pos):
    """Riimupaikkojen 1-8 määrät listana (0 = tyhjä paikka, None = ei saa selvää). Palauttaa None, jos
    yhdessäkään paikassa ei ole riimun määrää: silloin paneeli on toisen hahmon kapea versio (esim.
    "Rune Slots: 0", valkoiset numerot) eikä tyhjiä paikkoja saa täyttää."""
    img = frame[:, :, :3]
    values = []
    for first_x, top in RUNE_ROWS:
        for k in range(RUNE_SLOTS_PER_ROW):
            cx, y = int(pos[0] + first_x + k * RUNE_SLOT_PITCH), pos[1] + top
            if y < 0 or cx - 15 < 0 or y + 7 > img.shape[0] or cx + 15 > img.shape[1]:
                values.append(None)
                continue
            values.append(read_rune_number(rune_digit_pixels(img[y:y + 7, cx - 15:cx + 15])))
    return values if any(values) else None


# --- Kursori: onko loitsu valittuna? --------------------------------------------

# Peli piirtää kursorin itse, joten se näkyy taustakuvassa viimeisimmän hiiriviestin kohdalla. Ilman loitsua
# kursori on vihreä nuoli (8 suuntaa, eri kokoja), valitulla loitsulla tähtäin: neljä nuolenkärkeä keskellä
# olevaa plussaa kohti. Molemmat ovat puhdasta vihreää (vain G-kanava) mustalla reunuksella.
SPELL_CURSOR_SCORE = 0.8   # tähtäimen vihreistä pikseleistä osuttava osa, vähennettynä vihreällä reunuksessa
ARROW_MIN_AREA = 60        # nuolen vihreä alue on 84-151 px; tekstin kirjaimet ovat enintään ~35 px
ARROW_MIN_SIDE = 10        # palkit ovat 1 px korkeita
ARROW_MAX_AREA = 300       # isommat vihreät alueet eivät ole kursori
ARROW_MAX_SIDE = 32
ARROW_MIN_FILL = 0.3       # nuoli on umpinainen: osuus rajaavasta suorakaiteesta
ARROW_MIN_OUTLINE = 0.6    # nuolta ympäröivistä pikseleistä näin suuri osa on mustaa reunusta


def cursor_green(img):
    b, g, r = (img[:, :, i].astype(np.int16) for i in range(3))
    return (b <= 10) & (r <= 10) & (g >= 120)


def spell_cursor_parts(template):
    """Tähtäinkuvasta vihreät pikselit ja niiden musta reunus (molemmat float32-maskeina)."""
    green = cursor_green(template)
    outline = cv2.dilate(green.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & ~green
    return green.astype(np.float32), outline.astype(np.float32)


def spell_cursor(frame, template):
    """True: kursori on loitsun tähtäin (loitsu valittu). False: kursori on vihreä nuoli (ei loitsua).
    None: kumpaakaan ei näy (kursori ikkunan ulkopuolella tai muun näköinen), jolloin ei tiedetä."""
    img = frame[:, :, :3]
    green = cursor_green(img)
    if not green.any():
        return None
    g = green.astype(np.float32)
    part, ring = template
    score = cv2.matchTemplate(g, part, cv2.TM_CCORR) / part.sum() - cv2.matchTemplate(g, ring, cv2.TM_CCORR) / ring.sum()
    if score.max() >= SPELL_CURSOR_SCORE:
        return True
    n, labels, stats, _ = cv2.connectedComponentsWithStats(green.astype(np.uint8), 8)
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if not ARROW_MIN_AREA <= area <= ARROW_MAX_AREA or min(w, h) < ARROW_MIN_SIDE or max(w, h) > ARROW_MAX_SIDE \
                or area < ARROW_MIN_FILL * w * h:
            continue
        x0, y0 = max(0, x - 2), max(0, y - 2)
        blob = (labels[y0:y + h + 2, x0:x + w + 2] == i).astype(np.uint8)
        around = cv2.dilate(blob, np.ones((3, 3), np.uint8)).astype(bool) & ~blob.astype(bool)
        dark = img[y0:y + h + 2, x0:x + w + 2].max(axis=2) < 40
        if (dark & around).sum() >= ARROW_MIN_OUTLINE * around.sum():
            return False
    return None


# --- COMBAT-loki: onko oma hyökkäys käynnissä? -------------------------------

# Oma damage näkyy COMBAT-lokissa vihreänä, mobin damage punaisena. Sävy vaihtelee (esim. (0,255,0)
# ja (0,189,24) BGR), joten väri tunnistetaan sävyn eikä tarkan arvon perusteella.
COMBAT_LINE_HEIGHT = 14  # rivin korkeus pikseleinä
# Oma osumarivi voi jatkua toiselle riville ilman vihreää, joten vihreää haetaan alimmilta riveiltä.
COMBAT_OWN_ROWS = 3


def green_pixels(img):
    b, g, r = (img[:, :, i].astype(np.int16) for i in range(3))
    return (g >= 150) & (g - r >= 100) & (g - b >= 100)


def red_pixels(img):
    b, g, r = (img[:, :, i].astype(np.int16) for i in range(3))
    return (r >= 200) & (r - g >= 110) & (r - b >= 110)


def combat_last_line(frame, region):
    """Lukee COMBAT-lokin uusimmat rivit.

    Palauttaa (oma_osuma, mobin_osuma, tunniste): oma_osuma on True, jos alimmilla riveillä on omaa
    vihreää damagea, ja mobin_osuma, jos alimmalla rivillä on punaista eikä vihreää näy. Tunniste
    muuttuu, kun lokiin tulee uusi rivi, joten saman rivin näkeminen uudelleen ei tarkoita uutta
    osumaa. Tyhjällä lokilla (False, False, None).
    """
    roi, text, bottom = log_bottom(frame, region)
    if bottom is None:
        return False, False, None
    rows = roi[max(0, bottom - COMBAT_LINE_HEIGHT * COMBAT_OWN_ROWS):bottom]
    last = roi[max(0, bottom - COMBAT_LINE_HEIGHT):bottom]
    own = green_pixels(rows).sum() >= 15
    hostile = not own and red_pixels(last).sum() >= 15
    return bool(own), bool(hostile), hash(text[max(0, bottom - COMBAT_LINE_HEIGHT * COMBAT_OWN_ROWS):bottom].tobytes())


def log_bottom(frame, region):
    """Lokipaneelin alimman tekstirivin alareuna. Palauttaa (rajattu kuva, tekstipikselit, alareuna tai None)."""
    x, y, w, h = region
    roi = frame[y:y + h, x:x + w]
    if roi.size == 0:
        return roi, None, None
    text = roi.max(axis=2) > 120  # kirkkaat pikselit = tekstiä tummalla pohjalla
    # Lähes koko korkeudelta kirkas sarake on paneelin pystyreuna tai vierityspalkki, ei tekstiä.
    text[:, text.mean(axis=0) > 0.6] = False
    counts = text.sum(axis=1)
    # Lähes koko levyinen kirkas viiva on ikkunan reuna: sen alla on jo toisen ikkunan tekstiä,
    # jos rajaus meni vähän yli. Otetaan huomioon vain ensimmäistä tekstin alla olevaa reunaa ylempi osa.
    for b in np.nonzero(counts > 0.6 * w)[0]:
        if (counts[:b] >= 2).any():
            counts = counts[:b]
            break
    counts = np.where(counts > 0.6 * w, 0, counts)
    rows = np.nonzero(counts >= 2)[0]
    # Alin tekstirivi: yhtenäinen rivijakso, joka on vähintään 3 px korkea. Matalammat ovat
    # reunakoristeita tai irrallisia alaviivoja, eivät tekstiä.
    bottom = None
    end = len(rows) - 1
    while end >= 0:
        start = end
        while start > 0 and rows[start - 1] == rows[start] - 1:
            start -= 1
        if rows[end] - rows[start] >= 2:
            bottom = rows[end] + 1
            break
        end = start - 1
    return roi, text, bottom


# --- Louhinta: kartta ja louhinnan viestit ------------------------------------

MINE_LINE_HEIGHT = 16      # viestirivin korkeus
MINE_LINE_BELOW = 3        # näin monta riviä löydetyn alarajan alta (ohuet alaviivat)
MINE_MESSAGE_SCORE = 0.75  # kuinka tarkasti punaisen viestin muodon pitää vastata


def mining_log(frame, region, messages):
    """Lukee lokin uusimman rivin louhinnan kannalta. messages = {nimi: (tekstin maski, "red"/"green")}.

    Palauttaa (laji, tunniste): laji on viestin nimi (esim. "nothing", "prompt"), "red" muulle punaiselle
    riville, "green" muulle vihreälle (esim. "You have mined ...") tai "other" (esim. "You begin to mine...").
    Tunniste muuttuu, kun lokiin tulee uusi rivi.
    """
    roi, text, bottom = log_bottom(frame, region)
    if bottom is None:
        return None, None
    # Rivin teksti on noin 13 px korkea; edellisen rivin alaosa ei saa tulla mukaan. Ohuet alaviivat
    # (p, y, g - esim. "chop") jäävät usein alarajan alle, joten otetaan muutama rivi alempaakin.
    top = max(0, bottom - MINE_LINE_HEIGHT + 1)
    line = roi[top:bottom + MINE_LINE_BELOW + 1]
    # Koko paneelin teksti: samanlaiset peräkkäiset rivit ("Where would you like to mine?") muuttavat
    # silti tunnistetta, koska vanhemmat rivit vierivät ylöspäin.
    key = hash(text[:bottom].tobytes())
    for color, pixels in (("green", green_pixels), ("red", red_pixels)):
        found = pixels(line)
        found[:max(0, (bottom - top) - 13)] = False  # ylimmät rivit ovat edellisen rivin alaviivoja
        if found.sum() < 15:
            continue
        mask = found.astype(np.uint8) * 255
        for name, (tmpl, tcolor) in messages.items():
            th, tw = tmpl.shape[:2]
            if tcolor == color and mask.shape[0] >= th and mask.shape[1] >= tw:
                if cv2.matchTemplate(mask, tmpl, cv2.TM_CCOEFF_NORMED).max() >= MINE_MESSAGE_SCORE:
                    return name, key
        return color, key
    return "other", key


def find_marker(img):
    """Oma merkki kartalla (pieni kirkasvärinen risti mustassa ruudussa, lähellä keskikohtaa).
    Palauttaa (x, y) tai None. Keltaiset W-merkit ohitetaan."""
    c = img.astype(np.int16)
    b, g, r = c[:, :, 0], c[:, :, 1], c[:, :, 2]
    marker = (((c.max(axis=2) - c.min(axis=2)) > 120) & ~((r > 150) & (g > 150) & (b < 120))).astype(np.uint8)
    n, labels, stats, cents = cv2.connectedComponentsWithStats(marker)
    h, w = marker.shape
    best = None
    for i in range(1, n):
        if 3 <= stats[i, cv2.CC_STAT_AREA] <= 60:
            d = math.hypot(cents[i][0] - w / 2, cents[i][1] - h / 2)
            if d <= 40 and (best is None or d < best[0]):
                best = (d, int(round(cents[i][0])), int(round(cents[i][1])))
    return best[1:] if best else None


def remove_map_icons(img):
    """Peittää kartan pienet kuvakkeet (oma merkki, W-merkit) ympäristön värillä: niiden tumma reunus
    näyttäisi muuten kiveltä."""
    c = img.astype(np.int16)
    saturated = ((c.max(axis=2) - c.min(axis=2)) > 120).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(saturated)
    big = np.nonzero(stats[:, cv2.CC_STAT_AREA] > 150)[0]
    saturated[np.isin(labels, big)] = 0
    if not saturated.any():
        return img
    mask = cv2.dilate(saturated, np.ones((5, 5), np.uint8))
    return cv2.inpaint(img, mask, 3, cv2.INPAINT_TELEA)


def map_terrain(img):
    """Kartasta kivi (harmaa, rakeinen) ja kuljettava maa. Palauttaa (kivi, kuljettava) bool-taulukkoina.

    Kivi tunnistetaan neutraalin harmaasta sävystä ja hienojakoisesta rakeisuudesta: lumi on vaaleaa
    ja tasaista, vesi sinistä, ja kaupungin muurit ovat tasaisempia.
    """
    img = remove_map_icons(img)
    g = img.max(axis=2).astype(np.float32)
    c = img.astype(np.int16)
    neutral = ((np.abs(c[:, :, 0] - c[:, :, 2]) < 20) & (np.abs(c[:, :, 1] - c[:, :, 2]) < 20)).astype(np.float32)
    k = (9, 9)
    mean = cv2.blur(g, k)
    grain = cv2.blur(np.abs(g - cv2.blur(g, (3, 3))), k)
    rock = ((mean > 85) & (mean < 175) & (grain > 22) & (cv2.blur(neutral, k) > 0.8)).astype(np.uint8)
    rock = cv2.morphologyEx(rock, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(rock)
    small = np.nonzero(stats[:, cv2.CC_STAT_AREA] < 40)[0]
    rock[np.isin(labels, small)] = 0
    water = (c[:, :, 0] - c[:, :, 2] > 25) & (c[:, :, 0] > c[:, :, 1])
    dark = g < 35  # kartan ulkopuoli tai tutkimaton alue
    walk = ~rock.astype(bool) & ~cv2.dilate(water.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & ~dark
    return rock.astype(bool), walk


DIRECTIONS8 = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]


def map_route(rock, walk, center, blocked, radius=80, step=4, goal_at=None, corridor=None):
    """Lähin kiven vieressä oleva paikka, johon pääsee kävellen (leveyshaku kartalla).

    blocked = paikat, joita ei valita kohteeksi (jo louhitut). goal_at = (x, y): reitti tähän pisteeseen
    (2 px tarkkuudella) kiven sijaan. Palauttaa (kohde, välietappi, matka) tai None: välietappi on reitin
    piste noin step px päässä, ja sitä kohti liikutaan. corridor = kävellään vain enintään näin kaukana
    kivestä, jolloin reitti seuraa vuoren muotoa.
    """
    cx, cy = center
    h, w = walk.shape
    x0, y0, x1, y1 = max(0, cx - radius), max(0, cy - radius), min(w, cx + radius + 1), min(h, cy + radius + 1)
    wk = walk[y0:y1, x0:x1].copy()
    near = cv2.dilate(rock.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)[y0:y1, x0:x1]
    sx, sy = cx - x0, cy - y0
    if corridor:
        k = 2 * corridor + 1
        wk &= cv2.dilate(rock.astype(np.uint8), np.ones((k, k), np.uint8)).astype(bool)[y0:y1, x0:x1]
        wk[max(0, sy - 3):sy + 4, max(0, sx - 3):sx + 4] = True
    wk[max(0, sy - 2):sy + 3, max(0, sx - 2):sx + 3] = True  # oma merkki peittää maaston
    hh, ww = wk.shape
    if goal_at is None:
        goal = near & wk & ~blocked[y0:y1, x0:x1]
    else:
        gx, gy = int(round(goal_at[0])) - x0, int(round(goal_at[1])) - y0
        if not (0 <= gx < ww and 0 <= gy < hh):
            return None
        goal = np.zeros_like(wk)
        goal[max(0, gy - 2):gy + 3, max(0, gx - 2):gx + 3] = True
        wk |= goal  # kohde voi olla oman merkin alla tai kartan tulkinta voi heittää pikselin
    parent = np.full(hh * ww, -1, np.int32)
    dist = np.full(hh * ww, -1, np.int32)
    start = sy * ww + sx
    dist[start] = 0
    queue = deque([start])
    flat_walk, flat_goal = wk.reshape(-1), goal.reshape(-1)
    found = None
    while queue:
        i = queue.popleft()
        if flat_goal[i]:
            found = i
            break
        y, x = divmod(i, ww)
        for dx, dy in DIRECTIONS8:
            nx, ny = x + dx, y + dy
            if 0 <= nx < ww and 0 <= ny < hh:
                j = ny * ww + nx
                # Vinottain vain, jos kulmaa ei leikata: kiven kulmaan hahmo jäisi kiinni.
                if dx and dy and not (flat_walk[y * ww + nx] and flat_walk[ny * ww + x]):
                    continue
                if dist[j] < 0 and flat_walk[j]:
                    dist[j] = dist[i] + 1
                    parent[j] = i
                    queue.append(j)
    if found is None:
        return None
    way = found
    while dist[way] > step:
        way = parent[way]
    ty, tx = divmod(found, ww)
    wy, wx = divmod(way, ww)
    return (tx + x0, ty + y0), (wx + x0, wy + y0), int(dist[found])


def distance_field(walk, goal, radius=3, until=None):
    """Kävelymatka (askelina) jokaisesta kartan kohdasta kohteeseen goal = (x, y); -1 = ei pääse.
    Lasketaan kerran kohdetta kohti, minkä jälkeen reitti seurataan descend()-funktiolla.
    until = (x, y): laskenta lopetetaan vähän sen jälkeen, kun tämä kohta (oma paikka) on saavutettu."""
    h, w = walk.shape
    gx, gy = int(round(goal[0])), int(round(goal[1]))
    passable = walk.copy()
    passable[max(0, gy - radius):gy + radius + 1, max(0, gx - radius):gx + radius + 1] = True  # kivi itse voi olla kohde
    reached = np.zeros((h, w), np.uint8)
    reached[max(0, gy - radius):gy + radius + 1, max(0, gx - radius):gx + radius + 1] = 1
    reached &= passable.astype(np.uint8)
    dist = np.where(reached > 0, 0, -1).astype(np.int32)
    cross = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))  # vain suoraan: ei leikata kiven kulmia
    pas = passable.astype(np.uint8)
    ux = uy = None
    if until is not None:
        ux, uy = int(round(until[0])), int(round(until[1]))
        if not (0 <= ux < w and 0 <= uy < h):
            ux = None
    d = 0
    found_at = None
    while True:
        grown = cv2.dilate(reached, cross) & pas & (1 - reached)
        if not grown.any():
            break
        d += 1
        dist[grown > 0] = d
        reached |= grown
        if ux is not None and found_at is None and (dist[max(0, uy - 3):uy + 4, max(0, ux - 3):ux + 4] >= 0).any():
            found_at = d
        if found_at is not None and d >= found_at + 40:  # vähän yli: seuranta toimii, vaikka hahmo poikkeaa reitiltä
            break
    return dist


def descend(dist, start, steps=4):
    """Seuraava välietappi kohti kohdetta: kuljetaan etäisyyskentässä alamäkeen steps askelta.
    Palauttaa (x, y, matka) tai None, jos lähtöpaikasta ei pääse kohteeseen."""
    h, w = dist.shape
    x, y = int(round(start[0])), int(round(start[1]))
    if not (0 <= x < w and 0 <= y < h):
        return None
    if dist[y, x] < 0:
        # Oma paikka voi osua kiven reunaan (kartan tarkkuus): lähin kohta, josta pääsee.
        ys, xs = np.nonzero(dist[max(0, y - 3):y + 4, max(0, x - 3):x + 4] >= 0)
        if len(xs) == 0:
            return None
        i = int(np.argmin((xs + max(0, x - 3) - x) ** 2 + (ys + max(0, y - 3) - y) ** 2))
        x, y = int(xs[i]) + max(0, x - 3), int(ys[i]) + max(0, y - 3)
    total = int(dist[y, x])
    for _ in range(steps):
        best = None
        for dx, dy in DIRECTIONS8:
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h and 0 <= dist[ny, nx] < dist[y, x]:
                if best is None or dist[ny, nx] < best[0]:
                    best = (dist[ny, nx], nx, ny)
        if best is None:
            break
        x, y = best[1], best[2]
    return x, y, total


LOCATE_SCORE = 0.5  # kuinka hyvin kartan pitää vastata tallennettua karttaa


def locate_on_map(ref, cur, center, half=(60, 45)):
    """Oman hahmon paikka tallennetulla kartalla (ref): haetaan nykyisen kartan keskiosa ref-kuvasta.

    ref ja cur ovat karttakuvia, joista kuvakkeet on poistettu (remove_map_icons). center = oma merkki
    nykyisellä kartalla. Palauttaa (x, y) ref-kuvan koordinaateissa tai None, jos kohtaa ei löydy.
    """
    hw, hh = half
    cx, cy = center
    x0, y0 = max(0, cx - hw), max(0, cy - hh)
    patch = cur[y0:cy + hh, x0:cx + hw]
    if patch.shape[0] < 20 or patch.shape[1] < 20:
        return None
    # Reunat laajennetaan, jotta paikka löytyy myös tallennetun kartan reunalta (osa palasta sen ulkopuolella).
    ph, pw = patch.shape[:2]
    padded = cv2.copyMakeBorder(ref, ph // 2, ph // 2, pw // 2, pw // 2, cv2.BORDER_REPLICATE)
    res = cv2.matchTemplate(padded, patch, cv2.TM_CCOEFF_NORMED)
    _, score, _, (mx, my) = cv2.minMaxLoc(res)
    if score < LOCATE_SCORE:
        return None
    return mx - pw // 2 + (cx - x0), my - ph // 2 + (cy - y0)


def map_shift(prev, cur):
    """Kuinka paljon kartan sisältö siirtyi (dx, dy) ja kuinka varma tulos on (0-1)."""
    if prev is None or prev.shape != cur.shape:
        return 0.0, 0.0, 0.0
    a = cv2.cvtColor(prev, cv2.COLOR_BGR2GRAY).astype(np.float32)
    b = cv2.cvtColor(cur, cv2.COLOR_BGR2GRAY).astype(np.float32)
    win = cv2.createHanningWindow(a.shape[::-1], cv2.CV_32F)
    (dx, dy), response = cv2.phaseCorrelate(a, b, win)
    return dx, dy, response


VIEW_SCALE = 0.25  # pelinäkymän vierityksen mittaus pienennetystä kuvasta (nopea, n. 1 ms)


def view_small(frame, region=None):
    """Pienennetty harmaa pelinäkymä vierityksen mittaamista varten."""
    if region:
        x, y, w, h = region
        frame = frame[y:y + h, x:x + w]
    g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, None, fx=VIEW_SCALE, fy=VIEW_SCALE, interpolation=cv2.INTER_AREA).astype(np.float32)


def view_shift(prev, cur):
    """Kuinka paljon pelinäkymän sisältö siirtyi (dx, dy; px täysikokoisena). Oma hahmo liikkui
    vastakkaiseen suuntaan. Nollan lähellä oleva tulos ei ole varma (paikallaan olevat kohteet voivat
    peittää vierityksen), mutta selvä siirtymä on luotettava."""
    if prev is None or prev.shape != cur.shape:
        return 0.0, 0.0
    win = cv2.createHanningWindow(cur.shape[::-1], cv2.CV_32F)
    (dx, dy), _ = cv2.phaseCorrelate(prev, cur, win)
    return dx / VIEW_SCALE, dy / VIEW_SCALE


def draw_matches(frame, matches, region=None, chosen=None, click_point=None):
    img = frame.copy()
    if region:
        x, y, w, h = region
        cv2.rectangle(img, (x, y), (x + w, y + h), (255, 160, 0), 2)
    for m in matches:
        color = (0, 255, 255) if m is chosen else (0, 255, 0)
        cv2.rectangle(img, (m.x, m.y), (m.x + m.w, m.y + m.h), color, 2)
        cv2.putText(img, f"{m.score:.2f}", (m.x, m.y - 3),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1, cv2.LINE_AA)
    if click_point:
        cv2.drawMarker(img, click_point, (0, 255, 255), cv2.MARKER_CROSS, 16, 2)
    return img


# ---------------------------------------------------------------------------
# Tiedostot (cv2.imread/imwrite eivät tue ääkkösiä poluissa, siksi imencode/imdecode)
# ---------------------------------------------------------------------------

def save_png(path, img):
    ok, data = cv2.imencode(".png", img)
    if not ok:
        raise OSError(f"couldn't encode the picture for {path}")
    data.tofile(str(path))


def load_png(path):
    return cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
