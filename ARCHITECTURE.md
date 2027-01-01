# AeMacroFriend – architecture

AeMacroFriend is a Windows desktop tool for the MMORPG Ashen Empires. It can control several game
windows at once, in the background, without moving the real mouse:

- **Hunting:** finds mobs on screen by their name text or picture and clicks them, optionally as a
  leader/follower group.
- **Following:** walks a character after a leader by finding the leader's name on screen.
- **Macros:** records and replays key presses and clicks.
- **Timed keys:** presses hotbar keys (heals, totems) every N seconds.
- **Gathering:** mines rocks or chops trees inside an area drawn on the in-game map, reading the
  chat to know when a spot is empty.

It is written in Python (tkinter, OpenCV, NumPy, pynput, ctypes/Win32) and shipped as two
PyInstaller one-file exes.

Code comments and docstrings are in Finnish; all user-facing text is in English.

---

## 1. Source layout

| File | Lines | Role |
|---|---|---|
| `main.py` | ~1700 | The GUI (`App` class): tabs, game-window rows, mob/macro/gathering lists, settings window, start/stop, saving and loading. Owns all state and starts the worker threads. |
| `engine.py` | ~1400 | Everything that *acts* on a game window: Win32 window lookup, background input (`BackgroundPlayer`), and the long-running jobs `run_hunt`, `run_follow`, `run_macro`, `run_timers`, `run_mining`. Also file paths and the "player is moving" pause (`ManualControl`). |
| `vision.py` | ~570 | Everything that *looks* at a game window: background screenshot (`capture`), template matching (`Target`, `find_matches`), name-shape matching for following, reading the COMBAT log and gathering messages, and map analysis (terrain, routing, locating yourself on the map). |
| `theme.py` | ~80 | Colours, fonts and small widget factories (`button`, `panel`, `label`, `combobox`, …) shared by the app and the launcher. `asset()` finds bundled files. |
| `guide.py` | ~180 | The text of the Guide tab, as a list of `(style, text)` rows. |
| `launcher.py` | ~170 | A small, fast-starting window that shows whether the game and the app are running, and starts the app or brings it to the front. |
| `make_icon.py` | | Generates `assets/icon.png` / `icon.ico`. |
| `AeMacroFriend.spec`, `AeMacroFriend Launcher.spec` | | PyInstaller build definitions. |
| `make_release.ps1` | | Packs the two exes and `README_release.txt` into `release/AeMacroFriend.zip`. |
| `assets/` | | App icon, and the gathering message templates (`mining_*.png`, `chop_*.png`). |

Dependency direction (no cycles):

```
 launcher.py ──► theme.py
 main.py ──► engine.py ──► vision.py
    │  └──► vision.py
    ├──► theme.py
    └──► guide.py
```

`engine` and `vision` know nothing about tkinter. They take plain data (configuration dicts,
`Target` objects, window handles) and report back through callbacks, so they can be tested from
scripts without the GUI.

---

## 2. Runtime model

```
┌──────────────────────── Tk main thread (main.py, App) ────────────────────────┐
│  GUI events, settings, window list refresh (every 2 s), state icon (500 ms)   │
│  toggle_run() ─► window_spec(h) per game window ─► start_window(h, spec)      │
└──────┬───────────────────────────────────────────────────────────────▲────────┘
       │ one daemon thread per job, per window                          │ status(text)
       ▼                                                                │ via root.after(0, …)
  run_follow   run_mining   run_timers   run_macro   run_hunt  ─────────┘
       │            │            │            │           │
       └──── BackgroundPlayer(hwnd): PostMessage keys / mouse ────► game window
       └──── vision.capture(hwnd): PrintWindow screenshot ◄──────── game window

  pynput keyboard + mouse listeners (own threads)
     ├─ Ctrl+F9 / Ctrl+F10 hotkeys, macro recording
     └─ the player's own movement ─► engine.manual (ManualControl) ─► jobs pause
```

- **One stop event per window.** `App.stops[hwnd]` is a `threading.Event`. Every job polls it
  (usually through `stop.wait(...)` instead of `sleep`) and returns when it is set. Stopping all
  windows sets every event.
- **Jobs return a count** (clicks, rounds, presses, ores/logs). `on_job_finished` shows it in the
  row's status ("stopped (12 logs)").
