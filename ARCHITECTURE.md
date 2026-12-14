# Architecture

Everything turns around the **break net**: which part hangs on which, where, and the frame at which each connection
opens. Control objects, collection rules and hand edits only write break frames. What still hangs together is simulated
as one rigid body; the result is repaired on plain pose arrays and written as keyframes onto the original parts.

| Folder | Holds |
|---|---|
| `breakbricks/bbcore/` | the calculating core: no bpy, numpy only; runs in Blender, in the child process and under pytest |
| `breakbricks/bl/` | the Blender side: properties, part map, sampling the scene, writing keys, panel |
| `breakbricks/vendor/` | unchanged copies of bpy-free modules of the Renderbricks editor, with checksums (`tools/sync_vendor.py`) |
| `breakbricks/data/` | measured part list, connection points derived from the LDCad Shadow Library (see `NOTICE.md`) |
| `breakbricks/wheels/` | `rapier3d`, unmodified, for three systems |
| `tests/core/` | Stage A (seconds, pre-commit), Stage B `models`, Stage C `engine`: `python tools/run_tests.py [all]` |
| `tests/blender/` | Stage D: `python tools/run_blender_tests.py` |

Units in `bbcore`: millimetres at real size, seconds, grams. A *pose* is seven numbers `x y z qw qx qy qz`.
*Model space* is the space of the `.zmbx` (mm, Y up). *Sim space* is world space in real millimetres (Z up).
