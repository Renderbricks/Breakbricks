# Quick start

From nothing to your first broken LEGO® model, with a ready-made file: no importer, no account. Each line is one action.
Would you rather be led through it in Blender? Open the file from line 2 and press **Start Guide** at the top of the panel.

| # | In Blender | You see |
|---|---|---|
| 1 | Install Breakbricks: download the zip for your system from the [releases](https://github.com/Renderbricks/Breakbricks/releases), then *Edit → Preferences → Get Extensions → ⌄ → Install from Disk* (Blender 5.3 or newer) | a tab **Breakbricks** in the sidebar of the 3D view (press **N**) |
| 2 | Download `Breakbricks_Practice_1_Galaxy_Explorer.blend` from the same page, put it into a folder of its own and open it | a space ship |
| 3 | Click any part of the ship | the panel says *Model: Galaxy Explorer 928* |
| 4 | **Prepare** | *254 parts, 428 connections* |
| 5 | **Add Control Object**, then set **Size** to 0.03 m | a small ball in front of the ship |
| 6 | Frame 10: in the sidebar's *Item* tab set the ball to X 0, Y −0.24, Z 0.06 m, press **I** in the 3D view. Frame 50: Y +0.24 m, press **I** again | play the timeline: the ball flies through the ship, nothing breaks yet |
| 7 | Back in the tab **Breakbricks**: **Preview Breaks** | *136 parts come off in 25 pieces* |
| 8 | **Simulate** | a progress bar, then keyframes on the parts |
| 9 | Play the timeline | the ship breaks where its bricks are really connected |

The numbers in lines 4 and 7 are what we measured with exactly these values; a ball on another path gives others.

**Now play with it.** Change one thing, press **Simulate**, compare:

- **Fragment size** 1, then 12: loose bricks or large chunks?
- **Scale feel** 40 and a longer frame range: a toy or a real ship?
- Another **Seed**: the same hit, another break.

**Restore Original** brings the ship back at any time.

Go on with the [tutorial](TUTORIAL.md): three models, from this ship to a tower of more than 5,000 parts. Every button is
explained in the [reference](REFERENCE.md); if something does not work, look into [troubleshooting](TROUBLESHOOTING.md).

## Your view helps

Breakbricks is being tested. Three questions matter most to us:

1. Are the chunks the right size?
2. Do they fall with the right weight and speed?
3. What did you miss?

Answer on [Discord](https://discord.gg/z9QqqZhBTZ) or as an [issue](https://github.com/Renderbricks/Breakbricks/issues). A
screenshot of the panel tells us the settings you used.
