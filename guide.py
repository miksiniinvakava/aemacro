"""Guide-välilehden sisältö. Jokainen rivi on (tyyli, teksti): h = otsikko, p = kappale, b = luettelokohta."""

from version import __version__

GUIDE = [
    ("h", "Quick start"),
    ("b", "1. Start Ashen Empires. Every open game window appears automatically under Game windows on the "
          "Control tab, also if you start the game after this program."),
    ("b", "2. Click ⚙ Settings, then Select next to Game area, and drag a box around the Game Window panel. "
          "This keeps chat text from being mistaken for mob names."),
    ("b", "3. Click + Mob and type the mob's name. Then click + Name, drag a box around the name text above the "
          "mob, and click on the mob's body in the next picture."),
    ("b", "4. On the row of a game window, choose that mob in the Mob list. To confirm that your attacks really "
          "land, also click Select under Combat log and drag a box around the text of that window's COMBAT log."),
    ("b", "5. Click Preview to check what the program finds, then press ⚔ START or Ctrl+F10. "
          "Press Ctrl+F10 again to stop."),

    ("h", "Hotkeys"),
    ("p", "Both hotkeys also work while the game is the active window. Plain F-keys are not used because the game's "
          "hotbar needs them."),
    ("b", "Ctrl+F9: start or stop recording a macro"),
    ("b", "Ctrl+F10: start or stop all game windows"),

    ("h", "Mobs"),
    ("p", "A mob can have name pictures, body pictures, or both. Use names whenever you can."),
    ("b", "+ Name finds the mob by its name text. This is the most reliable method, because the text looks the same "
          "against any background. After selecting the name, click the mob's body so the program knows where to "
          "click relative to the name. Each mob remembers its own click point."),
    ("b", "+ Image finds the mob by its appearance. Use this only when the name is often off screen, such as a ship "
          "attacking from the edge of the view. Select the mob tightly, without names or target markers, and add "
          "pictures from several directions. Appearance changes with direction, lighting and background, so "
          "images are less reliable than names. At least about half of the mob must be visible."),
    ("b", "Click point sets the click point again for the selected mob. The mob's name must be visible in the game."),
    ("b", "Preview shows what the selected mob (or every mob, if none is selected) matches in each game window. "
          "Green = match, yellow = chosen target, cross = where the click goes."),
    ("b", "Delete removes the selected picture, or the whole mob if the mob's own line is selected."),

    ("h", "Macros"),
    ("p", "A macro repeats recorded key presses and mouse clicks. Press Ctrl+F9, do the actions in a game window, "
          "press Ctrl+F9 again and give the macro a name. The first game window you use is the one recorded."),
    ("b", "Clicks are replayed at the same position inside the window, so the game's panels must be in the same "
          "place in every window that uses the macro."),
    ("b", "Mouse movement is recorded only while a button is held down (dragging). Other movement is left out so "
          "that the game's cursor doesn't jump around."),

    ("h", "Game window rows"),
    ("p", "You can change a row while the program is running: that window restarts with the new choices right "
          "away, and the other windows keep going. Changing a Role restarts all windows, because the leader and "
          "followers share a target."),
    ("b", "Show brings that game window to the front, so you can see which character it is. Windows are numbered "
          "in the order they appear, and a window keeps its number while it is open. A game window opened later "
          "takes the first free number and that number's last choices, and starts right away if the program is "
          "running. A Sandboxie window prefers a number that was used by a Sandboxie window before."),
    ("b", "Mob: which mob this window attacks. Choose — for none, or All mobs for every mob on the list."),
    ("b", "Macro: which macro this window plays. Choose — for none."),
    ("b", "When macro: Continuously repeats the macro until you stop. When mob found plays it once for each new mob "
          "and needs a mob to be selected. When attacked plays it when a mob is hitting you (red lines in the "
          "COMBAT log, none of your own green ones) but no known mob is on screen. Use it with a macro that "
          "targets the nearest enemy. It needs the Combat log to be selected."),
    ("b", "Role: Independent attacks the mob closest to its own character. Leader chooses the target, and Follower "
          "windows attack the same mob. Keep the characters close together for this, since a Follower looks for "
          "the mob in the same spot relative to its own character."),
    ("b", "Follow: this character moves after the leader, using the movement keys. See Following below."),
    ("b", "Combat log: the text area of the COMBAT panel, so the program can see whether your attack started. "
          "Select this separately for each window, because the panels can be in a different place in each "
          "client. The panel must stay visible in the game."),
    ("b", "Timed keys: keys this window presses by itself at set intervals. See Timed keys below."),

    ("h", "Timed keys"),
    ("p", "Use timed keys for things like healing or totems on the hotbar, instead of recording a macro for them. "
          "A macro also records the mouse, while a timed key only presses the key."),
    ("b", "1. On the window's row, click Set under Timed keys."),
    ("b", "2. Click + Key and press the key, for example 3 for a heal on the hotbar. Write how often it is pressed "
          "under Every (s), for example 30. Add as many keys as you need, then click Save."),
    ("b", "3. Press START. Each key is pressed right away and then again at its own interval. Keys that come up "
          "at the same moment are pressed a moment apart."),
    ("b", "HP below (%): fill this in for healing potions and boat repair, for example 90. The key is then pressed "
          "only when HP is under that, and at most once per Every (s), so set Every to the potion's waiting "
          "time. Leave it empty for keys that don't depend on HP, such as totems."),
    ("b", "HP is read from the red bar next to the heart: your character's on land, the boat's at sea. The program "
          "finds the bar by itself, and the Timed keys window shows the HP it reads. Keep the heart and bar "
          "visible: if they are covered, the key is pressed by time only, so you aren't left without healing."),
    ("b", "Stamina below (%): the same for stamina potions, read from the purple bar. The game shows that bar only "
          "on land, so at sea, or if the bar is covered, the key isn't pressed. If you fill in both HP and "
          "Stamina for one key, it is pressed when either one is low. When stamina falls under the limit again after it "
          "has recovered, the key is pressed right away; while it stays under, every Every (s)."),
    ("b", "Click character: tick this for bandages and other items you use on yourself. After the key, the program "
          "clicks your character in the middle of the Game Window panel. For bandages, fill in HP below 50 and "
          "Every 12: a bandage is used when HP is under half, and again every 12 seconds until it is over half. "
          "The Game Window panel and its title must be visible. Clicking your character drops your target, so the "
          "program remembers the mob you were fighting and clicks it again right after, if it's still alive "
          "(its orange name is still there). If it died, the auto target key picks the next one."),
    ("b", "Only when no target: tick this for the game's auto target key (§ on a Finnish keyboard). The key is "
          "pressed only when no mob has the red target corners, so your target stays on one mob until it dies, "
          "and then the next mob is targeted. Set Every to about 2 seconds. Use it instead of a macro that "
          "presses the target key all the time. If the window's Combat log is selected, the key also waits until "
          "your own hits have stopped for 3 seconds, so the target doesn't change while a mob standing on your "
          "character hides the red corners."),
    ("b", "Stay on target: tick this next to Mob to fight one mob at a time. While a mob has the red target corners "
          "(or your hits are still coming in the Combat log), the program doesn't click anything. When the corners "
          "have been gone for 2 seconds (the mob died), it clicks the next mob from your list. You don't need a "
          "timed auto target key with this."),
    ("b", "On/off: the tick box in front of each window's name turns that window on or off. Untick it to stop "
          "everything in that window (mob detection, timed keys, macro, follow, gathering) while the other "
          "windows keep running; tick it again to start them. The choice is saved."),
    ("b", "Class: choose Mage or Warrior on a game window's row to fill its Timed keys with that class's default "
          "keys. Mage: rune refills Ctrl+F1...Ctrl+F8 for rune slots 1-8. Warrior: heal, stamina, bandage and auto "
          "target keys. To change a default, edit the keys in Timed keys and click Save as Mage default (or "
          "Warrior)."),
    ("b", "Rune slot (mages): refills a rune automatically. Put your refill hotkey in Key (click the key button, "
          "then press for example Ctrl+F1), the slot number in Rune slot (1-4 = top row of the rune panel from the "
          "left, 5-8 = bottom row) and Every 3. The key is pressed when that slot has fewer runes than Runes below "
          "(default 2) or is empty, and again every 3 seconds until it is filled. Add one row per rune. The rune "
          "panel must be open and visible; the window shows the counts it reads under Runes of this window now."),
    ("b", "Spell key (mages): rune refills and potions deselect your active spell. Click the button next to "
          "Spell key and press your attack spell's hotkey. It is then pressed about half a second after every other "
          "timed key, and every 2 seconds whenever the cursor in that game window isn't the spell crosshair (green "
          "arrow, or the cursor is outside the game area). The Timed keys window shows what it sees under Cursor "
          "of this window now. While a mob is targeted (red corners), the program keeps casting: it presses the "
          "spell key and clicks the mob about every 0.4 seconds until the mob dies. Clear removes it."),
    ("b", "Healing spell (mages): click the button next to Healing spell, press your healing spell's hotkey and "
          "fill in when HP below (for example 60). When HP is under it, the healing spell is selected, your "
          "character is clicked to cast it, your target mob is clicked again if it's still alive, and then the "
          "attack spell (Spell key) is selected again. While HP stays under the limit, the attack spell isn't "
          "selected between heals. On Warrior windows the rune and spell settings are hidden."),
    ("b", "Timed keys work alone or together with Mob, Macro, Follow and gathering. They keep going while you move "
          "the character yourself. You can change them while the program is running."),

    ("h", "How attacking works"),
    ("b", "The program clicks the mob closest to your character. It follows the mob on screen and aims ahead of it "
          "if the view is moving because you walk."),
    ("b", "If a mob hits you but no known mob is on screen, the row's status says so. Add that mob's name, or "
          "choose a When attacked macro."),
    ("b", "With a combat log selected: a new green line (your own damage) means the attack is on. If no green line "
          "appears in time, the mob is clicked again at a slightly different spot."),
    ("b", "The program stays on one mob until it dies, so you take damage from as few mobs as possible. A mob found "
          "by its name is treated as dead when its name disappears, or when your hits have stopped for 5 seconds "
          "and another mob is on screen. A mob found by an image is treated as dead as soon as your hits stop."),
    ("b", "If the first mob is treated as dead and another mob is on screen, the attack moves to "
          "the other one. The same happens after 3 failed attempts on a mob. Without a combat log the program "
          "can't tell, so it keeps clicking the same mob until it disappears or the give-up time passes."),

    ("h", "Following"),
    ("p", "Tick Follow on the row of the window that should follow, and press START. That's all. The follower "
          "looks for the leader's name on its own screen and holds the movement keys towards it. This also works on "
          "a boat, where the game's own follow doesn't. It keeps moving during fights, and it can be used together "
          "with Role, Mob and Macro."),
    ("b", "The first time you tick Follow, a picture of the game opens: drag a box tightly around the leader's name. "
          "The name's color may change later: only the shape of the letters is used. To follow someone else, use "
          "Change in ⚙ Settings > Following."),
    ("b", "Best results: play the leader in a window of this program too. Then, whenever the leader moves (by its "
          "macro, or by you pressing the arrow keys, W, S or D in its window), the follower presses the same direction "
          "at the same moment, so they move together. When the leader stops, the follower stops too and then closes "
          "the gap by the leader's name. Clicking to move the leader can't be copied; then only the name is used."),
    ("b", "When the leader isn't moving by its keys, the follower closes the gap with short presses: it presses "
          "towards the leader just long enough to cover the distance, lets go, and waits until the move has "
          "happened before deciding again. The game reacts to a key about half a second late, so holding the keys "
          "longer would only overshoot. Small gaps are left alone: it moves only when the leader is more than "
          "about 180 px away or near the edge of the screen."),
    ("b", "Up and Down move along the game's tilted grid (up and slightly right, down and slightly left); Left and "
          "Right move straight sideways. Two keys together move faster. The follower knows this and also measures "
          "each press while the leader stands still."),
    ("b", "The leader's name must be visible on the follower's screen. If it disappears, the follower moves towards "
          "where the leader was last seen for up to 6 seconds, then waits until the leader is back in view. "
          "Upwards there is the least room, because the name is above the ship."),
    ("b", "Tip: set the Game area in ⚙ Settings, so the leader's name in the chat isn't mistaken for the leader."),

    ("h", "Gathering: mining and lumberjacking"),
    ("p", "Everything for gathering is on the Gathering tab. The program looks for the rock or tree type you chose "
          "in the game view, walks next to the nearest one inside your area on the map and mines or chops it. "
          "Once it gives ore or logs, the character stands still on that spot and keeps going until the game says "
          "\"There is nothing to mine here.\" or \"There is nothing to chop here.\" Only then does it walk on. "
          "If none is in sight, it walks around the area."),
    ("b", "1. Under Game windows, select Messages for the window: the chat panel where \"Where would you like to "
          "mine?\" or \"...to chop?\" appears, without its title. Then select Map: the inside of the Map panel."),
    ("b", "2. In the Mining or Lumberjacking box, click the key button and press the hotbar key of your pick or "
          "axe."),
    ("b", "3. Click + New and name the rock or tree type, for example \"HW tree\". Then click + Picture. For a "
          "rock, select one rock tightly. For a tree, select a small square in the middle of its leaves, about "
          "50 × 50 px, with no ground or other trees in it. Add pictures from 2-3 trees or rocks of that kind. "
          "A picture of a whole tree doesn't work well, because the ground and the trees around it look "
          "different everywhere."),
    ("b", "4. For trees, click Stand point and click the bottom of the trunk under the marked leaves. That's where "
          "your character walks to stand. The program clicks the leaves to chop, like you do."),
    ("b", "5. Click Preview. Green boxes show what was found, the blue dot is where the character stands, the red "
          "cross is where it clicks, and the pink circle is Stand within around your character. Only the trees "
          "or rocks you want should get a box. If wrong ones do, raise Accuracy in ⚙ Settings or use smaller "
          "pictures; if none do, add more pictures."),
    ("b", "6. Click Select next to the area on the map and drag a box on the Map panel around the area to work "
          "in."),
    ("b", "7. Choose Mining or Lumberjacking for the window under Game windows and press START. The movement keys "
          "are the ones in ⚙ Settings > Movement keys."),
    ("b", "A window that gathers can't also hunt a mob, play a macro or Follow: their keys and clicks would get in "
          "between the tool key and the click. Timed keys (for heals) work together with gathering."),
    ("b", "The program finds itself on the map you drew the area on, so keep the map at the same zoom. It plans "
          "its way on that map around rock and water."),
    ("b", "The character walks one step at a time: a short tap on a movement key, a stop, and a new look before "
          "the next step. Key press per step sets how long the key is pressed: raise it if a tap doesn't move "
          "the character, lower it if one tap moves more than one tile."),
    ("b", "If a step doesn't move the character, or many steps don't bring it closer, it steps to the side, "
          "alternating sides. After four tries it chooses another rock or tree, or another part of the area."),
    ("b", "Next at least: how far (in game-view pixels) from an emptied rock or tree the next one must be. An "
          "emptied one is skipped for 10 minutes. Trees often grow close together, so this is shorter for "
          "lumberjacking."),
    ("b", "Stand within: how close (in game-view pixels) the character walks to the stand point before it starts."),

    ("h", "Taking over yourself"),
    ("p", "When you move a character yourself, with the movement keys or by clicking in the game view of that "
          "window, the program pauses gathering, following, attacking and macros in that window (timed keys keep "
          "going). It "
          "releases its own keys, so it doesn't fight you, and continues 2 seconds after you stop. Other windows "
          "keep going. You can turn this off in ⚙ Settings > Your own control."),

    ("h", "Settings"),
    ("b", "Game area: the part of the window that is searched for mobs. Its center is taken as your character's "
          "position."),
    ("b", "Accuracy: how closely a picture must match. Raise it if wrong things match, lower it if mobs are missed."),
    ("b", "Ignore images near own character: distance in pixels from the center where image matches are ignored. "
          "Useful if your own ship looks like an enemy ship. Names are always matched, even right next to you."),
    ("b", "Click the mob: turn this off to only play the When mob found macro without clicking."),
    ("b", "Mouse button and Clicks at a time: how the mob is clicked."),
    ("b", "Click below name: distance from the name for mobs with no click point of their own."),
    ("b", "Wait after click: the shortest time before clicking the same mob again."),
    ("b", "Click again if no own hits: how long to wait for a green line before clicking again. "
          "Don't set this shorter than the time between your own attacks."),
    ("b", "Give up on mob: the longest time spent on one mob without any of your own hits. While you keep hitting "
          "it, the program stays on the mob."),
    ("b", "Pause between macro rounds: the wait between repeats of a Continuously macro."),

    ("h", "Troubleshooting"),
    ("b", "A mob isn't found: use Preview. Add the mob's name with + Name, or lower Accuracy a little. Check that "
          "the Game area covers the place where the mob is."),
    ("b", "Clicks miss the mob: set its Click point again, on the middle of its body."),
    ("b", "Nothing happens in the game: if the game runs as administrator, run this program as administrator too. "
          "Otherwise Windows blocks the clicks."),
    ("b", "No picture of the window: the game window can be behind other windows, but it can't be minimized."),
    ("b", "The attack never counts as started: select the combat log again, tightly around the text. Own damage must "
          "be the game's usual green text."),

    ("h", "Your files"),
    ("p", "Mobs are saved in the targets folder, macros in the macros folder and everything else in settings.json, "
          "all next to AeMacroFriend.exe. Screenshots are only used in memory and are not saved. "
          "Keep these files when you update the program."),

    ("h", "Fair play"),
    ("p", "Automating gameplay may be against the game's rules and can get an account banned. Check the rules of the "
          "game before using this program. You use it at your own risk."),

    ("h", "Version"),
    ("p", f"AeMacroFriend {__version__}"),
]
