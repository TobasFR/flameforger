# Flameforger

Two mods for **Enshrouded** (Windows 10 / 11, 64-bit) built on the same engine, interface in the 15 languages of
the game:

- **Flameforger** ([Nexus](https://www.nexusmods.com/enshrouded/mods/565)): copy, paste and move your builds live
  in game with a ghost preview and Undo, blueprints, crafting list in game.
- **Chest Finder** ([Nexus](https://www.nexusmods.com/enshrouded/mods/567)): search every chest, track items, group
  scattered items, move chests and workshops with their contents.

Both can be installed together (install the same version of both).

Full presentation: [`docs/nexus/description_en.bbcode`](docs/nexus/description_en.bbcode) (Nexus Mods page).

## For players

Game closed: extract the release zip anywhere and double-click **Installer Flameforger** (it finds the game
folder by itself), or extract it **into the game folder** (the one with `enshrouded.exe`). It adds `winmm.dll`
and a `flameforger` folder (the mod, with the app in `flameforger/app`). If you use Kiln, take the release zip
whose name ends with `-kiln` instead. Start the game: the menu starts by
itself. Uninstall: **Desinstaller Flameforger**, or delete `winmm.dll` and the `flameforger` folder.

## Repository layout

| Folder | What |
|---|---|
| `tools/` | the app (Python 3.14, Tk), started by `tools/compagnon.py` |
| `tools/data/langues/` | interface translations (15 languages) |
| `flameforger/leger/` | the in-game mod DLL `flameforger-runtime.dll` (Rust) |
| `flameforger/natif/` | native engine `kfc-runtime.dll` and loader `winmm.dll` (C++, fork of ShroudForge) |
| `flameforger/paquet/` | the compiled mod as installed in the game folder |
| `flameforger/kiln-edition/` | the Kiln edition: native module, settings screen, packaging script |
| `flameforger/tiers/` | source of kfc-parser 0.2.0 (GPL), shipped with releases |
| `ia/` | AI building kit (Claude skill) |

## Building a release

Requirements: Python 3.14 (64-bit, python.org) with numpy, Rust (cargo), and `kfc/bin/kfc-parser.exe`
(official kfc-parser 0.2.0 release by Brabb3l).

```
py tools/construire_appli.py --zip
```

This writes `dist/Flameforger/` (the content of the game folder: `winmm.dll`, `flameforger/` with the mod and
`flameforger/app/` with embedded Python, launcher, app, kfc-parser with its licence and source) and
`dist/Flameforger-<version>.zip`. No data from the game is included.

To build the mod DLL: `cargo build --release` in `flameforger/leger`. The native engine builds with CMake +
Visual Studio 2022 (`flameforger/natif`).

## Licence

**Source available, all rights reserved** (see `LICENSE`): you may install and play it, read the code and build
it to check the release, but you may not copy, re-upload, modify or reuse it without the author's permission.
Version 1.0.0 was published under MIT and stays under MIT. Third-party components keep their own licences: see
`THIRD-PARTY.md`.
