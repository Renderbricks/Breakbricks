# Credits and licences

Breakbricks is free software under the GNU General Public License, version 3 or later (`LICENSE`).

It stands on the work of others:

- **Rapier**, the physics engine, by Dimforge (<https://rapier.rs>), shipped unmodified as the Python package
  `rapier3d` in `wheels/`. Apache License 2.0, text in `licenses/Apache-2.0.txt`.
  The Rust packages compiled into it that have other licences (MIT, BSD, Zlib): `licenses/rapier3d-components.txt`.
- **LDCad Shadow Library** by Roland Melkert and contributors
  (<https://github.com/RolandMelkert/LDCadShadowLibrary>): where bricks connect. CC BY-SA 4.0; what was derived from it
  and how is written in `data/NOTICE.md`.
- **LDraw Parts Library** (<https://www.ldraw.org>) by the LDraw.org contributors (CC BY 4.0 and CC BY 2.0) and **Mecabricks**
  by Nicolas Jarraud (<https://www.mecabricks.com>): part numbers and the models this add-on works with; from LDraw's part
  files also how parts are built of others, see `data/NOTICE.md`. No geometry of either is
  contained here, except in the practice model.
- **The practice model** `practice/Breakbricks_Practice_1_Galaxy_Explorer.blend`: LEGO set 928 (1979), LDraw file by Willy
  Tschager [Holly-Wood], from the LDraw.org Official Model Repository (<https://omr.ldraw.org>), CC BY 2.0
  (<https://creativecommons.org/licenses/by/2.0/>). Changed: converted to Blender, only the space ship and its pilot. Its parts
  come from the LDraw Parts Library named above.
- **ImportLDraw** by Toby Nelson (<https://github.com/TobyLobster/ImportLDraw>) and **Renderdraw** by Renderbricks, a fork of
  **ldr_tools_blender** by ScanMountGoat (<https://github.com/ScanMountGoat/ldr_tools_blender>): the importers whose LDraw
  models this add-on was tested with. No code of theirs is contained here.
- **Blender** (<https://www.blender.org>) and **NumPy** (<https://numpy.org>), which Blender brings along.
- **Physika** by voyager-so (<https://github.com/voyager-so/physika>, engine under MIT or Apache License 2.0): the idea of working
  out the load on every connection inside a rigid chunk from an elastic net in balance. The code here is written anew.
- The idea of breaking models at their connections came from Crow, on the Renderbricks Discord, and so did the wish that
  chunks break again when they land.

LEGO® is a trademark of the LEGO Group, which does not sponsor, authorize or endorse this project.
