# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[('assets/icon.ico', 'assets'), ('assets/icon.png', 'assets'), ('assets/hp_heart.png', 'assets'), ('assets/stamina_icon.png', 'assets'), ('assets/game_window_title.png', 'assets'), ('assets/rune_slots_label.png', 'assets'), ('assets/spell_cursor.png', 'assets'), ('assets/mining_nothing.png', 'assets'), ('assets/mining_cannot.png', 'assets'), ('assets/mining_prompt.png', 'assets'), ('assets/chop_nothing.png', 'assets'), ('assets/chop_prompt.png', 'assets'), ('assets/chop_cannot.png', 'assets')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# Ohjelma ei käsittele videoita, joten OpenCV:n ffmpeg-kirjasto on turhaa painoa (31 Mt purettuna).
a.binaries = [b for b in a.binaries if 'opencv_videoio_ffmpeg' not in b[0]]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='AeMacroFriend',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/icon.ico'],
)
