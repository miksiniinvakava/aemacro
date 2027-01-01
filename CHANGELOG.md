# Changelog

All notable changes to AeMacroFriend. Dates are when the change was made.
Versions before 1.5.0 were numbered afterwards, from the project's history.

## [Unreleased]

### Added
- Mages cast their attack spell on the target: when the spell is selected (crosshair) and a mob is targeted, the
  program clicks the mob at its target marker, at most once a second (not while HP is under the healing limit).

## [1.7.0] - 2027-01-01

### Added
- Spell key for mages in Timed keys (replaces "After a rune refill, press"): your attack spell's hotkey is pressed
  right after every other timed key (rune refills and potions drop the spell), and every 2 s whenever the cursor
  isn't the spell crosshair. Older "after" keys are used as the spell key automatically.
- Healing spell for mages in Timed keys: below the HP limit the healing spell is cast on your character, then the
  attack spell is selected again; above the limit the attack spell is kept selected.

- "Stay on target" for mob hunting: the program clicks a mob only when nothing is targeted, stays on it until it
  dies (target marker gone for 2 s, no new own hits), then clicks the next mob. No auto target key needed.
- On/off tick box in front of each window's name: untick it to stop everything in that window (mob detection,
  timed keys, macro, follow, gathering) while the others keep running; tick it to start it again.

### Changed
- Warrior windows no longer show the rune columns or the spell settings in Timed keys.

### Fixed
- "Only when no target" could still switch targets mid-fight when the mob stood on top of the character and hid
  the target marker. If the window's Combat log is selected, the key now also waits until your own hits have
  stopped for 3 seconds.
- A bandage ("Click character") dropped the target, so the auto target key could pick another mob mid-fight.
  The program now remembers the mob before the bandage and clicks it again afterwards if its name is still
  shown; if the mob died, nothing is clicked and the auto target key picks the next one.

## [1.6.0] - 2026-12-29

### Added
- Rune refill for mages: a timed key can watch one slot of the rune panel and press its refill hotkey
  (for example Ctrl+F1) when the slot has fewer than 2 runes (or a set number) or is empty.
- Timed keys can be Ctrl, Shift or Alt combinations.
- "After a rune refill, press": a key (your spell's hotkey) pressed about 0.6 s after each rune refill, because a
  refill deselects the active spell.
- Class choice (Mage or Warrior) for each game window: it fills the window's timed keys with that class's default
  keys. Mage default: rune refills Ctrl+F1...Ctrl+F8 for slots 1-8. Warrior default: Window 1's timed keys.
  Either default can be changed with "Save as ... default" in the Timed keys window.

### Fixed
- "Only when no target" pressed the auto target key in the middle of a fight, so the target switched to another
  mob. The target marker is now found even when most of it is hidden behind your character, corpses, fire or
  spells, and the key waits 2 seconds (was 1.2) without a marker before pressing.

## [1.5.0] - 2026-12-21

### Added
- Timed keys can wait for low HP: the key is pressed only when HP is below the set percent (for potions and
  boat repair). HP is read from the HP bar, both on land and at sea.
- Timed keys can wait for low stamina: the key is pressed only when stamina is below the set percent (land only).
  After a potion, a new drop under the limit presses the key again at once instead of waiting.
- "Click character" option for bandages: presses the key, then clicks your own character in the middle of the
  Game Window panel.
- "Only when no target" option: the key (for example the auto target key) is pressed only when no target is
  marked, so you keep fighting one mob until it dies.
- Version number in the Guide tab.

### Fixed
- Saving the Timed keys window could fail after the game window list changed.
- Game area or combat log selections could be lost after the game window list changed.
- Gathering preview could crash when drawing the search circle.

## [1.4.0] - 2026-12-04

### Changed
- Following reworked: the follower reacts faster, doesn't overshoot out of the screen, stops when the leader
  stops and stops cleanly when you stop it.

## [1.3.0] - 2026-11-18

### Added
- Lumberjacking: finds the chosen trees inside a map area and chops them until nothing is left.
- Gathering tab: mining and lumberjacking moved out of the hunting controls into their own tab.

## [1.2.0] - 2026-11-15

### Added
- Mining: walks tile by tile inside an area on the map, finds the chosen rock and mines one spot until the chat
  says it is empty.
- Gathering pauses while you move the character yourself.
- Timed keys: presses hotbar keys (heals, totems) every N seconds.
- Taskbar icon that shows whether the program is running or stopped.

### Fixed
- Mobs and macros could fail to save on a friend's computer; the program now warns when its folder isn't writable.

## [1.1.0] - 2026-11-13

### Fixed
- Auto attack missed mobs below your character.
- Auto target switched to a new mob before the first one was dead.
- Changed settings (such as Follow) take effect without stopping and restarting.
- A third game client opened later didn't appear in the Game windows list.
- Following lagged when the leader moved upwards.

## [1.0.0] - 2026-11-07

### Added
- English user interface and a Guide tab.
- Shareable zip package.
- Follow: a follower character walks after the leader by finding the leader's name, also on boats.
- Fights back when the combat log shows that you are being attacked.

## [0.5.0] - 2026-11-02

### Added
- Launcher exe and desktop shortcut in the same theme as the program.

## [0.4.0] - 2026-11-01

### Changed
- Simpler user interface with an Ashen Empires style theme.

### Added
- Retries the attack when the first click doesn't start combat.
- Switches to the next mob when the current one dies.
- Follows a moving mob instead of clicking where it first was.

### Fixed
- The game cursor flickered and jumped in every game window.

## [0.3.0] - 2026-10-30

### Added
- Game windows started after the program appear in the list.
- Mobs (and enemy ships) can be found by their body picture, not only the name.

## [0.2.0] - 2026-10-24

### Added
- Several game windows at once, each with its own macro or mob hunt.
- Mobs can be saved from any game window.
- A macro can start when a chosen mob is found.

### Changed
- The program window no longer stays on top of everything.

## [0.1.0] - 2026-10-20

### Added
- Record and replay mouse and keyboard macros.
- Find a mob on screen by its picture and click it, with extra clicks to make sure it is targeted.
