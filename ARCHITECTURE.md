# Architecture

Everything turns around the **break net**: which part hangs on which, where, and the frame at which each connection
opens. Control objects, collection rules and hand edits only write break frames; during the simulation pressure and knocks
can open more. What still hangs together is simulated as one rigid body; the result is repaired on plain pose arrays and written as
keyframes onto the original parts.

| Folder | Holds |
|---|---|
| `breakbricks/bbcore/` | the calculating core: no bpy, numpy only; runs in Blender, in the child process and under pytest |
| `breakbricks/bl/` | the Blender side: properties, part map, sampling the scene, writing keys, panel |
| `breakbricks/vendor/` | unchanged copies of bpy-free modules of the Renderbricks editor, with checksums (`tools/sync_vendor.py`) |
| `breakbricks/data/` | measured part list, connection points of the whole LDraw library derived from the LDCad Shadow Library (see `NOTICE.md`) |
| `breakbricks/wheels/` | `rapier3d`, unmodified, for three systems |
| `tests/core/` | Stage A (seconds, pre-commit), Stage B `models`, Stage C `engine`: `python tools/run_tests.py [all]` |
| `tests/blender/` | Stage D: `python tools/run_blender_tests.py` |

Units in `bbcore`: millimetres at real size, seconds, grams. A *pose* is seven numbers `x y z qw qx qy qz`.
*Model space* is the space of the `.zmbx` (mm, Y up); of an LDraw model it is LDraw's own, in mm and Y up. *Sim space* is world space in real millimetres (Z up).

## The way of the data

```
.zmbx, or the LDraw parts in the scene ──► Prepare (child process) ──► net.npz, shapes.npz, model.json
scene ──► sample.py ──► pipeline.plan ──► Breaks: what opens when, what leaves together ──► plan.npz (Preview), job.npz
job.npz ──► Simulate (child process) ──► raw.npz: poses and the breaks as they happened
raw.npz ──► repair ──► bake.py ──► keys on the parts
   ▲                      │
   └── Apply ◄── sliders ─┘   (no new simulation)
```

All files lie in `//breakbricks/<model>/` beside the .blend. Only settings and hand edits are in the .blend itself. The
files carry `constants.FORMAT`; data of another format is refused with what to press. Raise it when their content changes.

- **Prepare** (`bbcore/prepare.py`): reads the model, finds the connections (`net.py`), makes the shapes (`model.shapes_of`),
  fastens loose parts to the part whose visible surface they touch, not to one they stand inside of. It needs neither Blender nor the scene. `bl/scene.py` then matches the
  Blender objects to the file by their matrices.