- **Live changes.** Changing a row while running schedules `apply_row_change` (400 ms debounce),
  which stops that window's jobs and restarts them with the new spec once they have all
  returned (`restarting` set). Changing a Role restarts all windows, because the leader and
  followers share a target.
- **Status text** flows from worker threads through `job_status(hwnd, kind)`, a callback that
  marshals onto the Tk thread with `root.after(0, …)`. Tk is only ever touched from the main thread.
- **Window identity.** Game windows are found by title ("Ashen Empires", also with Sandboxie's
  `[#]`). Each window keeps a slot number while it is open. A newly opened window gets the slot of
  the same process ID first, then the same Sandboxie/non-Sandboxie type, then the first free slot.
  Its saved row choices follow the slot.

### Taking over (ManualControl)

The global pynput hooks see only *real* input. The program's own input is posted as window
messages and never passes through the hooks. So any movement key or click in a game view of the
foreground game window is the player's. `engine.manual` records it per window, and jobs call
`wait_manual()` / `manual.active()`. They release their held keys and wait until 2 s after the
player stops. Timed keys keep running.

---

## 3. Input and output with the game (Win32)

**Screenshots – `vision.capture(hwnd)`**
`PrintWindow(PW_CLIENTONLY | PW_RENDERFULLCONTENT)` into a GDI bitmap, then copied out as a
BGR NumPy array. It works while the window is behind other windows, but not when it is minimized
(then it returns `None` and jobs wait).

**Input – `engine.BackgroundPlayer`**
Keys and mouse events are sent with `PostMessageW` (`WM_KEYDOWN/UP`, `WM_SYSKEY*` with Alt,
`WM_MOUSEMOVE`, button messages, `WM_MOUSEWHEEL`) to the deepest child window under the point.
The real cursor never moves, so several windows can be driven at once while the player uses the PC.

- `click_at()` first hovers (two moves), because the game only accepts a click on something it
  has highlighted.
- `restore_cursor()` puts the game's cursor back under the real mouse if the player is using that
  window.
- `release_all()` lifts every key and button the player still holds pressed. It is used on pause
  and stop.

**DPI.** `engine` makes the process DPI-aware on import, before any window exists, so
screenshot pixels and message coordinates agree. That is why `main.py` imports `engine` first.

---

## 4. Recognition (vision.py)

**Targets.** A `Target` is one saved picture, with a name, an image and an optional
`click_offset`.

- **Name targets** (`key_color` set): the crop is reduced to a binary mask of the text's dominant
  colour. Matching compares masks, so the background behind the name doesn't matter. This is the
  most reliable mode.
- **Image targets** (no `key_color`): matched in colour at half resolution (`IMAGE_SCALE`) for
  speed. Halves of the picture are also searched, but only in strips along the screen edges, so
  a target partly off screen is still found.

`find_matches()` runs `cv2.matchTemplate` (`TM_CCOEFF_NORMED`) above the Accuracy threshold
inside the *Game area* region. It drops overlapping hits and returns `Match` objects in window
coordinates. The centre of the Game area is taken to be the player's own character.

**Leader name for following.** `name_shape` / `find_name_shape` match the *shape* of the letters
regardless of colour, because a player's name colour can change.

**Logs.**
- `combat_last_line()` reads the newest COMBAT line as own hits (green) or damage taken (red).
- `log_bottom()` + `mining_log()` find the newest chat line and compare it with the bundled
  message masks. The messages are "Where would you like to …?" (green), "There is nothing to …
  here." and "You cannot … there" (red). This tells the gathering job exactly what the game
  answered.

**Map.**
- `map_terrain()` classifies the map into walkable / not walkable (rock, water) and removes
  icons.
- `locate_on_map()` finds the current map view on the saved reference map.
- `map_shift()` (phase correlation) measures movement between frames.
- `distance_field()` + `descend()` / `map_route()` plan a walking direction around obstacles.

---

## 5. The jobs (engine.py)

Each job is a plain function `run_x(player, …, stop, status) -> count`, run on its own thread.

