# SPDX-License-Identifier: GPL-2.0-or-later

"""Optional control spaces, follow, stretch and reverse foot pivots for DNA rigs."""

import bpy
from mathutils import Matrix, Vector

from bl_ext.system.character_dna_pro import utilities
from . import keys, maya
from .rig import FK, LIMBS, MATCH, OUTPUT, SOLVER, _copy, _drive


SPACES = ("Root", "World", "Hips", "Chest", "Prop")
PIVOTS = ("heel", "bank", "toe")
SPACE = "MCH-space-"


def suffix(limb):
    return limb.blend.removeprefix("ik_")


def settings(limb):
    tail = suffix(limb)
    yield "space_" + tail
    yield "stretch_" + tail
    yield "isolate_" + tail
    if limb.kind == "Leg":
        for pivot in PIVOTS:
            yield pivot + "_" + tail


def _helpers(rig):
    edit = rig.data.edit_bones
    unit = (edit[FK + "head"].head - edit[FK + "root"].head).length
    chest = next(edit[FK + f"spine_{i:02}"] for i in range(5, 0, -1) if FK + f"spine_{i:02}" in edit)

    def helper(name, parent=None, position=None, matrix=None):
        if name in edit:
            raise ValueError(f"Rig already contains {name}")
        b = edit.new(name)
        b.length = unit * .02
        b.matrix = matrix if matrix is not None else Matrix.Identity(4)
        if position is not None:
            b.translate(position - b.head)
        b.use_deform = False
        b.parent = parent
        return b

    root = edit[FK + "root"]
    for label, parent in (("Root", root), ("Hips", edit[FK + "pelvis"]), ("Chest", chest)):
        helper("MCH-anchor-" + label, parent)
    helper("MCH-anchor-World")

    def isolate(name, bone):
        pivot = helper("MCH-follow-" + name, bone.parent, matrix=bone.matrix)
        helper("MCH-fixed-" + name, root, matrix=bone.matrix)
        bone.parent = pivot

    isolate("head", edit[FK + "head"])
    isolate("chest", chest)
    for limb in LIMBS:
        label = suffix(limb)
        first, second, end = limb.joints
        space = helper(SPACE + label)
        target = edit[limb.target]
        target.parent = edit[limb.pole].parent = space
        helper("MCH-start-" + label, edit[SOLVER + first].parent, edit[SOLVER + first].head)
        isolate(label, edit[FK + first])
        edit[SOLVER + second].inherit_scale = "NONE"
        for name in (first, second):
            edit[MATCH + name].inherit_scale = "NONE"
        if limb.kind != "Leg" or limb.roll not in edit:
            continue
        ball = edit[limb.roll]
        forward = ball.head - target.head
        forward.z = 0
        forward.normalize()
        up = Vector((0, 0, 1))
        lateral = forward.cross(up).normalized()
        frame = Matrix((lateral, forward, up)).transposed().to_4x4()
        center = target.head.copy()
        center.z = root.head.z
        parent = target
        for name, offset in (
            ("out", lateral * .033), ("in", lateral * -.033), ("heel", forward * -.039),
            ("toe", forward * ((ball.head - center).length / unit + .048)),
        ):
            parent = helper("MCH-pivot-" + name + "-" + label, parent, center + offset * unit, frame)
        ball.parent = parent


def _stretch(rig, limb):
    """Lengthen the solver only beyond reach. Keep DNA bone scales at one."""
    label = suffix(limb)
    first, second, end = limb.joints
    bones = rig.pose.bones
    length = sum(bones[SOLVER + name].bone.length for name in (first, second))
    for name in (first, second):
        segment = bones[SOLVER + name]
        driver = _drive(segment, "scale", rig, "stretch_" + label,
                        f"1 + value * max(0, distance / max(size, 0.000001) / {length:.10f} - 1)", 1)
        size = driver.variables.new()
        size.name = "size"
        size.type = "TRANSFORMS"
        size.targets[0].id = rig
        size.targets[0].transform_type = "SCALE_X"
        dist = driver.variables.new()
        dist.name = "distance"
        dist.type = "LOC_DIFF"
        for target, joint in zip(dist.targets, ("MCH-start-" + label, MATCH + end)):
            target.id = rig
            target.bone_target = joint
            target.transform_space = "WORLD_SPACE"
    for name, segment in ((second, first), (end, second)):
        # FK must be able to reproduce translations from stretched IK or mocap.
        _copy(bones[OUTPUT + name], rig, FK + name, "COPY_LOCATION")
        copy = _copy(bones[OUTPUT + name], rig, SOLVER + segment, "COPY_LOCATION")
        copy.head_tail = 1
        _drive(copy, "influence", rig, limb.blend)


