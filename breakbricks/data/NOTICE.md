# Sources and licences of the data in this folder

**points.json.gz** – connection points of LDraw parts, derived from the **LDCad Shadow Library** by Roland Melkert and
contributors, <https://github.com/RolandMelkert/LDCadShadowLibrary>. The commit it was built from is in the file itself
(`_source`). Changes: every connection was reduced to its start, axis, length and connector type, and parts
with the same connections are stored once (`tools/build_points.py`).
Most parts have no description of their own there: their points come from the parts and primitives they are built of. Which
these are and where they sit was read from the part files of the **LDraw Parts Library** (<https://www.ldraw.org>) by the
LDraw.org contributors, licensed under CC BY 4.0 and in part CC BY 2.0, its unofficial parts included, and from
corrections to them by Renderbricks (CC BY 4.0). Only positions were taken, no geometry.
Licence of the source and of this derived file: **Creative Commons Attribution-ShareAlike 4.0 International**
(CC BY-SA 4.0), full text in `LICENSE-CC-BY-SA-4.0.txt`.

**parts.csv, colours.csv** – which LDraw part each Mecabricks part corresponds to, measured by Renderbricks.

Part numbers and geometry names follow the LDraw Parts Library (<https://www.ldraw.org>) and Mecabricks
(<https://www.mecabricks.com>); no geometry of either is contained here.

LEGO® is a trademark of the LEGO Group, which does not sponsor, authorize or endorse this project.
