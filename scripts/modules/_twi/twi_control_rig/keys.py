# SPDX-License-Identifier: GPL-2.0-or-later

"""Route every rig key, including hidden IK offsets, through the same layer policy."""

import sys

import bpy

from .rig import FK, HAND_PROPERTIES, LIMBS, MATCH


def properties(rig):
    return [key for key in [*(limb.blend for limb in LIMBS), *HAND_PROPERTIES,
                            *rig.get("twi_extra_channels", {}).keys()] if key in rig]


def layers_for(rig):
    if not rig.animation_data or not rig.animation_data.nla_tracks:
        return None
    kit = sys.modules.get("bl_ext.system.allset.operators.anim_layers")
    if kit and hasattr(bpy.context.scene, "allset_anim_layers") and kit.has_layers(rig):
        return kit
    if any(strip.action and strip.action.get("allset_anim_layer")
           for track in rig.animation_data.nla_tracks for strip in track.strips):
        raise ValueError("Enable Maya mode before keying a Maya animation layer")
    return None


def paths(bone):
    if not all(bone.lock_location) or bone.name.startswith(FK):
        yield "location"
    if not all(bone.lock_rotation):
        yield {"QUATERNION": "rotation_quaternion", "AXIS_ANGLE": "rotation_axis_angle"}.get(
            bone.rotation_mode, "rotation_euler")


def channels(rig, bones, props):
    for bone in bones:
        for path in paths(bone):
            yield bone, path, bone.path_from_id(path)
    for key in props:
        path = f'["{key}"]'
        yield rig, path, path


def validate(rig, items):
    kit = layers_for(rig)
    if kit:
        scene = bpy.context.scene
        blocked = {e.name for e in kit.layers(scene) if e.lock or e.mute or e.weight <= 0}
        if blocked:
            for owner, path, full in items:
                layer = kit.target_layer(scene, rig, full, 0)
                if layer in blocked:
                    raise ValueError(f'Cannot key "{layer}". Unlock, unmute and raise its weight first.')
    return kit


def key(rig, bones, props=()):
    items = list(channels(rig, bones, props))
    kit = validate(rig, items)
    for owner, path, full in items:
        if kit:
            ok = kit.key(rig, path, -1) if owner == rig else kit.key_pose_bone(owner, path, -1)
        else:
            group = "Body settings" if owner == rig else owner.name
            ok = owner.keyframe_insert(data_path=path, group=group)
        if not ok:
            raise ValueError(f"Key insertion failed for {full}. Check action, layer and NLA settings.")


def pose_bones(rig):
    return [bone for bone in rig.pose.bones if bone.custom_shape or bone.name.startswith(MATCH)]


def key_pose(rig):
    key(rig, pose_bones(rig), properties(rig))
