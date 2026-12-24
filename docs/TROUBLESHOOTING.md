# Troubleshooting

First what looks wrong without a message, then every message of the add-on in its own words (… stands for a name or a
number). Not listed, or the advice does not help? Tell us on [Discord](https://discord.gg/z9QqqZhBTZ) or open an
[issue](https://github.com/Renderbricks/Breakbricks/issues), with the message, your Blender version and, if you can, the file.

## Something looks wrong

**Nothing breaks.** The control object does not touch the model within the frame range. Play the timeline and watch it pass
through. Press [Preview Breaks](REFERENCE.md#op_preview): it says how many connections open. If you moved the ball and no
keyframe was set, press **I** again.

**The whole model falls at the first frame.** Nothing holds it. Set [Anchor](REFERENCE.md#anchor_mode) to *Lowest parts*, or
pin a group.

**Single parts drop off although nothing touched them.** They have no connection Breakbricks knows. Switch on
[Fasten loose parts](REFERENCE.md#auto_fasten), or select the part, then the one it belongs to, and press
[Fasten](REFERENCE.md#op_fasten).

**Every brick comes off alone.** Raise [Fragment size](REFERENCE.md#fragment_size).

**The parts look too heavy and drop too fast.** A real toy falls that fast. For something larger raise
[Scale feel](REFERENCE.md#scale_feel).

**The debris trembles or never quite comes to rest.** Give the scene more frames, then raise
[Rest](REFERENCE.md#rest_mm) and press **Apply**.

**The ball passes through the model.** Raise [Push strength](REFERENCE.md#control_strength), and
[Quality](REFERENCE.md#substeps) if it is very fast.

**A part does not move with the others any more.** It is locked, or you edited its keyframes. Select it and press
[Unlock](REFERENCE.md#op_unlock).

**Prepare takes very long or stops with a memory error.** Large baseplates in high resolution with a logo on every stud are the
usual reason. Import the model again in standard resolution and without logos on the studs.

## A button is grey

Hold the mouse over it, Blender says why. *Prepare the model first*: do that. *Save the .blend file first*: Breakbricks keeps its
data beside the file. *Breakbricks is busy*: wait for the bar, or press Esc. *Select a part of a Mecabricks or LDraw model*: click
a part of the model.

## Installing and updating

### "Breakbricks is already enabled from another installation"
Two copies are installed, for example one from a file and one from the update repository. Uninstall one of them under
*Preferences → Get Extensions*, then switch the other one on.

### "The update repository could not be added: …"
Add it by hand: *Preferences → Get Extensions → Repositories → + → Add Remote Repository*, with the address in the
[README](../README.md#install).

## Choosing the model

### "The practice model cannot be saved into the add-on's folder: choose another place"
Blender replaces that folder with every update, and your work with it. Choose a folder of your own.

### "This file is open in Blender: choose another name"
The copy would overwrite the file you are working in. Give it another name.

### "The practice model could not be copied: …"
The rest of the line is what the system says. Usually the folder does not exist or you may not write there: choose another one.

### "Select a part of a Mecabricks or LDraw model"
Click any part of the model in the 3D view. If the message stays, the object is not a part Breakbricks knows: a model from another
importer needs one object per part, named after its LDraw part file, such as `3001.dat`.

### "These parts belong to no Empty"
The parts are LDraw parts, but nothing holds them together. Add an Empty, select all parts, the Empty last, and press
**Ctrl+P** → *Object (Keep Transform)*. The Empty is the model.

### "This model is made of Geometry Nodes instances"
Its parts are no objects of their own and cannot move alone. Import the model again with one object per part.

### "Save the .blend file first" / "Save the .blend file first: Breakbricks keeps its data beside it"
Save the file, then press the button again.

### "(deleted)"
A collection in the list no longer exists. Take the row off with **−**.

## Prepare

### "Name the .zmbx file of the model. There is no file …"
Choose under [File](REFERENCE.md#zmbx_path) the `.zmbx` you imported this model from. If a path is shown, the file was moved or
renamed.

### "There is no file …"
The `.zmbx` file was there a moment ago and is not any more. Choose it again.

### "… is no readable .zmbx (…)"
The file is damaged or something else. Download the model from Mecabricks again.

### "… has … parts, the model in the scene …: this is not its file, or parts were added or deleted"
Choose the file this model was imported from. If it is the right one, parts were deleted or copied in Blender: import the model
again.

### "The scene does not match the file"
Most parts stand elsewhere than in the file, so it is probably another model, or another version of it. Choose the right file. A
few parts you moved yourself do no harm.

### "The model's scale must be the same on all three axes"
The model is stretched or mirrored. Give its Empty the same positive scale on X, Y and Z.

### "No part of this model is connected to another one"
The importer changed the size or the origin of the parts one by one. Import the model with Renderdraw or ImportLDraw.

### "… has no parts of a Mecabricks import" / "… has no parts of an LDraw import"
The Empty holds no parts Breakbricks can read. Click a part of the model itself. If the parts were renamed, import the model again.

### "… objects are not from this file" / "… objects are no LDraw parts"
These objects lie below the model's Empty but are no parts of it. They are left out and do not break. Nothing to do, unless one of
them should.

### "Prepared by an older Breakbricks: press Prepare" / "This model was prepared by an older Breakbricks: press Prepare"
Press **Prepare** once. What you set by hand stays.

### "Prepare the model first"
Press **Prepare**.

### "The prepared data is missing: run Prepare"
The folder `breakbricks` beside the .blend file is gone, perhaps because only the .blend was copied. Copy the folder too, or press
**Prepare** again.

### "… is a copy of …: press Prepare once, so that it gets its own data"
You duplicated a prepared model. Press **Prepare** with the copy selected.

### "… parts were deleted since Prepare: run Prepare again" / "… parts were moved since Prepare: run Prepare again" / "The model was scaled since Prepare: run Prepare again"
The model is no longer the one that was prepared. If you did not mean to change it, undo. Otherwise press
**Prepare** again; a Mecabricks model with deleted parts has to be imported again.

## Control objects, groups and colliders

### "Only Empties as Sphere or Cube work"
Set **Shape** to *Sphere* or *Cube*. A mesh cannot be a control object: add one with **Add Control Object** and parent it to your
mesh.

### "… has the size zero at times and does not push" / "… changes its size: it releases but does not push"
A control object only pushes while its size stays the same. Move it instead of scaling it, or accept that it only opens connections.

### "Select an object that is in a collection of its own"
The object lies directly in the scene. Put it into a collection first (**M** in the 3D view), then press **+**. For parts of the model
**Selection to New Group** does it in one step.

### "… is in the list already"
Nothing to do.

### "Select the obstacle, not the model"
The **+** of *Colliders* takes the collection of the object you selected. Click the table, the street or the wall first.

### "The built-in floor is off now: your objects are the floor"
A hint, not an error. If the debris should land on both, switch [Floor under the model](REFERENCE.md#floor) on again.

### "… has no faces and is no obstacle"
Curves and empty meshes stop nothing. Convert the object to a mesh with faces.

### "… changes its size: as an obstacle it keeps the size of frame …"
Obstacles may move and turn, but not grow.

### "… is disabled in viewports or not in the view layer and left out"
Switch the object on in the Outliner (the monitor icon) if it should take part.

## By hand

### "Select parts of the model"
Something else is selected. Click one or more parts.

### "Select two or more parts: the others are fastened to the active one"
Select the loose part, then with **Shift** the part it should hang on.

### "The selection is not connected to anything" / "The selection is not connected to anything else"
There is no connection left to change. For a part that should hold use **Fasten**.

### "… is moved by hand but disabled in viewports or not in the view layer: its motion cannot be read"
A part with keyframes of your own is switched off. Switch it on in the Outliner, or delete its keyframes.

### "… parts were edited by hand: kept and locked"
You changed keyframes of these parts. Breakbricks leaves them alone from now on. **Unlock** gives them back to the simulation.

## Preview and Simulate

### "Nothing is released: no control object touches a connection, and every part is held"
Move the control object into the model, make it larger, or set its keyframes within the frame range of the scene.

### "… parts fall from the first frame"
Nothing holds these parts. Wanted? Then ignore it. Otherwise see [Anchor](REFERENCE.md#anchor_mode).

### "Press Preview Breaks first"
**Select Released** shows what the last preview found. Press **Preview Breaks**.

### "The scene's frame range is empty"
The last frame must come after the first one: *Output* properties → *Frame Range*.

### "… is animated: models that move as a whole come in a later version"
The model must stand still while it breaks. Remove the animation of its Empty.

### "The calculation stopped unexpectedly (code …), nothing was changed. Details: …"
A bug, or too little memory. Your scene is as before. Close other large programs and try once more. If it happens again, please send
us the file named in the message.

### "There is no simulation yet: press Simulate"
**Apply** and **Check Last Frame** need a simulation. Press **Simulate**.

### "The simulation beside this file was made in another version of the scene, or was undone: press Simulate"
The scene and the stored simulation do not belong together, for instance after an undo. Press **Simulate** again.

### "… parts would still move"
**Check Last Frame** selected them: they would fall on after the end. Set the end of the scene later and simulate again.
