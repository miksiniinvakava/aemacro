"""Piirtää AeMacroFriendin kuvakkeen (kilpi ja ristikkäiset miekat) tiedostoon assets/icon.ico.

Ajetaan build.bat:ssa ennen exejen rakentamista.
"""

import struct
from pathlib import Path

import cv2
import numpy as np

SIZE = 1024  # piirretään isona ja pienennetään, jolloin reunat ovat pehmeät
OUT = Path(__file__).resolve().parent / "assets" / "icon.ico"

LEATHER = (24, 43, 61, 255)    # BGRA
DARK = (11, 17, 23, 255)
GOLD = (65, 164, 217, 255)
STEEL = (215, 222, 228, 255)
STEEL_SHADE = (150, 160, 168, 255)
GRIP = (30, 55, 90, 255)


def rotate(points, angle, center):
    a = np.deg2rad(angle)
    rot = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    return (np.asarray(points, float) @ rot.T + center).astype(np.int32)


def sword(img, angle, center):
    """Miekka kärki ylöspäin paikallisissa koordinaateissa, käännettynä kulmaan angle."""
    blade = [(-34, 250), (34, 250), (34, -300), (0, -380), (-34, -300)]
    ridge = [(-6, 250), (6, 250), (6, -320), (0, -350), (-6, -320)]
    guard = [(-140, 250), (140, 250), (140, 300), (-140, 300)]
    grip = [(-24, 300), (24, 300), (24, 420), (-24, 420)]
    cv2.fillPoly(img, [rotate(blade, angle, center)], STEEL, cv2.LINE_AA)
    cv2.fillPoly(img, [rotate(ridge, angle, center)], STEEL_SHADE, cv2.LINE_AA)
    cv2.polylines(img, [rotate(blade, angle, center)], True, DARK, 10, cv2.LINE_AA)
    cv2.fillPoly(img, [rotate(guard, angle, center)], GOLD, cv2.LINE_AA)
    cv2.polylines(img, [rotate(guard, angle, center)], True, DARK, 10, cv2.LINE_AA)
    cv2.fillPoly(img, [rotate(grip, angle, center)], GRIP, cv2.LINE_AA)
    cv2.polylines(img, [rotate(grip, angle, center)], True, DARK, 8, cv2.LINE_AA)
    pommel = rotate([(0, 460)], angle, center)[0]
    cv2.circle(img, tuple(int(v) for v in pommel), 48, GOLD, -1, cv2.LINE_AA)
    cv2.circle(img, tuple(int(v) for v in pommel), 48, DARK, 10, cv2.LINE_AA)


def draw():
    img = np.zeros((SIZE, SIZE, 4), np.uint8)
    # Kilpi (heater shield)
    shield = np.array([(150, 120), (874, 120), (874, 480), (820, 680), (512, 960), (204, 680), (150, 480)], np.int32)
    cv2.fillPoly(img, [shield], LEATHER, cv2.LINE_AA)
    cv2.polylines(img, [shield], True, GOLD, 44, cv2.LINE_AA)
    inner = ((shield - (512, 520)) * 0.84 + (512, 520)).astype(np.int32)
    cv2.polylines(img, [inner], True, (40, 90, 130, 255), 10, cv2.LINE_AA)
    # Ristikkäiset miekat
    center = np.array([512, 500])
    sword(img, -40, center)
    sword(img, 40, center)
    return img


def png_bytes(img):
    return cv2.imencode(".png", img)[1].tobytes()


def bmp_bytes(img):
    """ICO:n BMP-muoto (32-bit BGRA, rivit alhaalta ylös, tyhjä AND-maski) pienille koille."""
    h, w = img.shape[:2]
    header = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    mask_row = ((w + 31) // 32) * 4
    return header + img[::-1].tobytes() + b"\x00" * (mask_row * h)


def main():
    big = draw()
    entries = []
    for s in (16, 24, 32, 48, 64, 256):
        small = cv2.resize(big, (s, s), interpolation=cv2.INTER_AREA)
        entries.append((s, png_bytes(small) if s >= 64 else bmp_bytes(small)))
    OUT.parent.mkdir(exist_ok=True)
    offset = 6 + 16 * len(entries)
    data = struct.pack("<HHH", 0, 1, len(entries))
    for s, blob in entries:
        data += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    data += b"".join(blob for _, blob in entries)
    OUT.write_bytes(data)
    cv2.imwrite(str(OUT.with_suffix(".png")), cv2.resize(big, (256, 256), interpolation=cv2.INTER_AREA))
    print(f"Icon saved: {OUT}")


if __name__ == "__main__":
    main()
