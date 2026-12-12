# Breakbricks

Breaks LEGO models in Blender where they are really connected: studs, pins, axles and clips let go one by one, instead
of the whole model bursting into loose parts.

**State:** idea stage, nothing built yet. Suggested by Crow on the Renderbricks Discord (12 December 2026).

## The idea

1. Read where the parts of a model can connect (LDraw parts: the snap data of the LDCad Shadow Library).
2. Find which parts of the assembled model actually are connected, and how strongly.
3. Turn these connections into breakable rigid body constraints.

Animal Logic describes the same approach for The LEGO Movie: glue constraint networks based on connectivity, for a
rigid body simulation (A. Baillet et al., "The LEGO Movie: Construction, Animation And Demolition", SIGGRAPH 2014).

---

LEGO® is a trademark of the LEGO Group, which does not sponsor, authorize or endorse this project.
