# Glossary

**Anchored.** Stands fixed in space and carries what is connected to it. By default these are the lowest parts of the model.

**Chunk.** Several parts that still hang together and move as one piece. A chunk can break again when it lands.

**Collider.** An object the debris can land on or bounce against, such as a table or a wall. Also called obstacle here.

**Connection.** Where two parts really hold each other: stud in tube, pin in hole, axle, clip. Breakbricks takes these places
from the LDCad Shadow Library, which describes where every part can connect.

**Control object.** An Empty in the form of a ball or a box that you animate through the model. It decides where and when the
model breaks.

**Empty.** Blender's object without a surface. The Empty above all parts is the model.

**Fragment.** A few neighbouring parts that come off together when a control object hits one of them. *Fragment size* says how
many, on average. Once it is off, it is a chunk.

**Group.** A collection of parts that behaves in its own way: it breaks, holds, or stands fixed.

**Locked.** No simulation changes this part any more. You lock parts yourself, or Breakbricks does when you edit their
keyframes.

**Model.** All parts below one Empty, as an importer leaves them.

**Part.** One brick, plate or other element: one object in the scene.

**Piece.** Whatever comes off separately, one part or a whole chunk. The preview counts pieces.

**Prepare.** Reading the model once: which part hangs on which, and what shape each one collides with.

**Raw simulation.** What the physics calculated, before it is calmed. It is kept beside the .blend file, so that the calming can
be repeated with other settings.

**Repair.** Taking out trembling and slow sliding after the simulation, without simulating again.
