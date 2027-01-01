# MAMEXrd

**MAMEXrd** (MAMEP S E X Edition) is a modern, native and highly portable front end for [MAME](https://www.mamedev.org/), written in Python 3 with PyQt6 and SQLite. It is a spiritual successor to the classic MAMEPGUI / M+GUI: fast, lightweight, free of web technologies, and designed to live right next to `mame.exe`.

One executable, no installer, no runtime to install: drop `MAMEXrd.exe` in your MAME folder and run it.

![MAMEXrd Overview](screenshots/MAMEX%20Overview.png)

## Table of contents

- [Feature overview](#feature-overview)
- [Getting started](#getting-started)
- [Finding games](#finding-games) — search, advanced filters, Folder List
- [Browsing your library](#browsing-your-library) — list, grid, columns, clones, media
- [ROM management](#rom-management) — scanning, verification, catalog import
- [Playing](#playing)
- [Favorites and custom folders](#favorites-and-custom-folders)
- [Play statistics](#play-statistics)
- [Configuring MAME](#configuring-mame)
- [Themes](#themes)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Files created next to the executable](#files-created-next-to-the-executable)
- [Diagnostics and crash reporting](#diagnostics-and-crash-reporting)
- [Menus at a glance](#menus-at-a-glance)
- [For developers](#for-developers)

## Feature overview

| Area | What you get |
|---|---|
| **Portability** | A single self-contained `MAMEXrd.exe`. All paths are relative to it; it never writes outside its folder. |
| **Speed** | Virtualized list backed by a SQLite cache: instant startup and scrolling, even with the full MAME catalog. Every heavy task runs in the background. |
| **Search** | Free text plus field filters (`year:1990-1995`, `mfr:capcom`, `region:usa`, `status:working`, `verified:bad`...), exact phrases and negation. Double-click the search bar for a list of filters. |
| **Organization** | Folder List with favorites, manufacturer, year, region, driver status, originals/clones, recently/never played, ROM verification results and your own custom folders. |
| **Views** | Classic list with nested clones, or a thumbnail grid of snapshots. Optional "Hide Clones". |
| **ROMs** | **F5** scans `roms/` instantly; **F6** lets MAME verify what you own (`mame -verifyroms`): Good / Best available / Bad. |
| **Media** | Title, Snapshot, Marquee, Flyer, Cabinet, Control Panel and PCB previews, plus `history.dat`, `mameinfo.dat` and driver information. |
| **Configuration** | Edit `mame.ini`, `ui.ini` and `plugin.ini` from the UI, and create per-game overrides in `ini/<rom>.ini`. |
| **Statistics** | Last played date, total play time and a "Recently Played" list. |
| **Favorites sync** | Favorites kept in sync with `folders/Favorites.ini`, with conflict resolution and backups. |
| **Themes** | 22 themes, including light, dark, AMOLED and "Follow System". |
| **Reliability** | Rotating log, crash dialog, scanner errors reported instead of failing silently, automated test suite. |

## Getting started

1. Download `MAMEXrd-vX.Y-win64.zip` from [Releases](https://github.com/Deathsoul56/MAMEXrd/releases) and extract `MAMEXrd.exe`.
2. Copy it into your MAME folder, next to `mame.exe`, and run it.
3. On first launch MAMEXrd looks for `mame.exe`. If it cannot find it, a setup dialog asks you to locate it (you can change it later in **Options > Configure MAME Executable...**).
4. The game catalog is imported once from MAME (`-listxml`) and cached in `mame_cache.db`. It is imported again automatically only when you switch to a different MAME executable/version.
5. Press **F5** to scan your `roms/` folder, then **F6** to have MAME verify your games in the background.

![First launch](screenshots/MAMEX%20Primer%20Inicio.png)

The window title shows the MAMEXrd version and the MAME version it detected. The last window position, docks, columns, category, theme and view mode are remembered between sessions.

## Finding games

### Search bar

Type in the toolbar search bar and the list filters as you type (with a short debounce so typing stays smooth). Press `Enter` to apply it immediately, `Ctrl+F` to jump to it, and use the round **X** button to clear it. Search applies **on top of** the category currently selected in the Folder List, so you can, for example, open *Favorites* and search only within it.

**Double-click the search bar** to open a menu with every advanced filter. Pick a filter and it is appended to what you already typed; filters with fixed values (`clone`, `available`, `playable`, `verified`, `fav`, `played`, `status`) open a sub-menu with the complete term, the rest leave the cursor right after the colon so you can type the value.

![Searching by text](screenshots/search-text.png)

*Plain text: every word must appear in the title or the ROM name.*

![Advanced filters menu](screenshots/search-filter-menu.png)

*Double-click the search bar to open the list of filters.*

![Filter with fixed values](screenshots/search-filter-submenu.png)

*Filters with fixed values open a sub-menu and insert the complete term.*

### Search syntax

Terms are separated by spaces and combined with **AND**. Field names are case-insensitive. An incomplete term (for example `year:>` while you are still typing) is ignored, so the list never flashes empty.

| Term | Meaning |
|---|---|
| `metal slug` | Every word must appear in the title or the ROM name |
| `"street fighter"` | Exact phrase |
| `year:1995` | Exact year |
| `year:1990-1995` | Year range (either order) |
| `year:>1990`, `year:>=1990`, `year:<1995`, `year:<=1995` | Comparisons |
| `year:199?` | Wildcard: any year of the 1990s |
| `mfr:capcom` | Manufacturer (aliases: `manufacturer`, `maker`) |
| `driver:cps2` | Driver / source file |
| `region:usa` | Region: World, USA, Japan, Europe... (a game can belong to several) |
| `status:working` | Driver status: `working` (or `good`), `imperfect`, `preliminary` |
| `rom:sf2` | ROM name (alias: `name`) |
| `title:"art of"` | Title only (alias: `desc`) |
| `clone:yes` / `clone:no` | Clones / originals |
| `available:yes` / `available:no` | Has its own ROM file in `roms/` or not (alias: `have`) |
| `playable:yes` / `playable:no` | Can be played: own ROM, or a clone that runs with its parent's zip |
| `verified:good`, `verified:best`, `verified:bad` | Result of the last ROM verification (alias: `verify`) |
| `fav:yes` / `fav:no` | Favorites (alias: `favorite`) |
| `played:yes` / `played:no` | Played at least once / never played |
| `-term` | Prefix **any** term with `-` to negate it |

Yes/no fields also accept `y`/`n`, `true`/`false`, `1`/`0` and `on`/`off`.

Examples:

```text
mfr:snk year:>1995 -clone:yes available:yes     SNK games after 1995, originals only, that you own
"street fighter" year:1990-1994                 Street Fighter games from the early 90s
region:japan status:working fav:yes             Your favorite working Japanese games
verified:bad                                    Everything MAME says is broken in your collection
-mfr:capcom -mfr:konami played:no               Never-played games by anyone else
```

![Advanced search example](screenshots/search-advanced.png)

*`mfr:snk year:>1995 -clone:yes available:yes`: the SNK games after 1995 that you own, originals only.*

![Second advanced search example](screenshots/search-advanced-2.png)

*`year:1994-1996 region:japan -mfr:capcom`: a year range, a region and a negated manufacturer.*

### Folder List

The left dock organizes the whole catalog. Click a category to filter; the last one you used is restored when you reopen the app, and the arrow keys move between categories.

| Category | Shows |
|---|---|
| **All Arcades** | The whole catalog |
| **Available Arcades** | Games with their own ROM file in `roms/` |
| **Available Arcades (With Clones)** | The above plus clones that MAME verified as runnable with their parent's zip (see *Clones that use the parent's ROM* below) |
| **Unavailable Arcades** | Games you cannot play: no ROM of their own and not verified as runnable with a parent's zip |
| **Favorites** | Your favorites |
| **Manufacturer** | One sub-folder per manufacturer |
| **Year** | One sub-folder per year of the whole catalog |
| **Region** | World, USA, Japan, Europe, etc. |
| **Working / Not Working** | By driver emulation status |
| **Originals / Clones** | Parent sets / clone sets |
| **Recently Played** | Your 20 most recently played games |
| **Never Played** | Games you own but have never launched |
| **ROM Verification** | Good / Best Available / Bad, from the last verification |
| **Custom Folders** | Your own folders |

Show or hide the dock with **Ctrl+1** or the **FOLDERS** toolbar button.

<img src="screenshots/folder-list.png" alt="Folder List" width="260">

## Browsing your library

### List view

- **Virtualized table:** only visible rows are rendered, so huge catalogs scroll smoothly.
- **Sortable columns:** click any header to sort ascending or descending (Year and Play Time sort numerically, not alphabetically).
- **Clones nested under their parent:** expand or collapse a parent with its arrow; which parents are expanded is remembered between sessions.
- **Hide Clones** (`Ctrl+H`, View menu): shows only the original sets. A clone whose parent is not in the current list is still shown, so nothing disappears by accident.
- **Two columns for your ROMs:** **ROM** says whether the game is available (green *Yes*, red *No*; a clone that MAME verified as runnable with its parent's zip counts as *Yes*), and **Verified** shows MAME's verdict: green *Good*, amber *Best available*, orange *Bad*, empty if it has not been verified.
- **Customizable columns:** right-click the header to show or hide columns; drag the borders to resize. Widths and visibility persist. Columns: Description, Name, Year, Manufacturer, Region, Driver, ROM, Clone of, and optionally Last Played and Play Time.
- **Live counters** in the status bar: games shown, current category and selected game.

![Column visibility menu](screenshots/columns-menu.png)

*Right-click the table header to choose which columns are visible.*

![Clones nested under their parent](screenshots/clones-nested.png)

*Clones are nested under their parent set. Expand or collapse with the arrow.*

![Hide Clones enabled](screenshots/hide-clones.png)

*The same list with **Hide Clones** enabled (`Ctrl+H`).*

### Grid view

Switch with **View > Grid View (Snapshots)** or `Ctrl+G`. The grid shows a thumbnail of each game's snapshot (from `snap/`), loaded in the background so scrolling never stutters. It follows the same category, search and Hide Clones settings as the list, keeps the selected game in sync with the media panels, and supports double-click / `Enter` to play plus a context menu (Play, Favorite, Properties). Your choice of view is remembered.

![Snapshot grid view](screenshots/grid-view.png)

### Media and information panels

Selecting a game fills the right-hand docks (toggle with **Ctrl+2** or the **MEDIA** toolbar button):

- **Title / Media:** Title, Snapshot, Marquee, Flyer, Cabinet, Control Panel and PCB images from the matching folders next to MAME (`titles/`, `snap/`, `marquees/`, `flyers/`, `cabinets/`, `cpanel/`, `pcb/`). The last tab you used is remembered and images scale with the panel.
- **History / Info:** `history.dat` and `mameinfo.dat` entries (place the files next to the executable) and driver information. The `.dat` files are indexed once into the database so later lookups are instant.

| Title | Snapshot | Driver info |
|---|---|---|
| <img src="screenshots/media-title.png" alt="Title tab" width="300"> | <img src="screenshots/media-snapshot.png" alt="Snapshot tab" width="300"> | <img src="screenshots/info-driver.png" alt="Driver info tab" width="300"> |

## ROM management

- **Scan ROMs (F5):** scans `roms/` in the background (`.zip`, `.7z` and folder sets) and updates which games you own, in about half a second. An animation shows progress and repeated key presses are ignored while scanning. If `roms/` is missing or the database cannot be written, you get a clear *Scan Error* and your data is left untouched (the update is rolled back). The scan only looks at files; it never guesses. Verification results of games whose file disappears are cleared.
- **Verify ROMs (F6):** MAME verifies your games in the background (`mame -verifyroms`) and marks each set **Good**, **Best available** or **Bad**. Only the games that can exist are checked (the ones with a file of their own and the clones whose parent zip is present), so it takes about 20 seconds for a few hundred games instead of the minutes a full-catalog verification needs. Run F5 first so the list of candidates is up to date. The result appears in the **Verified** column, in the **ROM Verification** folders and through `verified:` in the search. Press F6 again while it verifies to cancel; partial results are kept.

**Clones that use the parent's ROM.** In a merged romset the clone's files live inside the parent's zip, so a clone such as `25pacmano` has no `25pacmano.zip` and still runs. Whether that works depends on the contents of the parent's zip, so only MAME can tell: the scan never guesses, the verification decides. Every clone that MAME reports as *Good* or *Best available* turns green and is listed in **Available Arcades (With Clones)**, not in **Available Arcades** (which only holds games with a file of their own).

![ROM column with verification results](screenshots/rom-verification.png)

*After F6, the Verified column shows Good (green), Best available (amber) or Bad (orange).*

![ROM Verification folders](screenshots/verify-folder.png)

*The **ROM Verification** folders group games by result. Here, the owned games marked *Best Available*.*
- **Import Full Romset (-listxml):** re-imports the complete MAME catalog on demand (streamed, so it stays fast and light on memory). It also runs automatically the first time and when the MAME executable changes.
- **Configure MAME Executable:** point MAMEXrd at a different `mame.exe` at any time.

## Playing

- **Play** with `Enter`, double-click, the green **PLAY** button, *File > Play Game* or the context menu.
- **Record Input...** in the context menu launches the game recording an `.inp` replay.
- While MAME runs, the front end minimizes and restores itself (with the same size and maximized state) when you exit the game.
- Every launch updates the game's statistics automatically.

### Context menu (right-click a game)

Play, Record Input, Add to / Remove from *Favorites*, Add to Custom Folder (including *New folder...*), *Settings for `<rom>`* (per-game video options), and Properties. In grid view the menu offers Play, Favorite and Properties.

![Game context menu](screenshots/context-menu.png)

## Favorites and custom folders

- Toggle a favorite from the context menu; the **Favorites** category lists them.
- Favorites are stored in the database **and** synchronized with `folders/Favorites.ini`, the portable format used by other front ends. If both sides differ, a dialog lets you *Merge*, *Use Favorites.ini*, *Keep the MAMEXrd list* or *Decide later*. Invalid files are discarded safely and backups are kept.
- **Custom folders:** create them with **+ New Folder** in the Folder List or from a game's context menu, then add games to them from the context menu. They appear under *Custom Folders*.

| New folder | Your folder |
|---|---|
| <img src="screenshots/new-folder-dialog.png" alt="New folder dialog" width="220"> | <img src="screenshots/custom-folder.png" alt="Custom folder contents" width="640"> |

![Favorites category](screenshots/favorites.png)

<img src="screenshots/favorites-conflict.png" alt="Favorites conflict dialog" width="460">

*If `Favorites.ini` and the MAMEXrd list differ, you choose how to resolve it.*

## Play statistics

MAMEXrd tracks, per game: how many times it was launched, when it was last played and the total play time.

- Show the **Last Played** and **Play Time** columns by right-clicking the table header (they are hidden by default).
- **Recently Played** lists your 20 latest games, sorted by last played.
- **Never Played** is a quick way to discover games in your collection you have not tried yet.
- `played:yes` / `played:no` work in the search bar.

![Recently Played with statistics columns](screenshots/recently-played.png)

## Configuring MAME

Both dialogs write the normal MAME `.ini` files, so everything is also valid outside MAMEXrd.

- **Options > MAME Options (Core)** edits `mame.ini`, `ui.ini` and `plugin.ini` in tabs: **Video, Screen, Sound, Controls, Interface, Miscellaneous, Advanced and Plugins**. Selection boxes only offer valid values.
- **Settings for `<rom>`** (right-click a game) creates **per-game overrides** for the video options (audio options are planned). Each option has an *Override* checkbox: unchecked, the game inherits the global value from `mame.ini`; checked, your value is stored in `ini/<rom>.ini`, following MAME's native configuration priority.

| Global MAME options | Per-game overrides |
|---|---|
| <img src="screenshots/MAMEX%20Core%20Settings.png" alt="MAME Options dialog" width="420"> | <img src="screenshots/MAMEX%20Game%20Settings.png" alt="Per-game settings dialog" width="420"> |

## Themes

**Options > Theme** offers 22 themes and applies them instantly, remembering your choice: *Follow System*, *Light*, Dark Fusion (Blue / Gray), Dark (Purple / Green / Red / Teal / Orange), Grey Matter, Untouched Lagoon, Baby Pastel, Pizza Time!, Blue Cloud, Scarlet Devil, Violet Angel, Cobalt Sky, AMOLED (Black / Black-Purple), Ruby, Sapphire and Emerald.

![Four of the available themes](screenshots/themes.png)

![Options menu and Theme sub-menu](screenshots/menu-options.png)

## Keyboard shortcuts

Press **F1** in the app (*Help > Keyboard Shortcuts & Search Syntax*) for this list and the search syntax.

| Shortcuts | Search syntax |
|---|---|
| <img src="screenshots/shortcuts-dialog.png" alt="Shortcuts dialog" width="400"> | <img src="screenshots/search-syntax-dialog.png" alt="Search syntax dialog" width="400"> |

| Shortcut | Action |
|---|---|
| `Enter` / double-click | Play the selected game |
| `F5` | Scan the `roms/` folder |
| `F6` | Verify ROMs with MAME (press again while verifying to cancel) |
| `Ctrl+F` | Focus the search bar |
| Double-click the search bar | Open the list of advanced filters |
| `Ctrl+H` | Hide / show clones |
| `Ctrl+G` | Switch between the list and the snapshot grid |
| `Ctrl+1` / `Ctrl+2` | Show / hide the Folder List / the media panels |
| Arrow keys | Move through games and Folder List categories |
| `F1` | Shortcuts and search syntax help |
| `Ctrl+Q` | Exit |

## Files created next to the executable

MAMEXrd never writes outside its own folder. Delete any of these to reset that part safely.

| File / folder | Purpose |
|---|---|
| `mamexrd.ini` | Window layout, columns, theme, view mode and preferences |
| `mame_cache.db` | Game catalog, favorites, statistics, verification results and `.dat` index |
| `folders/Favorites.ini` | Portable favorites list (plus automatic backups) |
| `logs/mamexrd.log` | Rotating application log (1 MB x 3 files) |

MAMEXrd also reads, but never modifies, MAME's own files: `mame.ini`, `ui.ini`, `plugin.ini` and the media folders. The only MAME files it writes are the ones you edit through its settings dialogs (and `ini/<rom>.ini` per-game overrides).

## Diagnostics and crash reporting

- Everything noteworthy is logged to `logs/mamexrd.log`.
- If something unexpected fails, a dialog offers **Open Log Folder** and **Copy Details** so you can attach the information to a bug report instead of the app just disappearing.

<img src="screenshots/crash-dialog.png" alt="Unexpected error dialog" width="480">
- Background tasks (scan, verification, catalog import) report errors in plain language rather than failing silently.

## Menus at a glance

| Menu | Entries |
|---|---|
| **File** | Play Game, Exit |
| **View** | Show / Hide Folders, Show / Hide Media, Hide Clones, Grid View, Search... |
| **Options** | Scan ROMs, Verify ROMs, Import Full Romset, Configure MAME Executable, MAME Options (Core), Theme |
| **Help** | Keyboard Shortcuts & Search Syntax, About MAMEXrd |

![View menu](screenshots/menu-view.png)

## For developers

Requires Python 3.10+. The project follows a strict separation of layers: `ui/` never touches SQL or spawns processes; it talks to `core/` and `database/`.

```text
MAMEXrd/
├── main.py         # Entry point
├── core/           # ROM scanning/verification, parsers, search, MAME runner
├── database/       # SQLite persistence (mame_cache.db)
├── ui/             # PyQt6 interface (main window, list, grid, dialogs, panels)
├── utils/          # Relative paths, configuration, logging, versioning
├── scripts/        # Release and maintenance scripts
└── tests/          # unittest suite
```

### Run from source

```powershell
git clone https://github.com/Deathsoul56/MAMEXrd.git
cd MAMEXrd
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

Run it from your MAME folder (or copy the sources there) so it can find `mame.exe`.

### Tests

```powershell
python -m unittest discover -s tests
```

The tests run Qt in `offscreen` mode and never touch a real MAME folder. GitHub Actions runs them on every push and pull request.

### Building a release

```powershell
pip install -r requirements-dev.txt        # adds Nuitka and pyflakes
python scripts/bump_version.py X.Y        # updates utils/version.py and adds a CHANGES.md skeleton
# fill in the new section of CHANGES.md
python scripts/package_release.py --build # compiles with Nuitka --onefile and zips the result
```

Pushing a `vX.Y` tag triggers `.github/workflows/release.yml`, which checks the tag against `utils/version.py`, runs the tests, builds the executable and publishes a GitHub release using the notes from `CHANGES.md`. See [CHANGES.md](CHANGES.md) for the full version history.

## Code signing policy

Executables published on [Releases](https://github.com/Deathsoul56/MAMEXrd/releases) are built by GitHub Actions from this repository and signed with a certificate provided by the [SignPath Foundation](https://signpath.org/). Only binaries produced by the `.github/workflows/release.yml` workflow are signed.

MAMEXrd does not collect or send any personal data. Everything it generates (cache, configuration, logs) is stored in the local folder where it runs.

## License

Distributed under the MIT license. See [LICENSE](LICENSE) for details.
