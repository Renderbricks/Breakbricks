"""The settings of a model, kept on its Empty, and of a control object. Stored in the .blend, read by everything."""
import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)

from ..bbcore.repair import RepairSettings

_REPAIR = RepairSettings()


class BreakbricksGroup(bpy.types.PropertyGroup):
    collection: PointerProperty(type=bpy.types.Collection, name="Collection")
    behaviour: EnumProperty(
        name="Behaviour", default="RELEASE",
        description="What the parts of this collection do when a control object reaches them",
        items=[("RELEASE", "Breaks by control", "Connections open where a control object touches them"),
               ("HOLD", "Holds", "Stays in one piece; it can still fall as a whole")])
    anchored: BoolProperty(name="Anchored", description="These parts stand fixed in space")


class BreakbricksColliders(bpy.types.PropertyGroup):
    collection: PointerProperty(type=bpy.types.Collection, name="Collection")


class BreakbricksModel(bpy.types.PropertyGroup):
    """On the Empty of a model"""
    zmbx_path: StringProperty(name="File", subtype="FILE_PATH", options={"PATH_SUPPORTS_BLEND_RELATIVE"},
                              description="The .zmbx file this model was imported from")
    zmbx_found: StringProperty(description="That path and the full path of the file, as the last Prepare found it")
    folder: StringProperty(description="Name of this model's folder below //breakbricks/")
    auto_fasten: BoolProperty(
        name="Fasten loose parts", default=True,
        description="Parts without a known connection hang on the part they touch instead of falling on their own")

    groups: CollectionProperty(type=BreakbricksGroup)
    group_index: IntProperty()
    anchor_mode: EnumProperty(
        name="Anchor", default="LOWEST", description="Which parts stand fixed in space",
        items=[("LOWEST", "Lowest parts", "The parts the model stands on"),
               ("NONE", "None", "Only collections that are marked as anchored")])

    controls: PointerProperty(type=bpy.types.Collection, name="Control objects")
    fragment_size: IntProperty(
        name="Fragment size", default=5, min=1, soft_max=100,
        description="How many parts stay together where something runs into the model, on average. 1: every part that "
                    "is hit comes off alone")
    fragment_seed: IntProperty(name="Seed", default=0, min=0, description="Another number, other fragments")

    colliders: CollectionProperty(type=BreakbricksColliders)
    collider_index: IntProperty()
    floor: BoolProperty(name="Floor under the model", default=True,
                        description="An endless floor at the height the model stands on")

    hold_n: FloatProperty(
        name="Holds up to", default=10.0, min=0, soft_max=100, precision=1,
        description="Parts that stand give way when they are pressed harder than this (newtons). 0: they never do")
    impact: FloatProperty(
        name="Breaks on impact", default=50.0, min=0.0, max=100.0, precision=0, subtype="PERCENTAGE",
        description="How easily falling chunks break again when they land or are hit. 0: never. The same setting "
                    "breaks a small and a large model about alike")
    substeps: IntProperty(name="Quality", default=40, min=10, max=200, soft_max=120,
                          description="Calculation steps per frame: more for fast hits and tall piles")
    scale_feel: FloatProperty(name="Scale feel", default=1.0, min=0.1, max=1000, soft_max=100,
                              description="1 falls like the toy on a table; higher values fall slower, like something "
                                          "that many times as big")
    friction: FloatProperty(name="Friction", default=0.5, min=0, max=2, soft_max=1)

    smooth: BoolProperty(name="Smooth flicker", default=_REPAIR.smooth,
                         description="Takes out what jerks to and fro from one frame to the next")
    still_mm: FloatProperty(name="Standing still", default=_REPAIR.still_mm, min=0, max=10, precision=2,
                            description="Parts that never leave their place by more than this (mm) do not move at all")
    rest_mm: FloatProperty(name="Rest", default=_REPAIR.rest_mm, min=0, max=5, precision=2,
                           description="Slower than this (mm per frame) counts as rest: higher calms the pile earlier")
    slide: FloatProperty(name="After-slide", default=_REPAIR.slide, min=0, max=1, subtype="FACTOR",
                         description="How much of the slow sliding before the rest is kept in time. Every part still "
                                     "arrives where the simulation put it")

    summary: StringProperty()           # JSON, what Prepare found
    preview: StringProperty()           # JSON, what opens when
    result: StringProperty()            # one line about the last result


class BreakbricksControl(bpy.types.PropertyGroup):
    """On a control object"""
    push: BoolProperty(name="Push", default=True,
                       description="Runs into the parts: what it hits breaks off in fragments and is pushed away. Off: "
                                   "only opens the connections it touches")
    strength: FloatProperty(name="Push strength", default=100.0, min=0.1, soft_max=1000, precision=1,
                            description="How many times its own weight a part can be pushed with. Lower: heavy chunks "
                                        "resist and the object passes through them")
    delay: IntProperty(name="Delay", default=0, min=0, max=1000, description="Frames between the touch and the break")
    spread: IntProperty(name="Spread", default=3, min=0, max=1000,
                        description="Connections open up to this many frames later, each at its own time. Only "
                                    "without Push")
    seed: IntProperty(name="Seed", default=0, min=0, description="Another number, another spread")


CLASSES = (BreakbricksGroup, BreakbricksColliders, BreakbricksModel, BreakbricksControl)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Object.breakbricks = PointerProperty(type=BreakbricksModel)
    bpy.types.Object.breakbricks_control = PointerProperty(type=BreakbricksControl)


def unregister():
    del bpy.types.Object.breakbricks_control
    del bpy.types.Object.breakbricks
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