| Job | What it does |
|---|---|
| `run_hunt` | Finds the closest mob, tracks it between frames (`Track`, with velocity, so clicks lead a moving mob) and clicks it. With `cfg["stay"]` (the row's Stay on target) it clicks only when `vision.has_target` has been False for `NO_TARGET_WAIT` and no own hit for `FIGHT_HOLD`, then waits up to `STAY_CONFIRM` for the marker (`wait_for_target`) instead of tracking; a mob that didn't get targeted is skipped for `STAY_SKIP`. With a combat log selected, it confirms the attack by new green lines, re-clicks at jittered points, and moves on after 3 failed tries or a give-up time. A Leader publishes its target in `SharedTarget`, and Followers click the same spot relative to their own character. It can also run a macro "When mob found" or "When attacked". |
| `run_follow` | Finds the leader's name (filtered by `LeaderTrack`: single-frame jumps need confirming, position is a median) and holds movement keys towards it. Fixed dead band: go above `FOLLOW_GO`, stop below `FOLLOW_STOP`, only ever moves towards the leader, rests `FOLLOW_REST` s after stopping so a boat can glide, and keeps its 8-way direction until the angle clearly changes. No user settings besides the leader's name. |
| `run_macro` | Replays recorded events with their timing, in a loop with a pause. |
| `run_timers` | Presses each timed key at start and then every N s. A key with an HP or stamina limit is pressed only while `BarReader` reads that bar under it (heart + red bar, `vision.find_hp_bar` / `hp_percent`; gold icon + purple bar, `find_stamina_bar` / `stamina_percent`), at most every N s; with both limits, either one is enough (`bar_low`). A key with `click_self` (bandages) is followed by a click on the character, the middle of the "Game Window" panel (`CharacterSpot`, `vision.find_game_view`), under the window's `mouse_lock` so other jobs don't click in between. Before such a key, `remember_target` stores the target point (`vision.target_point`) and the mob's orange name pixels above the marker; after the self-click `find_remembered` looks for the same name within `RETARGET_SEARCH` px and clicks the mob again, or clicks nothing if the name is gone (mob dead). A `rune` key (slot 1-8) is pressed while that slot of the mage's rune panel holds fewer than `rune_below` runes (`vision.find_rune_panel` finds the "Rune Slots:" label, `read_runes` reads the 5x7 digits; a panel with no readable counts gives None so nothing is pressed). `mods` (Ctrl/Shift/Alt) are held around the key. The window's spell key (`spell_key_of` / `with_spell_key`, stored as a `spell_key` timer) is added as every other key's `after` key, pressed `AFTER_KEY_WAIT` s after it, and as a `spell_off` timer pressed every `SPELL_EVERY` s while `vision.spell_cursor` doesn't see the spell crosshair (True, matched against `assets/spell_cursor.png`); the green arrow (False) or no cursor (None) both trigger it. A `heal_spell` timer (HP limit + `click_self`) is the mage's healing spell; `with_spell_key` gives the spell timer `hp_above` = that limit so the attack spell isn't selected while HP is under it. With a spell key, `run_timers` also reads `target_at` (`vision.target_point`) and, while a target is seen, presses the spell key and clicks a fresh `target_now` point every `CAST_EVERY` s (spell spam); the spell-key timer pauses meanwhile. `press_timer_key` presses the `after` key last, after the character click and re-target, so the attack spell is never cast on the character. The Timed keys window hides rune columns and the spell/heal lines on Warrior windows. The row's Class (`char`: Mage/Warrior) copies `settings["class_keys"][class]` into the window's timers (`App.on_class_chosen`; Mage defaults to `MAGE_KEYS`). `no_target` (the game's auto target key) is pressed only when the red target corners (`vision.has_target`) haven't been seen for `NO_TARGET_WAIT` and, when the window's combat log region is set, no new own-hit line has appeared in the COMBAT log for `FIGHT_HOLD` s (`vision.combat_last_line`). A stamina key is pressed at once when stamina falls under the limit again after rising `STAMINA_REARM` points over it. If the HP bar isn't visible the key falls back to time; if the stamina bar isn't visible (it exists only on land) the key isn't pressed. Keys that come due together are pressed 0.3 s apart. |
| `run_mining` | Gathering, for both mining and lumberjacking. See below. |

### Gathering (`run_mining`)

The two skills share one loop. They differ only by a profile in `GATHER_PROFILES` (`"mine"` /
`"chop"`): the message templates, the words used in status text, and the default stand point.

1. **Locate.** Take a screenshot and read the map panel. Find your position on the saved
   reference map of the gathering area. The scale (game-view px per map px) is learned while
   walking.