- **Prepare of an LDraw model** (`bbcore/ldraw.py`): there is no file, `bl/prepare_op.py` hands the child process what the
  scene knows: part file, matrix and mesh of every part. `scene.ldraw_name` finds the part file (Renderdraw's notes, else
  the object's name). From the net on, everything is the same for both kinds.
- **Plan** (`bl/sample.py`, `bl/pipeline.py`, `bbcore/schedule.py`, `fragments.py`, `groups.py`, `chunks.py`): which parts
  the control objects run into and which fragment leaves with them, where controls without *Push* touch connections, what
  the collections and the hand layer say about it.
- **Simulate** (`bbcore/simulate.py`, `bonds.py`, `impact.py`, `load.py`, `engine_rapier.py`): one body per chunk; when a connection opens, the
  chunk is split and its children keep the motion they had at their own centre. `Bonds` holds which connections are open
  and records every break. After every step `Impact.look` reads the knocks and opens what they ask too much of.
- **Repair** (`bbcore/repair.py`, `flicker.py`): on plain pose arrays. Flicker is smoothed, standing parts are pinned, rest
  is held, the slow slide before it is shortened in time. Every part ends where the simulation ended. What is one chunk
  to the end of the run is repaired as one body: its parts never move against each other.
- **Bake** (`bl/bake.py`): one Action per model with one slot per moving part, keys only while it moves. A fingerprint
  of the keys tells hand-edited parts, which are then locked and lead the simulation instead of following it.

## Panel and Start Guide

`bl/panel.py` consists of `draw_*` functions, one per section. `bl/guide.py` draws its eight steps with the same functions, so a
control is never described in two places and a new one appears in both. The step the guide is in lives in the module
(`guide.State`), not in the scene: undo and saved files must not move it. Whether a step is done is read on every redraw,
therefore only from settings and lists, never by walking the parts. `bl/typeset.py` sets the texts justified; the break points
of long words are in `bl/hyphens.py`, written by `tools/hyphenate_guide.py` (run it after changing a text).

Two modules touch what is not ours. `bl/start.py` wraps the `execute` of the Mecabricks add-on for one import, to enter its file at the new
model, and opens the practice model as a copy. `bl/updates.py` reads what Blender knows of our extension repository and calls Blender's own
install; an update switches the add-on off, so `unregister` ends a running job first (`job.stop`).

`docs/REFERENCE.md` has an anchor for every control and `docs/TROUBLESHOOTING.md` a heading for every message;
`tests/blender/test_docs.py` fails when one is missing.

## Decisions worth knowing

- **How large an LDraw unit is, the model says itself.** Importers scale differently, and Prepare needs the size to a
  hundredth of a millimetre. Two first guesses (the meshes against their points, and the real size) are tried on the
  distances of parts that could be connected; the one more connections agree with wins and is then exact (`ldraw._ldu`).
  With fewer than ten connections every part's own guess is tried and the one that connects the most parts counts; the
  real size where none is better. `model.json` says which it was (`ldu_from`).
- **The topmost Empty is an LDraw model**, unless a model that says so itself lies below it: then it is a stage. LDraw importers mark none, and submodels are
  Empties too. Parts are all objects below it (`scene.below`), of a Mecabricks model only its direct children.
- **An LDraw part can hang below another part** (ImportLDraw joins minifigures so). Then its keys are relative to a moving
  parent: `bake.carriers` finds it, and a part that stands still gets keys too if what carries it moves. What carries a
  part of the hand layer is of the hand layer itself (`bake.hand_layer`), or it would drag it along.
- **Meshes with more than 100,000 vertices lose the triangles inside their studs** before the shapes are made: a baseplate
  with a logo on every stud took 40 seconds, now 3, with the same shape.
- **One set of shapes: pieces and studs.** A part is a few convex pieces that follow its visible form, each 0.05 mm
  smaller on every side (`bbcore/pieces.py`), and meets parts, floor and obstacles with them. A stud is solid once
  nothing covers it, and parts that reach into each other in the model meet once they have come apart
  (`bbcore/nesting.py`). One hull per part, cut off from its neighbours, let parts stick in each other (0.1.0).
- **A model breaks into fragments.** What a control runs into leaves with its fragment (`Breaks.unit`), about five parts by
  default; of a fragment that holds an anchored part only the part that is hit leaves. Collections that hold are never divided.
- **Known breaks and breaks that arise.** Hits, touches and hand edits are known before the simulation, and Preview shows
  them; the child process opens them at exactly these frames. On top, a standing part that is pressed harder than *Holds
  up to* twice running lets its unit go (`Bonds.give_way`): otherwise debris is jammed into what cannot move.
- **Breaking on impact: the load on every connection.** A chunk is one rigid body, so the engine knows nothing about the forces
  inside it. `load.py` takes the knocks of the last 4 ms, subtracts what merely moves the chunk as a whole and solves the rest
  as a net of springs in balance (`Solver`, direct, once per chunk). `use()` turns force and moment into newtons per stud; what
  asks for more than the hold opens. Four milliseconds, not a number of steps, or *Quality* would decide what breaks: the
  oldest step of the window only counts as far as they reach.
- **Where nothing met at speed there was no knock.** Below `STILL` the load is the weight of what lies there, and the rule of
  thumb in `use()` is too coarse for that. What a chunk carries lying still it goes on carrying, three times over
  (`Impact._carry`). So models lie and stand at every setting, however they were laid down. An obstacle that moves always
  knocks: a press is slow.
- **The model is its own measure.** The slider's 60 % is the *standard knock*: what a fall from the model's own length asks of its
  connections (`load.standards`). Each connection also holds at least three times what the model's own weight asks of it, or
  models that merely stand would fall apart, because `use()` is a rule of thumb.
- **At most one regroup per step**, after knocks and pressure were both looked at, in this order: what gives way under pressure
  takes chunks apart that the knocks still met whole. A regroup voids the contacts. The parts of a chunk that
  opened and were not knocked keep the motion from before the step (a chunk that slept: none); the knock met only the others.
  The knocks of other chunks stay in the window.
- **Most knocks are skipped, without an error.** `use()` is convex and grows in proportion, so the sum of |load| times what a unit load
  asks (`load.reach`) is an upper bound. Below the hold nothing needs solving.
- **Rapier leaves old impulses in contact points it did not solve** (a manifold's fifth point and up). Only the points listed in
  `manifold.data.solver_contacts` count (`RapierEngine.knocks`).
- **A pushing control has limited strength.** The engine only reports its contacts; the push is one impulse per body and
  step, at most *Push strength* times the body's weight (`RapierEngine._push`). An endlessly strong one presses parts into
  each other, and that trembles. What does not follow is mostly pressed onto what stands below it; after a few steps it is
  pushed level and a little up instead (`_out_of_the_way`), or the control would pass through it.
- **A filter for parts that sit in each other.** Rapier asks `engine_rapier._Partners` about every pair of colliders one
  of which carries the flag for it; pairs that still sit in each other (`Nest.inside`) do not meet, all others do. A part
  carries the flag only while it sits in a partner it could meet: one in another body, one of the two moving. Asked about
  every part with a partner, the Pet Shop took 53 s instead of 28 (2.9 million calls into Python); so it is 0.5 million
  and no slower. Obstacles carry a `user_data` no part has, or the filter would take them for part 0. Until 0.3.6 such
  pairs wore one of 30 colours of the collision groups, and on large models strangers that shared a colour with a partner
  fell through each other (Pet Shop: 108 pairs). `colour` and `blind` are still written, so that prepared models stay
  valid; nothing reads them.
- **What stays one chunk is repaired as one body.** Chunks only split, so the parts of one chunk in the last frame were
  one rigid body all along (`repair.rigid_groups` checks that on the raw poses; hand-led parts and what fails are
  repaired alone). Rest, slide and stop are decided once, on the track of the widest part, with the measures of the
  group: as still, as calm and as fast as its parts together; the others follow that track (`_carry`), and the second
  pass of the smoothing averages the group as one body. Decided per part, a part near the pivot of a turning chunk came
  to rest before its neighbour: 201 connected pairs of the Pet Shop moved more than 1 mm against each other, up to 7.4 mm.
- **Calm** comes from several measured choices together (`EngineSettings`): no reused contacts, eight solver iterations,
  simplified round pieces, a brake for bodies that rock on the spot, a limit for turning (small parts whirl like
  flicker), then the smoothing of whole chunks, each as one body, and of what stays together to the end. Judge a change
  over several ways of the ball, never by one run: single runs differ threefold (`tests/blender/test_acceptance.py`).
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
