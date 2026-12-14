# Breakbricks

Breaks LEGO models in Blender where they are really connected: studs, pins, axles and clips let go one by one, instead
of the whole model bursting into loose parts. You decide where and when, and you keep what comes out as ordinary
keyframes.

**State:** 0.2.0, in development, not released. For models imported from **Mecabricks** (`.zmbx`). Suggested by Crow on
the Renderbricks Discord (12 December 2026).

## What it does

- It finds out which part hangs on which, from the parts' real connection points.
- **Control objects** – animated spheres or boxes – run into the model. What they hit breaks off in fragments of a size you
  choose and is pushed away; without *Push* they only open the connections they touch. What still hangs together falls
  as one piece.
- Parts that stand give way when debris presses too hard on them (*Holds up to*).
- **Collections** say how groups of parts behave: *Breaks by control*, *Holds*, and *Anchored* for what stands fixed.
- Every connection can also be set by hand: cut it, open it at a chosen frame, or never.
- Trembling and slow sliding are taken out **after** the simulation, with sliders, without simulating again.
- The result is keyframes on your own parts. The file plays and renders without the add-on, every part can be edited by
  hand and is then left alone, and *Restore Original* brings the model back.

## First steps

1. Import the model with a Mecabricks importer and **save the .blend**. Simulations are kept in a folder
   `breakbricks` beside it.
2. Select a part. In the 3D view's sidebar open **Breakbricks**, choose the same `.zmbx` file and press **Prepare**.
3. Press **Add Control Object** and animate the ball so that it passes through the model. Its size is its reach.
4. **Preview Breaks** tells how many connections open and which parts come off in how many pieces, without simulating.
   *Fragment size* sets how many parts stay together; another *Seed* breaks the model differently.
5. **Simulate**, then play the timeline.
6. Still some unrest? Change *Standing still*, *Rest* and *After-slide* and press **Apply**. It takes a moment.

Optional: **Selection to New Group** makes a collection that holds or breaks differently; **Colliders** takes
collections the debris should land on. The floor under the model is built in and can be switched off.

Good to know:

- Control objects are Empties shown as Sphere or Cube. *Push strength* is how many times its own weight a part can be
  pushed with: lower, and the object passes through heavy chunks.
- A model prepared with an older version needs **Prepare** once more.
- *Scale feel* makes the debris fall like something larger than a toy.
- Pieces do not break again when they hit the ground. That is planned for a later version.
- The model must not be animated as a whole while it breaks.

## Install

Blender 5.3 or newer on Windows (x64), Linux (x64) or macOS (Apple silicon). There is no release yet; a zip for each
system is built with `python tools/build.py` and installed with *Install from Disk*.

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
