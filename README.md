# AeMacroFriend

A Windows helper for the MMORPG Ashen Empires. It controls several game windows at once, in the background,
without taking over your mouse.

- **Hunting:** finds mobs by their name or picture and attacks them.
- **Following:** one character walks after a leader, also on boats.
- **Macros:** record and replay key presses and clicks.
- **Timed keys:** presses hotbar keys on a timer, optionally only when HP or stamina is low, for bandages,
  or only when you have no target.
- **Gathering:** mines rocks or chops trees inside an area you draw on the in-game map.

The Guide tab in the program explains how to use each part.

## Download

Get `AeMacroFriend.zip` from the [Releases](../../releases) page, extract it into its own folder (for example
`C:\Games\AeMacroFriend`) and run `AeMacroFriend Launcher.exe`. See [README_release.txt](README_release.txt) for
details and for updating from an earlier version.

## Building from source

Needs Windows and Python 3.

```
pip install -r requirements.txt
build.bat
```

`build.bat` makes both exes in `dist\`, a desktop shortcut, and the shareable zip in `release\`.
To run without building: `python main.py`.

## Documentation

- [CHANGELOG.md](CHANGELOG.md): version history
- [ARCHITECTURE.md](ARCHITECTURE.md): how the code is organised

## Fair play

Automating gameplay may be against the game's rules and can get an account banned. Check the rules of the game
first. You use this program at your own risk.
