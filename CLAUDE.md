# Breakbricks

LEGO models in Blender that break at their real connections (maintainer, 12.12.2026: „Wir legen dafür ein weitere
Projekt an.“ – „Und lege dafür ein weiteres GitHub Projekt an.“; name chosen the same day). The idea came from Crow on
Discord, the connection data of LDCad from the maintainer.

**Entry for a new session:** `_CLAUDE_\README.md` (state, findings, open points).

## Rules of work

- Version 0.1.0 is built (14.12.2026) after `_CLAUDE_\design\261213_Breakbricks_Konzept.md`; `ARCHITECTURE.md` explains it.
  Larger additions (breaking on impact, moving models) start with the design dialogue, not with code.
- **Snap data exists already – do not write a second reader.** `editor\renderbricks_editor\ldraw_snap.py` and
  `points.py` in `F:\_GitHub_\Renderbricks\260925_Renderbricks` read the LDCad Shadow Library. Changes there go as a
  handover to that project.
- **LDCad Shadow Library** (Roland Melkert and contributors): CC BY-SA 4.0 – name the source, keep the licence with any
  copy or derived data. Studio's connectivity is never read (its licence forbids it).
- Research, models, runs and references stay in the git-ignored `_CLAUDE_\` (own local git).
