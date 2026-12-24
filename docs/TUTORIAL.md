# Tutorial: three models

Three models, each larger than the last, and each teaches something new. Take them in this order: the second builds on the
first. Every step says what to do and what you should then see. All numbers were measured with exactly the values given here, in
version 0.3.8 Alpha. Times are from a fast desktop computer that was busy with other work, so take them as a rough guide.

| | Model | Parts | You learn | From |
|---|---|---|---|---|
| 1 | [Space ship](#1-the-space-ship) | 254 | the whole way once: prepare, ball, preview, simulate, fragments, scale | practice file |
| 2 | [Pet Shop](#2-the-pet-shop) | 2,075 | groups, anchors, obstacles, parts released by hand | practice file |
| 3 | [Tower](#3-the-dark-tower) | 5,584 | a large model from Mecabricks, slow heavy falls | your own download |

You need Blender 5.3 or newer with [Breakbricks installed](../README.md#install). The two practice files are on the
[release page](https://github.com/Renderbricks/Breakbricks/releases) beside the add-on. Put each into a folder of its own:
Breakbricks keeps its data in a folder `breakbricks` beside the file.

Words such as *part*, *chunk* and *fragment* are in the [glossary](GLOSSARY.md).

## 1. The space ship

`Breakbricks_Practice_1_Galaxy_Explorer.blend`: the Galaxy Explorer from 1979, one of the best-known space ships of the
LEGO® Space series. Small enough that every try takes only seconds.

### Prepare

1. Open the file, press **N** in the 3D view and choose the tab **Breakbricks**.
2. Click any part of the ship. The panel says *Model: Galaxy Explorer 928*.
3. Press **Prepare**.

You see *254 parts, 428 connections*. Breakbricks now knows every stud that sits in another part. That is what makes the difference
from a usual explosion: the ship will come apart where real bricks come apart.

<!-- image 1: the ship and the panel after Prepare; markers 1 tab, 2 model line, 3 Prepare, 4 count -->

### Let a ball fly through

4. Press **Add Control Object**. A ball appears at the 3D cursor and is selected.
5. Set **Size** to 0.03 m.
6. Go to frame 10. In the sidebar's *Item* tab set the location to X 0, Y −0.24, Z 0.06 m. Press **I** in the 3D view.
7. Go to frame 50. Set Y to 0.24 m, press **I** again.
8. Play the timeline. The ball passes through the ship.

Nothing breaks yet, and that is right: so far you have only said *where* and *when*.

<!-- image 2: ball in front of the ship, timeline with two keyframes; markers 1 ball, 2 Size, 3 keyframes -->

### Look before you simulate

9. Back in the tab **Breakbricks**, press **Preview Breaks**.

*136 parts come off in 25 pieces.* A piece is what flies off together, a single brick or a whole chunk. The preview takes seconds, so
this is the place to try things out.

### Simulate

10. Press **Simulate** and wait for the bar.
11. Play the timeline.

The parts now carry ordinary keyframes. You could save the file and send it to somebody who does not have Breakbricks: it would play
and render just the same.

<!-- image 3: four frames side by side, 1, 35, 60, 100 -->

### Experiment: how large are the chunks?

Change one value, press **Preview Breaks**, then **Simulate**:

| Fragment size | Breaks on impact | Pieces that come off | What it looks like |
|---|---|---|---|
| 1 | 50 % | 88 | a cloud of single bricks |
| **5** | **50 %** | **25** | small chunks: the default |
| 12 | 80 % | 12 | large chunks that break again: 43 connections open on impact |

About the same number of parts comes off each time, between 125 and 141. Only the size of the chunks changes.

Set both back to 5 and 50 %, then try **Seed** 1. The settings are the same, but the ship breaks along other lines. If you like
everything except this one break, change the seed.

### Experiment: toy or space ship?

12. Set **Scale feel** to 40 and simulate again.

The debris now falls as slowly as if the ship were forty times as large, and at the last frame it is still flying. Two things to know:

- **Slower falls need more frames.** Set the end of the scene to 300 and simulate once more.
- **The ball now hits harder.** Its speed is the same, but everything else has become slow. Move the second keyframe of the ball
  from 50 to 150 and compare.

### What you have learned

Prepare once, then go round in circles: change, preview, simulate, look. With **Restore Original** the ship is whole again.

**Try it yourself:** let the ball come from above and hit only one wing. Which *Fragment size* looks best to you?

## 2. The Pet Shop

`Breakbricks_Practice_2_Pet_Shop.blend`: two town houses side by side, a brown and a blue one. Here not everything should
break in the same way, so now you direct.

### First hit

1. Open the file, click a part, press **Prepare**. This took 50 to 80 seconds here. You see *2075 parts, 2781 connections*.
2. **Add Control Object**, **Size** 0.04 m.
3. Frame 10: X −0.2, Y −0.065, Z 0.16 m, press **I**. Frame 50: X 0.2 m, press **I**.
4. **Preview Breaks**: *460 parts come off in 57 pieces.* **Simulate**.

The ball goes through the upper floor of the brown house. The storey above tips over and comes to rest upside down on the walls. Nobody
told it to: it lost what it stood on.

<!-- image 4: the shop at frames 1, 35, 60, 150 -->

### The roof stays in one piece

5. In the Outliner, find the Empty whose name contains *Brown House 4 Roof*. Right-click it and choose **Select Hierarchy**.
6. In the panel under **Groups**, press **Selection to New Group**.
7. In the new row, change *Breaks by control* to **Holds**. Simulate.

The preview now says *424 parts come off in 59 pieces*. The roof can still be pushed off its place, but nothing breaks out of it.
**Holds** is for whatever should be recognised after the fall: a roof, a head, a sign.

The other parts fall differently, too. One change in a fall changes everything after it, as in real life.

<!-- image 5: Outliner with the Empty, Groups with the row; markers 1 Select Hierarchy, 2 Selection to New Group, 3 Holds -->

### The neighbour does not move

8. Take the first group off the list with **−**.
9. Select the hierarchy of the Empty that contains *Blue House.ldr*, press **Selection to New Group**, choose **Holds** and
   click the **pin** in its row. Simulate.

The blue house now stands as if cast in concrete. The preview says that 1,058 parts are held; before, it was only the 2 lowest parts. Use
the pin when only one part of a set may be destroyed.

### Something in the way

10. Take the group off the list again.
11. Add a cube (**Shift+A** → *Mesh* → *Cube*), 0.08 m in size, at X 0.24, Y −0.065, Z 0.04 m. That is right beside the brown house, where
    the debris lands. With **M** put it into a new collection.
12. With the cube selected, press **+** under **Colliders**.
13. A message at the bottom of the window says that the built-in floor is off now, because your objects are the floor. A cube alone is no floor, so switch
    **Floor under the model** on again. Simulate.

The debris now hits the box, piles up against it, and chunks break on its edges: 6 connections open on impact instead of 1.

<!-- image 6: the box behind the shop with debris against it; markers 1 collider row, 2 floor switch -->

### Off at a chosen moment

Not everything has to be hit by a ball.

14. Take the box off the list and delete it. Delete the ball as well.
15. Select the roof as in step 5. Go to frame 20 and press **Release at Frame**.
16. Press **Preview Breaks**: *25 parts come off in 1 pieces.* Simulate.

Nothing moves! The roof is loose, but it lies on the walls, just as a real roof would. This is worth remembering: **opening a
connection is not a push.** Things fall when nothing is below them, or when something shoves them.

17. So give it a shove: add a ball again, as in steps 2 and 3, but at Z 0.26 m, and simulate.

**Clear** takes back what you set by hand on the selected parts.

### What you have learned

*Groups* say what may break, *colliders* say what is in the way, and *Release at Frame* works to the frame. All of it can be combined.

**Try it yourself:** lock a chunk that falls well (**Lock Selected**), change the **Seed** and simulate again. The rest falls anew, your
favourite stays.

## 3. The dark tower

The set *The Lord of the Rings: Barad-dûr* with 5,584 parts, 86 cm high. We do not pass this model on, because it belongs to the person who built it
digitally. You can load it yourself from its page on Mecabricks:
[Barad-dûr](https://mecabricks.com/en/models/qxv4QAwladJ). Any other tall model works as well.

### From Mecabricks to Blender

1. On Mecabricks, export the model as `.zmbx`.
2. Import the file into Blender with the Mecabricks add-on by Nicolas Jarraud. In the import dialog set the scale to **0.001**: the
   tower then has its real size in metres, and the values below fit. The import took two and a half minutes here. Do not delete or
   move any parts.
3. Save the .blend file into a folder of its own.
4. Click a part of the tower. Because this is a Mecabricks model, the panel shows a field **File**: choose the same `.zmbx`.
5. Press **Prepare**. For this model it took a little over two minutes. You see *5584 parts, 7932 connections*.

118 parts have no connection that Breakbricks knows. That is normal for a model of this size: they hang on whatever they touch.

### One hit

6. **Add Control Object**, **Size** 0.1 m.
7. Frame 10: X −0.4, Y 0, Z 0.35 m, press **I**. Frame 50: X 0.4 m, press **I**. Set the end of the scene to 150.
8. **Preview Breaks**: *1838 parts come off in 168 pieces.*
9. **Simulate**. This took a little under two minutes.

The ball only takes out the middle. But the top of the tower, still one long piece, loses its footing, turns over
and comes to rest leaning against the base. Now read the line under **Result**: *1934 parts move, 33 gave way under pressure.* That is more than the preview announced, because
the falling top crushes what still stood.

<!-- image 7 (only with the builder's permission): the tower at frames 1, 35, 60, 150 -->

### Make it huge

The tower falls like a toy, because it is one: from 86 cm up, a brick needs less than half a second to the floor.

10. Set **Scale feel** to 40 and the end of the scene to 300.
11. The ball should not shoot through a building either: move its second keyframe from 50 to 90.
12. **Preview Breaks** still says 168 pieces. **Simulate**, and have a cup of tea: this run took about 18 minutes on the busy computer.

Now a building comes down. The top tilts slowly, breaks apart on the way and tears more of the base with it: *3739 parts move, 138 gave way
under pressure*, nearly twice as many as before. The model is the same, and so is the hit. Only the sense of size has changed.

<!-- image 8 (only with the builder's permission): Scale feel 1 above, 40 below, side by side -->

### Working with large models

- **Test short.** Simulate 60 frames until the hit is right, then the full length.
- **Preview first.** It took about ten seconds here, the simulation many minutes.
- **Esc is safe.** A cancelled simulation leaves your parts as they were.
- **Import in standard resolution** and without logos on the studs. *Prepare* is much faster then, and it needs far less memory.

### What you have learned

A large model needs no other technique, only more patience: a small hit in the right place does more than a large one anywhere.

**Try it yourself:** hit the tower lower, or from two sides at different frames, with two control objects.

## And now yours

Take a model of your own and break it. Then tell us:

1. Are the chunks the right size?
2. Do they fall with the right weight and speed?
3. What did you miss?

On [Discord](https://discord.gg/z9QqqZhBTZ) or as an [issue](https://github.com/Renderbricks/Breakbricks/issues). What did not work
interests us just as much as what did; a screenshot of the panel and the name of the model help.

## Whose models these are

| Model | LDraw file by | Licence |
|---|---|---|
| 928 Galaxy Explorer (the ship only, without the moon base) | Willy Tschager [Holly-Wood] | CC BY 2.0, from the LDraw Official Model Repository |
| 10218 Pet Shop | Stefan Frenz (smf) | CC BY 2.0, from the LDraw Official Model Repository |

The original sets were designed by the LEGO Group. The practice files show the models as LDraw geometry; the details are in the text
block *CREDITS* in each file.
