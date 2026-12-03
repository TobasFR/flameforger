# Third-party software

| Component | Where | Licence | Author |
|---|---|---|---|
| ShroudForge (in-game runtime, native engine, loader) | `flameforger/natif`, `flameforger/leger` (derived) | MIT | bonsaibauer |
| kfc-parser 0.2.0 (separate program, unmodified, reads the game files on the player's PC) | `outils/kfc-parser` in the release, source in `flameforger/tiers/kfc-parser-0.2.0` | GPL-3.0-or-later | Brabb3l |
| nlohmann/json | `flameforger/natif` | MIT | Niels Lohmann |
| Zydis / Zycore | fetched by CMake when building `flameforger/natif` | MIT | Florian Bernd, Joel Höner |
| three.js | `tools/web/three` | MIT | three.js authors |
| pyglet 2.1.19 | `tools/lib/pyglet` | BSD-3-Clause | pyglet authors |
| Python 3.14 (embedded in the release) | `python/` in the release | PSF License | Python Software Foundation |
| numpy (embedded in the release) | `python/Lib/site-packages` in the release | BSD-3-Clause | NumPy developers |

kfc-parser is not linked to Flameforger: the app runs it as a separate program, so Flameforger itself is not
under the GPL. Its licence and full source are shipped with every release.

Enshrouded and all its assets belong to Keen Games. Flameforger is not affiliated with or endorsed by Keen Games.
No file of the game is distributed: icons, names, recipes and 3D models are read on first launch from the
player's own installation.
