# Breakbricks

Breaks LEGO® models in Blender where they are really connected: studs, pins, axles and clips let go one by one, instead
of the whole model bursting into loose parts. You decide where and when, and you keep what comes out as ordinary
keyframes.

**State:** 0.3.8 Alpha, a first test version for invited testers. For models from **Mecabricks** (`.zmbx`) and **LDraw** (`.ldr`, `.mpd`).
Suggested by Crow on the Renderbricks Discord (12 December 2026).

## What it does

- It finds out which part hangs on which, from the parts' real connection points.
- **Control objects** – animated spheres or boxes – run into the model. What they hit breaks off in fragments of a size you
  choose and is pushed away; without *Push* they only open the connections they touch. What still hangs together falls
  as one piece.
- Parts that stand give way when debris presses too hard on them (*Holds up to*).
- **Chunks break again** where they land, are hit or hit something, at the connections that the knock really loads
  (*Breaks on impact*).
- **Collections** say how groups of parts behave: *Breaks by control*, *Holds*, and *Anchored* for what stands fixed.
- Every connection can also be set by hand: cut it, open it at a chosen frame, or never.
- Trembling and slow sliding are taken out **after** the simulation, with sliders, without simulating again.
- The result is keyframes on your own parts. The file plays and renders without the add-on, every part can be edited by
  hand and is then left alone, and *Restore Original* brings the model back.

## Documentation

| | |
|---|---|
| [Quick start](docs/QUICKSTART.md) | your first broken model in nine steps, with a ready-made practice file |
| [Tutorial](docs/TUTORIAL.md) | three models, from a small space ship to a tower of more than 5,000 parts |
| [Reference](docs/REFERENCE.md) | every button and setting |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | what went wrong, and every message explained |
| [Known issues](docs/KNOWN_ISSUES.md) | what it cannot do yet |
| [Glossary](docs/GLOSSARY.md) | the words used here |

In Blender, **Start Guide** at the top of the panel leads through the add-on in eight steps.

## Install

Blender 5.3 or newer on Windows (x64), Linux (x64) or macOS (Apple silicon). Download the zip for your system from the
[releases](https://github.com/Renderbricks/Breakbricks/releases) and install it with *Preferences → Get Extensions → Install
from Disk*. To build it from the source: `python tools/build.py`.

You need a model whose parts are separate objects: from Mecabricks (with its Blender add-on by Nicolas Jarraud) or from LDraw
(with Renderdraw or ImportLDraw by Toby Nelson). The practice models need no importer.

## Development

`ARCHITECTURE.md` explains the parts. Tests: `python tools/run_tests.py` (seconds), `python tools/run_tests.py all`,
`python tools/run_blender_tests.py` (headless, in every Blender found).

## Licence and credits

GNU General Public License, version 3 or later. Breakbricks uses the physics engine Rapier by Dimforge and connection
data from the LDCad Shadow Library by Roland Melkert and contributors (CC BY-SA 4.0); everybody whose work is in here is
named in `breakbricks/CREDITS.md` and `breakbricks/data/NOTICE.md`.

Animal Logic describes the same approach for The LEGO Movie: glue constraint networks based on connectivity, for a
rigid body simulation (A. Baillet et al., "The LEGO Movie: Construction, Animation And Demolition", SIGGRAPH 2014).

---

LEGO® is a trademark of the LEGO Group, which does not sponsor, authorize or endorse this project.