2. **Look.** Find image targets of the chosen rock or tree type. For each, compute
   - a **stand point**, where the character should be (the user's *Stand point* offset, otherwise
     the profile default), and
   - a **click point** (the picture's centre).

   Convert stand points to map coordinates. Skip those outside the area, emptied recently
   (10 min), or unreachable.
3. **Walk.** Step towards the nearest target along the planned route, one short key tap at a
   time. If stuck, sidestep, and after a few tries pick another target. With nothing in view,
   explore the area cell by cell.
4. **Gather.** When within *Stand within*, stop. Press the tool key, wait for the green prompt in
   the chat, click the target, and wait for the reply. After the first success, the character
   stays on that spot until the game says "nothing to … here". It then marks the spot as done and
   moves on.

---

## 6. GUI structure (main.py)

- **Control tab:**
  - one row per game window: Mob, Macro, When macro, Role, Follow, Combat log, Timed keys, and
    a status line
  - the Mobs list (+ Mob, + Name, + Image, Click point, Preview)
  - the Macros list (record with Ctrl+F9)
  - ⚙ Settings and START
- **Gathering tab:**
  - one row per game window: Gathering (— / Mining / Lumberjacking), Messages panel, Map
  - a box per skill (built from the `GATHER` table): tool key, rock/tree type with its pictures,
    Stand point, Preview, area on the map, distances
  - step length and START
- **Guide tab:** read-only text from `guide.py`.
- **Settings window:** Game area, accuracy, attack timing, macro pause, following (leader name only),
  movement keys, "pause while I move".

`window_spec(h)` turns a row into a job spec and returns a user-facing error message for
anything missing ("select Messages and Map on the Gathering tab"). `start_window(h, spec)` builds
each job's config dict and starts the threads. Rocks and trees are kept apart from mobs
(`gather_names`), so "All mobs" never attacks a tree.

The window title and taskbar icon show the state (stopped, running, or paused while the player
moves). `report_callback_exception` writes unexpected errors to `error_log.txt`, because the exe
has no console.

---

## 7. Data and persistence

Everything is stored next to the exe (`engine.DATA_DIR`, the folder of `sys.executable` when
frozen):

```
settings.json      targets (name, file, key_color, click offset), mobs, gather types,
                   settings, and per-slot window rows (choices, log/map regions, timed keys, pid)
targets/*.png      mob, rock and tree pictures; leader_name.png; mining_map.png / chopping_map.png
macros/*.json      recorded macros {"version": 1, "events": [...]}
error_log.txt      unexpected GUI errors
```

- **Saving.** Settings are saved on most changes and on exit. Write failures are shown to the
  user once.
- **Folder check.** `data_dir_problem()` warns at startup if the folder isn't writable: running
  from inside a zip, from a temp folder, or blocked by Controlled folder access.
- **Migration.** `load_settings()` migrates older formats in place: Finnish row values, settings
  at the root level, and gathering chosen from the Mob column with rocks/trees stored as mobs.

---

## 8. Build and release

```
python -m PyInstaller AeMacroFriend.spec --noconfirm            → dist/AeMacroFriend.exe
python -m PyInstaller "AeMacroFriend Launcher.spec" --noconfirm → dist/AeMacroFriend Launcher.exe
powershell -File make_release.ps1                               → release/AeMacroFriend.zip
```

- **Build.** The spec bundles `assets/` (read at runtime through `sys._MEIPASS` via
  `theme.asset()` / `load_mining_messages()`). It drops OpenCV's ffmpeg DLL to save about 30 MB.
- **Two processes.** A one-file exe runs as two processes: the bootloader and the actual app.
- **Release zip.** It contains only the two exes and the README, never the developer's own
  `settings.json`, targets or macros.
- **The exe must not be running during a build**, because Windows locks it.

---

## 9. Constraints and design decisions

- **Windows only.** Capture and input are Win32 (`PrintWindow`, `PostMessage`, `EnumWindows`).
  A Linux port would need X11 equivalents. Running under Wine next to the game is untested.
- **Background, not foreground.** Posting messages instead of `SendInput` lets many windows run
  at once and leaves the real mouse to the player. The cost is the hover-before-click step and
  cursor restoring.
- **Template matching, not ML.** User-made crops and `matchTemplate` are fast, need no training,
  and are easy to debug with Preview. Names are preferred over images because text is stable
  against changing backgrounds.
- **The chat as ground truth for gathering.** Instead of guessing from visuals whether a rock is
  empty, the job reads the game's own messages.
- **Step-by-step walking.** Short key taps with a new screenshot between them are slower than
  holding keys, but make the walking robust to lag and to obstacles the map doesn't show.
