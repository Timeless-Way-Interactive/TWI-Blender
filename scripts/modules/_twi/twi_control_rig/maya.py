# SPDX-License-Identifier: GPL-2.0-or-later

"""Maya Workflow Kit dispatch. Non-DNA selections stay on the original kit path."""

from copy import copy

import bpy

from bl_ext.system.character_dna_pro.constants import ToolInfo
from bl_ext.system.character_dna_pro.ui.callbacks import get_active_rig_instance, is_readonly_id
from . import keys, pose
from .rig import FK, LIMBS, MATCH, OUTPUT, TAG


def handles(limb):
    yield from (FK + name for name in limb.joints)
    yield limb.target
    yield limb.pole
    if limb.kind == "Leg":
        yield limb.roll
        yield FK + "ball_" + limb.side


def limb_of(name):
    return next((limb for limb in LIMBS if name in handles(limb)), None)


def parents(bone):
    """Resolve animated FK/IK visibility at walk time, including pre-tag rigs."""
    data = bone.id_data
    if not data.get(TAG) and not (FK + "root" in data.bones and MATCH + "hand_l" in data.bones
                                  and any(o.get(TAG) for o in bpy.data.objects if o.data == data)):
        return None

    def visible(b):
        return not b.hide and not b.hide_select and any(c.is_visible_effectively for c in b.collections)

    mapped = {}
    for item in data.bones:
        if not visible(item):
            continue
        parent = item.parent
        limb = limb_of(item.name)
        if limb and item.name == limb.pole:
            parent = data.bones.get(limb.target)
        while parent:
            if parent.name.startswith(OUTPUT) and FK + parent.name[len(OUTPUT):] in data.bones:
                source = parent.name[len(OUTPUT):]
                fk = data.bones[FK + source]
                owner = limb_of(fk.name)
                parent = fk if visible(fk) or not owner else data.bones.get(owner.target, fk)
            if visible(parent):
                break
            parent = parent.parent
        mapped[item.name] = parent.name if parent else None
    return mapped


def tag(rig):
    rig.data[TAG] = 1
    for bone in rig.pose.bones:
        if not bone.custom_shape:
            continue
        bone.bone["allset_controller"] = True
        parent = bone.parent
        while parent and not parent.custom_shape:
            if parent.name.startswith(OUTPUT):
                parent = rig.pose.bones[FK + parent.name[len(OUTPUT):]]
                break
            parent = parent.parent
        if parent:
            bone.bone["allset_controller_parent"] = parent.name


def command(operator, context, action):
    rig = context.active_object
    if not rig or not rig.get(TAG) or rig.mode != "POSE":
        return None
    limbs = {limb for b in context.selected_pose_bones or () if b.id_data == rig and (limb := limb_of(b.name))}
    if not limbs:
        return None
    try:
        if is_readonly_id(rig):
            raise ValueError("The selected controls are read-only")
        for limb in limbs:
            if action == "ik_fk_key":
                names = [*handles(limb), *(MATCH + name for name in limb.joints)]
                keys.key(rig, [rig.pose.bones[n] for n in names if n in rig.pose.bones],
                         [k for k in keys.properties(rig) if k.endswith(limb.blend.removeprefix("ik"))])
            elif action == "move_ik_to_fk":
                pose.switch(context, rig, limb, True, match_fk=True)
            elif action == "ik_solver_toggle":
                ik = rig[limb.blend] < .5
                pose.switch(context, rig, limb, ik)
                target = rig.pose.bones[limb.target if ik else FK + limb.joints[-1]]
                from bl_ext.system.allset.ui.cb_nodes import set_bone_selected
                for name in handles(limb):
                    if name in rig.pose.bones:
                        set_bone_selected(rig.pose.bones[name], False)
                set_bone_selected(target, True)
                rig.data.bones.active = target.bone
        context.view_layer.update()
        return {"FINISHED"}
    except (ValueError, RuntimeError, KeyError) as error:
        operator.report({"ERROR"}, str(error))
        return {"CANCELLED"}


def channel_names(ob):
    rig = ob.id_data
    limb = limb_of(ob.name)
    names = [(limb.blend, "IK Blend")] if limb else []
    if limb:
        tail = limb.blend[3:]
        names.extend([("stretch_" + tail, "IK Stretch"), ("isolate_" + tail, "FK Isolation")])
        if limb.kind == "Leg":
            names.extend((p + "_" + tail, p.title()) for p in ("heel", "bank", "toe"))
    side = ob.name[-1:]
    if ob.name.startswith(("IK-hand", "CTRL-hand", "CTRL-index", "CTRL-pinky", "CTRL-middle", "CTRL-ring", "CTRL-thumb")):
        names.extend([(f"grip_{side}", "Grip"), (f"spread_{side}", "Spread")])
    return [(key, label) for key, label in names if key in rig]


def channels(layout, context, ob):
    if not isinstance(ob, bpy.types.PoseBone) or not ob.id_data.get(TAG):
        return 0
    names = channel_names(ob)
    for key, label in names:
        row = layout.row()
        row.enabled = not is_readonly_id(ob.id_data)
        row.prop(ob.id_data, f'["{key}"]', text=label, slider=True)
    return len(names)


def set_key(context):
    rig = context.active_object
    if not rig or rig.mode != "POSE" or not rig.get(TAG) or is_readonly_id(rig):
        return 0
    names = {key for pb in context.selected_pose_bones or () if pb.id_data == rig
             for key, _ in channel_names(pb)}
    if names:
        keys.key(rig, [], sorted(names))
    return len(names)


def menu(original, context, target, joint):
    rig = context.active_object
    if not rig or rig.mode != "POSE" or not rig.get(TAG) or (target and target != rig.name):
        return original
    instance = get_active_rig_instance()
    if not instance or instance.control_rig != rig:
        return original
    active = context.active_pose_bone
    limb = limb_of(joint or (active.name if active else ""))
    result = copy(original)
    result.radial = original.radial.copy()
    op = ToolInfo.NAME + ".body_control"
    result.radial.setdefault("S", ("Key Body", (op, {"operation": "KEY"})))
    if limb:
        for position, mode in (("SW", "FK"), ("SE", "IK")):
            result.radial.setdefault(position, ("Match " + mode, (op, {"operation": mode, "limb": LIMBS.index(limb)})))
    return result
