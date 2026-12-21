@echo off
rem Rakentaa AeMacroFriendin, kaynnistimen, pikakuvakkeen ja jaettavan zip-paketin.
python make_icon.py
python -m PyInstaller --noconfirm AeMacroFriend.spec
python -m PyInstaller --noconfirm --onefile --windowed --name "AeMacroFriend Launcher" --icon assets\icon.ico --add-data "assets\icon.ico;assets" launcher.py
powershell -NoProfile -ExecutionPolicy Bypass -File make_shortcut.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File make_release.ps1
