# Known issues

What Breakbricks cannot do yet, or does in a way you should know. Version 0.3.9 Alpha.

## Not possible

- **Models that move as a whole while they break**, such as a flying ship or a driving car.
- **Submodels that are animated**, and models or submodels that are stretched along one axis.
- **Models made of Geometry Nodes instances.** Every part has to be an object.
- **Parts that bend or break themselves.** Only connections break.
- **Mesh objects as control objects.** Only Empties shown as Sphere or Cube work; parent one to your mesh.

## Good to know

- **How firmly real bricks hold is a rule of thumb.** We have not measured it. *Breaks on impact* and *Holds up to* are there
  to be set by eye.
- **Parts do not bounce.** Debris lands and stays, which can look a little sticky.
- **Single bars and axles** in holes and clips are not always recognised as connected. They then hang on the part they touch.
- **Very large fragments**, from about 25 parts, give more pieces instead of fewer.
- **Large baseplates take long to prepare.** With a logo on every stud and in high resolution, *Prepare* can run out of
  memory. Import such models in standard resolution and without logos.
- **Obstacles that change their form** keep the one of the first frame.
- **Modifiers that change the form of a part** are not seen by the simulation.
- **Prepare discards the last simulation data**, and undo does not bring that back. Simulate again afterwards.
- **Parts added after Prepare** are not noticed. Press *Prepare* again; a Mecabricks model has to be imported again.
- **Two Blender windows with the same file** get in each other's way. Work in one.
- **LDraw models** were tested with Renderdraw and ImportLDraw. Others work if every part is an object named after its part file
  (`3001.dat`) and all parts lie below one Empty.
- **Import from Mecabricks** and *Open Practice Model* are only there while the panel shows no
  model. It keeps showing the only prepared model of a scene: bring in a second one with *File → Import*, or start a new scene.
- **Tested on Windows.** On Linux and macOS only the physics engine has been tested, not the whole add-on. Reports are welcome.
