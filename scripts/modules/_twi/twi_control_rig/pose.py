# SPDX-License-Identifier: GPL-2.0-or-later

"""Pose matching and keying. Animation playback uses Blender's dependency graph."""

from mathutils import Matrix

from . import keys
from .rig import FK, MATCH, OUTPUT, pole_position


def reset(context, rig):
    if context.scene.tool_settings.use_keyframe_insert_auto:
        keys.validate(rig, keys.channels(rig, keys.pose_bones(rig), keys.properties(rig)))
    for bone in rig.pose.bones:
        if bone.custom_shape or bone.name.startswith(MATCH):
            bone.matrix_basis = Matrix.Identity(4)
    for key in keys.properties(rig):
        rig[key] = 0 if key.startswith("space_") else 0.
    rig.update_tag()
    context.view_layer.update()
    if context.scene.tool_settings.use_keyframe_insert_auto:
        keys.key_pose(rig)


def switch(context, rig, limb, ik, *, match_fk=False, auto=True, matrices=None):
    """Match before switching. A two-link solve alone loses axial FK twist."""
    update = context.view_layer.update
    update()
    bones = rig.pose.bones
    source = FK if match_fk else OUTPUT
    if matrices is None:
        matrices = [bones[source + name].matrix.copy() for name in limb.joints]
    changed = []
    props = [limb.blend]
    if auto and context.scene.tool_settings.use_keyframe_insert_auto:
        names = [limb.target, limb.pole, *(MATCH + n for n in limb.joints[:2])] if ik else [
            FK + n for n in limb.joints]
        if ik and limb.kind == "Leg" and limb.roll in bones:
            names.append(limb.roll)
        keys.validate(rig, keys.channels(rig, [bones[n] for n in names], props))
    if ik:
        if limb.kind == "Leg":
            for pivot in ("heel", "bank", "toe"):
                key = pivot + "_leg_" + limb.side
                if key in rig:
                    rig[key] = 0.
                    props.append(key)
        target, pole = bones[limb.target], bones[limb.pole]
        target.matrix = matrices[2]
        position = pole_position(limb, *(m.translation for m in matrices))
        pole.matrix = Matrix.Translation(position - pole.head) @ pole.matrix
        changed.extend((target, pole))
        if limb.kind == "Leg" and limb.roll in bones:
            roll = bones[limb.roll]
            roll.matrix_basis = Matrix.Identity(4)
            changed.append(roll)
        update()
        # Preserve the difference between solver roll and the actual FK pose.
        for name, matrix in zip(limb.joints[:2], matrices):
            match = bones[MATCH + name]
            match.matrix = matrix
            match.location.zero()
            match.scale = (1, 1, 1)
            changed.append(match)
    else:
        for name, matrix in zip(limb.joints, matrices):
            bone = bones[FK + name]
            bone.matrix = matrix
            changed.append(bone)
            update()  # The next FK joint depends on the updated parent.
    if not match_fk:
        rig[limb.blend] = float(ik)
    rig.update_tag()
    update()
    if auto and context.scene.tool_settings.use_keyframe_insert_auto:
        keys.key(rig, changed, props)
    return changed, props
