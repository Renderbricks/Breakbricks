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

## The way of the data

```
.zmbx ──► Prepare (child process) ──► net.npz, shapes.npz, model.json
scene ──► sample.py ──► pipeline.plan ──► break frames, chunks per frame ──► job.npz
job.npz ──► Simulate (child process) ──► raw.npz ──► repair ──► bake.py ──► keys on the parts
                                             ▲                     │
                                             └──── Apply ◄─ sliders ┘   (no new simulation)
```

All files lie in `//breakbricks/<model>/` beside the .blend. Only settings and hand edits are in the .blend itself.

- **Prepare** (`bbcore/prepare.py`): reads the model, finds the connections (`net.py`), makes the shapes (`shapes.py`),
  fastens loose parts to what they touch. It needs neither Blender nor the scene. `bl/scene.py` then matches the
  Blender objects to the file by their matrices.
- **Plan** (`bl/sample.py`, `bl/pipeline.py`, `bbcore/schedule.py`, `groups.py`, `chunks.py`): where the control objects
  touch connections, what the collections and the hand layer say about it, and which parts form one body at each frame.
- **Simulate** (`bbcore/simulate.py`, `engine_rapier.py`): one body per chunk; when a connection opens, the chunk is
  split and its children keep the motion they had at their own centre.
- **Repair** (`bbcore/repair.py`): on plain pose arrays. Standing parts are pinned, rest is held, the slow slide before it
  is shortened in time. Every part ends where the simulation ended.
- **Bake** (`bl/bake.py`): one Action per model with one slot per moving part, keys only while it moves. A fingerprint
  of the keys tells hand-edited parts, which are then locked and lead the simulation instead of following it.

## Decisions worth knowing

- **One set of shapes: pieces and studs.** A part is a few convex pieces that follow its visible form, each 0.05 mm
  smaller on every side (`bbcore/pieces.py`), and meets parts, floor and obstacles with them. A stud is solid once
  nothing covers it, and parts that reach into each other in the model meet once they have come apart
  (`bbcore/nesting.py`). One hull per part, cut off from its neighbours, let parts stick in each other (0.1.0).
- **No half-space as the floor:** hulls pass through Rapier's; flat obstacles are thick slabs.
- **Child processes** for both long jobs: Blender stays usable and Esc always works. `bl/job.py` drives them; an operator
  is a generator that runs from a timer, or straight through in background mode. They report through
  `progress.json` and stop when a file `cancel` appears.
- **Whose keys, whose simulation.** Keys are ours where a part carries `bb_fingerprint`; our Actions carry `breakbricks`, and
  only what nobody uses any more is removed, because copied models share Actions. `raw.json` and the Empty (`bb_run`) carry the
  same id: after undo, or beside another version of the .blend, *Apply* refuses instead of writing a foreign result.
- **`bbcore` never imports bpy**, `bl` never computes physics. `bbcore/engine.py` is the seam for another engine.

## Building and checking

| Command | Does |
|---|---|
| `python tools/build.py [folder]` | one extension zip per system |
| `python tools/run_blender_tests.py --zip FILE` | the Blender tests against that zip, installed into an empty user folder |
| `python tools/make_fixture.py` | a test scene from a `.zmbx` (run inside Blender) |
| `python tools/sync_vendor.py` | copies the editor modules and the part list again and records their checksums; a test compares them |
| `python tools/build_points.py` | `data/points.json.gz` from the LDCad Shadow Library |
