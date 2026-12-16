# SPDX-License-Identifier: GPL-2.0-or-later

"""Visual body-to-FK transfer and IK/FK conversion without modifying source actions."""

import bpy
from mathutils import Matrix

from bl_ext.system.character_dna_pro.constants import ToolInfo
from bl_ext.system.character_dna_pro.ui.callbacks import get_active_rig_instance
from . import animator, keys, pose
from .rig import FK, LIMBS, OUTPUT, controls, links


def _local(bone):
    parent = bone.parent
    args = {} if not parent else dict(
        parent_matrix=parent.matrix, parent_matrix_local=parent.bone.matrix_local)
    return bone.bone.convert_local_to_pose(bone.matrix, bone.bone.matrix_local, invert=True, **args)


def _continuous(changed, previous):
    for bone in changed:
        if bone.rotation_mode == "QUATERNION":
            rotation = bone.rotation_quaternion
            if bone.name in previous and rotation.dot(previous[bone.name]) < 0:
                rotation.negate()
            previous[bone.name] = rotation.copy()


def convert(context, instance, mode, limb, start, end):
    if start > end:
        raise ValueError("End frame must be on or after the start frame")
    source = mode == "BODY"
    rig, body = instance.control_rig, instance.body_rig
    scene = context.scene
    if rig.animation_data and rig.animation_data.nla_tracks:
        raise ValueError("Use a separate unlayered control rig for action conversion")
    if source and not (body.animation_data and (body.animation_data.action or body.animation_data.nla_tracks)):
        raise ValueError("Import a body clip first using Animation > Body Animation > Import")
    anim = rig.animation_data_create()
    old = anim.action
    slot = anim.action_slot
    if not source and not old:
        raise ValueError("Key a control action before converting a range")
    prior = animator.capture(rig)
    bindings = [(c, c.mute) for _, c in links(body, rig)]
    if not bindings:
        raise ValueError("Missing body bindings")
    frame, subframe = scene.frame_current, scene.frame_subframe
    action = None
    success = False
    previous = {}
    try:
        if source:
            for constraint, _ in bindings:
                constraint.mute = True
            names = controls(body)
            anim.action = None
            for key in keys.properties(rig):
                rig[key] = 0 if key.startswith("space_") else 0.
            for bone in keys.pose_bones(rig):
                bone.matrix_basis = Matrix.Identity(4)
            rig.update_tag()
            action = bpy.data.actions.new(instance.name + "_FK")
        else:
            # Sample first. Keys inserted early in a conversion can otherwise
            # corrupt the interpolated motion on all following frames.
            samples = {}
            for f in range(start, end + 1):
                scene.frame_set(f)
                samples[f] = [rig.pose.bones[OUTPUT + name].matrix.copy() for name in limb.joints]
            action = old.copy()
            action.name = f"{old.name}_{limb.kind}_{limb.side}_{mode}"
        anim.action = action
        if not source and slot:
            anim.action_slot = action.slots[slot.identifier]
        for f in range(start, end + 1):
            scene.frame_set(f)
            if source:
                evaluated = body.evaluated_get(context.evaluated_depsgraph_get())
                changed = []
                for name in names:
                    bone = rig.pose.bones[FK + name]
                    bone.matrix_basis = _local(evaluated.pose.bones[name])
                    changed.append(bone)
                props = keys.properties(rig) if f == start else []
            else:
                changed, props = pose.switch(context, rig, limb, mode == "IK", auto=False, matrices=samples[f])
            _continuous(changed, previous)
            keys.key(rig, changed, props)
        if old and not old.library:
            old.use_fake_user = True
        success = True
    finally:
        for constraint, muted in bindings:
            constraint.mute = False if success and source else muted
        if not success:
            anim.action = old
            if slot:
                anim.action_slot = slot
            if action:
                bpy.data.actions.remove(action)
            animator.apply(context, rig, prior, auto=False)
        scene.frame_set(frame, subframe=subframe)


class ConvertMotion(bpy.types.Operator):
    bl_idname = ToolInfo.NAME + ".convert_body_motion"
    bl_label = "Create Control Action"
    bl_options = {"UNDO"}

    mode: bpy.props.EnumProperty(items=[
        ("BODY", "Body Action to FK", "Sample the original body, including imported FBX motion"),
        ("IK", "Limb to IK", "Match and key IK on a copy of the control action"),
        ("FK", "Limb to FK", "Match and key FK on a copy of the control action"),
    ], options={"SKIP_SAVE"})
    limb: bpy.props.EnumProperty(items=[(str(i), f"{l.kind} {l.side.upper()}", "") for i, l in enumerate(LIMBS)])
    start: bpy.props.IntProperty(name="Start", default=1)
    end: bpy.props.IntProperty(name="End", default=250)

    @classmethod
    def poll(cls, context):
        return animator.PoseTool.poll(context)

    def invoke(self, context, event):
        scene = context.scene
        self.start, self.end = scene.frame_start, scene.frame_end
        return context.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, context):
        self.layout.prop(self, "mode")
        if self.mode != "BODY":
            self.layout.prop(self, "limb")
        row = self.layout.row(align=True)
        row.prop(self, "start")
        row.prop(self, "end")
        self.layout.label(text="Creates a new action with keys on every frame", icon="ACTION")

    def execute(self, context):
        instance = get_active_rig_instance()
        try:
            convert(context, instance, self.mode, LIMBS[int(self.limb)], self.start, self.end)
        except (RuntimeError, ValueError, KeyError, TypeError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, "Created " + instance.control_rig.animation_data.action.name)
        return {"FINISHED"}