def _setup(rig):
    bones = rig.pose.bones
    extras = {}

    def prop(name, low=0., high=1.):
        rig[name] = 0 if name.startswith("space_") else 0.
        rig.id_properties_ui(name).update(min=low, max=high)
        extras[name] = True

    def isolate(name):
        prop("isolate_" + name)
        con = _copy(bones["MCH-follow-" + name], rig, "MCH-fixed-" + name)
        _drive(con, "influence", rig, "isolate_" + name)

    for pb in bones:
        if pb.name.startswith("MCH-") and not pb.bone.hide_select:
            for group in list(pb.bone.collections):
                group.unassign(pb.bone)
            rig.data.collections["Mechanism"].assign(pb.bone)
            pb.bone.hide_select = True
    world = bones["MCH-anchor-World"]
    for kind in ("LOCATION", "ROTATION", "SCALE"):
        limit = world.constraints.new("LIMIT_" + kind)
        limit.owner_space = "WORLD"
        for axis in "xyz":
            if kind == "ROTATION":
                setattr(limit, "use_limit_" + axis, True)
            else:
                for bound in ("min_", "max_"):
                    setattr(limit, "use_" + bound + axis, True)
                    setattr(limit, bound + axis, float(kind == "SCALE"))
    isolate("chest")
    isolate("head")
    for limb in LIMBS:
        label = suffix(limb)
        isolate(label)
        prop("space_" + label, 0, 4)
        space = bones[SPACE + label]
        _copy(space, rig, "MCH-anchor-Root", "COPY_TRANSFORMS")
        for i, anchor in enumerate(SPACES[1:], 1):
            if anchor == "Prop":
                con = space.constraints.new("COPY_TRANSFORMS")
                con.name = "Prop"
            else:
                con = _copy(space, rig, "MCH-anchor-" + anchor, "COPY_TRANSFORMS")
            _drive(con, "influence", rig, "space_" + label, f"round(value) == {i}")
        prop("stretch_" + label)
        _stretch(rig, limb)
        if limb.kind == "Leg" and limb.roll in bones:
            for pivot in PIVOTS:
                prop(pivot + "_" + label, -1., 1.)
            for name, channel, axis, expr in (
                ("heel", "heel", 0, "value * 0.87"), ("toe", "toe", 0, "-value * 1.22"),
                ("out", "bank", 1, "max(value,0) * 0.78"), ("in", "bank", 1, "min(value,0) * 0.78"),
            ):
                pivot = bones["MCH-pivot-" + name + "-" + label]
                pivot.rotation_mode = "XYZ"
                _drive(pivot, "rotation_euler", rig, channel + "_" + label, expr, axis)
    rig["twi_extra_channels"] = extras
    maya.tag(rig)


def upgrade(context, rig):
    if rig.get("twi_extra_channels"):
        return
    if rig.data.users > 1 or rig.name not in context.view_layer.objects:
        raise ValueError("Use a local, single-user rig in the current view layer")
    if any(b.name.startswith(("MCH-anchor-", "MCH-follow-", "MCH-fixed-", "MCH-space-",
                              "MCH-start-", "MCH-pivot-")) for b in rig.data.bones):
        raise ValueError("The rig already contains reserved space or pivot bones. Check custom edits first.")
    required = {FK + "head", FK + "pelvis", FK + "root", FK + "spine_01"}
    for limb in LIMBS:
        required.update((limb.target, limb.pole))
        required.update(SOLVER + name for name in limb.joints[:2])
        required.update(prefix + name for prefix in (FK, MATCH, OUTPUT) for name in limb.joints)
    if required.difference(rig.data.bones.keys()) or "Mechanism" not in rig.data.collections:
        raise ValueError("Missing generated bones or the Mechanism collection. Check custom edits first.")
    utilities.switch_to_pose_mode(rig)
    if context.active_object != rig or rig.mode != "POSE":
        raise ValueError("Show the controller collection and allow selection first")
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        _helpers(rig)
    finally:
        bpy.ops.object.mode_set(mode="POSE")
    _setup(rig)
    context.view_layer.update()


def switch_space(context, rig, limb, index):
    label = suffix(limb)
    key = "space_" + label
    if index == 4:
        prop = rig.pose.bones[SPACE + label].constraints["Prop"].target
        if not prop or prop in {rig, rig.parent} or prop in rig.children_recursive:
            raise ValueError("Choose an independent prop object first")
    bones = [rig.pose.bones[name] for name in (limb.target, limb.pole)]
    if context.scene.tool_settings.use_keyframe_insert_auto:
        keys.validate(rig, keys.channels(rig, bones, [key]))
    context.view_layer.update()
    before = [b.matrix.copy() for b in bones]
    rig[key] = index
    rig.update_tag()
    context.view_layer.update()
    for bone, matrix in zip(bones, before):
        bone.matrix = matrix
    context.view_layer.update()
    if context.scene.tool_settings.use_keyframe_insert_auto:
        keys.key(rig, bones, [key])
