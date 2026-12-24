# Reference – every button and setting

From top to bottom, as the panel shows it: 3D view → sidebar (**N**) → tab **Breakbricks**. New here? The
[quick start](QUICKSTART.md) takes a few minutes, the [tutorial](TUTORIAL.md) explains it with three models. Words such as
*part*, *chunk* and *connection* are explained in the [glossary](GLOSSARY.md).

The panel shows the model of the selected object. If the scene holds only one prepared model, it stays on that one, unless you
select a part of another model.

| Section | What for |
|---|---|
| [Start Guide](#start-guide) | eight steps through the add-on |
| [A model](#a-model) | import one or open the practice model, while the panel shows none |
| [Updates](#updates) | a new version, only when there is something to say |
| [Model](#model) | read the model, change connections by hand |
| [Groups](#groups) | collections that hold, break or stand fixed |
| [Control Objects](#control-objects) | what breaks the model, where and when |
| [Colliders](#colliders) | what the debris lands on |
| [Simulate](#simulate) | how it falls and breaks |
| [Repair](#repair) | calm the result without simulating again |
| [Result](#result) | keep parts, or bring the model back |

## Start Guide

### Start Guide
<a id="op_guide_start"></a>
Opens eight steps in place of the panel. Each one explains one thing, shows only the controls it speaks of, tells you
whether the step is done and proposes something to try. **Next** turns blue when the step is done, but you can always go
on. The cross at the top closes the guide; your work stays as it is.

## A model

Shown while the panel shows no model. It keeps showing the only prepared model of a scene, so start a new scene for the next one.

### Import from Mecabricks
<a id="op_import_mecabricks"></a>
Starts the Mecabricks add-on by Nicolas 'Scrubs' Jarraud, Lite (free) or Advanced (paid), to import a `.zmbx` file. Breakbricks
has no importer of its own; without the add-on the button is grey and three links lead to the shop. After the import the
`.zmbx` file is already entered under [File](#zmbx_path), and if the scene has never been saved, Blender's save dialog opens
with the model's name. LDraw models are imported with their own add-on under *File → Import*.

### Open Practice Model
<a id="op_practice_open"></a>
Saves a copy of a small spaceship where you like, and opens it. It needs no importer and no download. If your present scene
has unsaved changes, Blender asks first (unless you switched off *Save Prompt* in the Preferences). A larger practice model is on
the [download page](https://github.com/Renderbricks/Breakbricks/releases).

## Updates

Blender itself looks for a new version when it starts, if Breakbricks was installed from its update repository and
*Allow Online Access* is on in the Preferences. The panel then begins with the line *… is available* and the button
**Update**. Breakbricks never goes online by itself. How to install it from the repository: [README](../README.md#install).

### Add Update Repository
<a id="op_add_update_repo"></a>
Shown when Breakbricks was installed from a file, which gets no updates. Adds the address of the repository to the Preferences.
Then uninstall this copy under *Get Extensions* and install Breakbricks again from the list there, once.

### Open Extensions
<a id="op_open_extensions"></a>
Shown when the repository is there, but this copy still comes from a file. Opens the Preferences where you uninstall it and
install the one from the repository.

## Model

### File
<a id="zmbx_path"></a>
Only for Mecabricks models: the `.zmbx` file the model was imported from. Breakbricks reads the part numbers from it,
because the imported objects do not carry them. The file must be the one of this model, in the same state. An LDraw model
has no such field: its parts are read from the scene.

### Prepare
<a id="op_prepare"></a>
Finds out which part hangs on which and gives every part a simple shape to collide with. Needed once per model, and again
after you moved parts or scaled the model. In an LDraw model you may also add and delete parts; a Mecabricks model has to match its
file, so import it again after such a change. The .blend file has to be saved first, because the data is kept in a folder
`breakbricks` beside it. If you move the .blend file, move that folder too.

Below the button you then read how many parts and connections were found. *Parts without a known connection* are normal:
see [Fasten loose parts](#auto_fasten). Preparing again discards the last simulation data; what you set by hand stays, and so do
the keyframes on the parts, until you simulate again or restore the original.

### Fasten loose parts
<a id="auto_fasten"></a>
On by default. A few parts have no connection Breakbricks knows, for instance a bar that merely sits in a clip. With this
setting they hang on the part they touch. Switched off, they fall on their own from the first frame.

### Select Loose
<a id="op_select_loose"></a>
Selects the parts without a known connection, so that you can check them. If one of them falls although it should hold, use
[Fasten](#op_fasten).

### Fasten
<a id="op_fasten"></a>
Hangs the selected parts on the active one, the part you selected last. Select at least two parts. For a part that comes
off although it should hold.

### Cut
<a id="op_cut"></a>
Separates the selected parts from the rest of the model, from the first frame on. Among each other they stay connected. For a
model that is already broken when the shot begins.

### Release at Frame
<a id="op_release_at_frame"></a>
The selected parts come off at the current frame, as one piece, without anything touching them. Go to the frame first, then
press the button. Good for something that hangs or overhangs, such as a wing.
What stands on other parts stays there until something pushes it.

### Never Release
<a id="op_keep"></a>
The selected parts never come off each other, nor off what they are connected to, whatever hits them. For something that has
to survive the shot. If a whole group should stay together but may fall, [Holds](#group_behaviour) is the better choice.

### Clear
<a id="op_clear_overrides"></a>
Forgets everything that was fastened, cut, released or kept by hand at the selected parts. The number beside it counts the
connections set by hand in the whole model.

## Groups

A group is a collection from your scene that behaves in its own way. Parts that are in no listed collection break by control.

### Add Group
<a id="op_group_add"></a>
The **+** beside the list. Adds the collection of the selected object.

### Remove Group
<a id="op_group_remove"></a>
The **−** beside the list. Takes the collection off the list; the collection and its parts stay in the scene.

### Move Group
<a id="op_group_move"></a>
The arrows beside the list. The order only matters when a part is in several listed collections side by side: then the upper
one counts.

### Selection to New Group
<a id="op_group_from_selection"></a>
Moves the selected parts into a new collection and adds it to the list. The quickest way to a group. Tip: in the Outliner,
right-click the Empty of a submodel and choose *Select Hierarchy* to select a whole roof or floor.

### Behaviour
<a id="group_behaviour"></a>
The menu in each row of the list.

- **Breaks by control:** connections open where a control object touches them. The usual behaviour.
- **Holds:** the group stays in one piece. It can still come off and fall as a whole.

### Anchored
<a id="group_anchored"></a>
The pin in each row of the list. The parts of this collection stand fixed in space and carry what is connected to them. For a
wall that should stay, or a model that hangs from the ceiling.

### Anchor
<a id="anchor_mode"></a>
What stands fixed besides the pinned groups.

- **Lowest parts:** the parts the model stands on. Right for most models.
- **None:** only the groups with a pin. Without any, the whole model is free and falls from the first frame.

## Control Objects

A control object is an Empty that you animate through the model. It decides where and when the model breaks. A model can have
several.

### Add Control Object
<a id="op_control_add"></a>
Puts a ball at the 3D cursor, five centimetres in radius at the size of the real bricks. It lies in a collection of its own,
*BB Controls*. Animate it with keyframes as you would any object. The settings below show while it is the active object.

### Shape
<a id="control_shape"></a>
**Sphere** or **Cube**. Blender lists other shapes as well; Breakbricks ignores those.

### Size
<a id="control_size"></a>
The reach of the control object. A small one punches a hole, a large one clears a wall. If you animate the size, the object
still opens connections but no longer pushes.

### Push
<a id="control_push"></a>
On: the object runs into the model like a solid thing. What it hits breaks off in fragments and is pushed away. Off: it passes
through like a ghost and only opens the connections it touches. Parts with nothing below them then drop: signs, balconies,
overhanging pieces. Bricks that stand on each other stay standing, even without a connection, so a wall does not collapse
this way. For that, use *Push*.

### Push strength
<a id="control_strength"></a>
How many times its own weight a part can be pushed with. At a low value heavy chunks resist and the object passes through
them. Raise it for a wrecking ball, lower it for a nudge.

### Delay
<a id="control_delay"></a>
Frames between the touch and the break.

### Spread
<a id="control_spread"></a>
Only without *Push*. The connections open up to this many frames later, each at its own time. A higher value looks like slow
crumbling, 0 like a clean cut.

### Seed
<a id="control_seed"></a>
Only without *Push*. Another number spreads the breaks differently in time.

### Fragment size
<a id="fragment_size"></a>
How many parts stay together where something runs into the model, on average. At 1 every part that is hit comes off alone,
which looks like loose bricks. The default of 5 gives small chunks; around 12 gives larger ones that can break again when they
land. Very large values, from about 25, give more pieces rather than fewer.

### Seed
<a id="fragment_seed"></a>
Another number divides the model into other fragments. This is the seed below *Fragment size*; the control object has
[one of its own](#control_seed). Change it when you like the settings but not this particular break.

### Preview Breaks
<a id="op_preview"></a>
Works out which connections open in which frame, without simulating. Takes seconds. It counts what the control objects and your
settings open; what breaks later, when chunks land, only the simulation can tell.

If it warns that parts *fall from the first frame*, they are not held by anything: look at [Anchor](#anchor_mode) and
[Fasten loose parts](#auto_fasten).

### Select Released
<a id="op_select_released"></a>
Selects the parts that are free at the current frame, as the last preview has it. Shown after a preview.

## Colliders

### Floor under the model
<a id="floor"></a>
An endless, invisible floor at the height the model stands on. Switch it off when the debris should fall further or land on
your own objects.

### Add Colliders
<a id="op_collider_add"></a>
The **+** beside the list. Adds the collection of the selected object: all meshes in it become obstacles, such as a table, a
street or a wall. Select the obstacle, not the model. The built-in floor is switched off, because your objects now are the
floor; you can switch it on again. Obstacles may move. An obstacle that changes its form keeps the one of the first frame.

### Remove Colliders
<a id="op_collider_remove"></a>
The **−** beside the list. Takes the collection off the list; the objects stay in the scene.

## Simulate

### Quality
<a id="substeps"></a>
Calculation steps per frame. Raise it for fast hits, tall piles, or when parts pass through each other. The time grows with it.

### Scale feel
<a id="scale_feel"></a>
How large the model should feel. At 1 it falls like the toy on a table: fast. Higher values fall slower, like something that
many times as big. If the debris seems to drop too quickly for your shot, this is the setting to change. Around 40 a minifigure
feels as tall as a person.

Two things change with it: the fall takes longer, so give the scene more frames. And the control object keeps its speed, which
is now fast compared with the falling debris, so it hits harder. Let it move more slowly too if the parts fly too far.

### Friction
<a id="friction"></a>
How strongly parts hold on to each other and to the floor. Lower values let debris slide further.

### Holds up to
<a id="hold_n"></a>
Parts that still stand give way when debris presses on them harder than this, in newtons. Lower values let more of the model
collapse under its own debris. At 0 standing parts never give way.

### Breaks on impact
<a id="impact"></a>
How easily falling chunks break again when they land or are hit. At 0 % they never do. The slider measures itself by the
model, so the same value breaks a small and a large model about alike. How firmly real bricks hold is not in it: it is a rule of
thumb. For more and smaller second breaks raise [Fragment size](#fragment_size) too, so that larger chunks come off first.

A fall from the model's own length gave, over seven models from 209 to 2,710 parts, so many pieces per 100 parts:

| 0 % | 20 % | 50 % (default) | 80 % | 100 % |
|---|---|---|---|---|
| the model stays whole | 2 to 9 | 6 to 15 | 13 to 47 | 19 to 58 |

### Simulate
<a id="op_simulate"></a>
Lets the released parts fall over the frame range of the scene and writes the result as keyframes onto your parts. The bar shows the frame being
calculated. **Esc** cancels and leaves your parts as they were; only while the finished result is being written it is too late for that. A new simulation replaces the keyframes of the last one, except on
[locked](#op_lock) parts.

## Repair

Trembling and slow sliding are taken out after the simulation. You can change these settings and press **Apply** as often as you
like: it starts from the raw simulation every time and never simulates again.

### Smooth flicker
<a id="smooth"></a>
Takes out what jerks to and fro from one frame to the next.

### Standing still
<a id="still_mm"></a>
Parts that never leave their place by more than this many millimetres do not move at all.

### Rest
<a id="rest_mm"></a>
What moves slower than this, in millimetres per frame, counts as lying still. Higher values calm the pile earlier; too high,
and parts stop while you can still see them move.

### After-slide
<a id="slide"></a>
How much of the slow sliding before the rest is kept in time. At 0 the parts get there quickly, at 1 they slide as long as the
simulation let them. Every part ends in the same place either way.

### Apply
<a id="op_apply_repair"></a>
Calms the result with the settings above. Takes a moment, not a new simulation.

### Check Last Frame
<a id="op_check_rest"></a>
Lets the last frame go on for a second and selects the parts that would still fall. If there are any, give the scene more
frames and simulate again.

## Result

The line at the top says how many parts move, how many gave way under pressure, how many connections opened on impact and how
many parts are locked. The result is ordinary keyframes: the file plays and renders without Breakbricks.

### Lock Selected
<a id="op_lock"></a>
Keeps the selected parts as they are now. No later simulation changes them, and the other parts react to them. Parts whose
keyframes you edit by hand are locked by themselves the next time.

### Unlock
<a id="op_unlock"></a>
Gives the selected parts back to the simulation: the next one replaces the keyframes Breakbricks wrote. Parts with keyframes
you made yourself go on moving by them.

### Restore Original
<a id="op_restore"></a>
Takes the keyframes off and puts the model back as it was before the first simulation. Locked and edited parts are left alone;
to put those back too, tick **Locked parts too** in the box that opens at the bottom left of the 3D view.
