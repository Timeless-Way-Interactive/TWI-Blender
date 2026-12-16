# SPDX-License-Identifier: GPL-2.0-or-later

"""MetaHuman body controls registered by Poly Hammer Character DNA."""

import bpy

from bl_ext.system.character_dna_pro import utilities
from bl_ext.system.character_dna_pro.constants import PanelOrder, ToolInfo
from bl_ext.system.character_dna_pro.ui.callbacks import get_active_rig_instance, is_readonly_id, is_reference_readonly
from . import animator, keys, maya, mechanics, motion, pose
from .rig import GROUPS, LIMBS, LINK, TAG, build, discard, links


def owned(instance):
    rig = instance.control_rig
    return bool(rig and rig.get(TAG) == 1 and rig.parent == instance.body_rig and rig.type == "ARMATURE")


def editable(instance):
    if not instance or not instance.body_rig or is_reference_readonly(instance, "body"):
        return False
    rig = instance.control_rig
    return not rig or (owned(instance) and not is_readonly_id(rig) and not is_readonly_id(rig.data))


class BodyControl(bpy.types.Operator):
    bl_idname = f"{ToolInfo.NAME}.body_control"
    bl_label = "MetaHuman Body Controls"
    bl_options = {"UNDO"}

    operation: bpy.props.EnumProperty(items=[
        ("BUILD", "Build Body Controls", "Fit controls to this body and start in FK at the current pose"),
        ("UPGRADE", "Add Advanced Controls", "Add spaces, follow and foot pivots to this controller"),
        ("SPACE", "Switch Space", "Change the IK target and pole parent while holding their current pose"),
        ("POSE", "Pose Controls", "Show and select the control rig in Pose Mode"),
        ("FACE", "Pose Face", "Show and select the Character DNA face board in Pose Mode"),
        ("KEY", "Key Pose", "Insert keys for all controls and IK blends at this frame"),
        ("RESET", "Reset Pose", "Return the controls to rest in FK. Auto Key also records the reset"),
        ("MUTE", "Use Body Animation", "Bypass the controls to preview animation on the original body"),
        ("ENABLE", "Use Controls", "Drive the body from these controls"),
        ("IK", "Match IK", "Match the target and pole to the current pose, then switch to IK"),
        ("FK", "Match FK", "Match the FK controls to the current pose, then switch to FK"),
        ("REMOVE", "Remove Controls", "Delete this controller and its bindings. Keep its active action"),
    ], options={"SKIP_SAVE"})
    limb: bpy.props.IntProperty(min=0, max=len(LIMBS) - 1, options={"HIDDEN", "SKIP_SAVE"})
    space: bpy.props.IntProperty(min=0, max=4, options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def description(cls, context, properties):
        return properties.bl_rna.properties["operation"].enum_items[properties.operation].description

    @classmethod
    def poll(cls, context):
        return context.mode in {"OBJECT", "POSE"} and editable(get_active_rig_instance())

    def invoke(self, context, event):
        if self.operation == "REMOVE":
            return context.window_manager.invoke_confirm(
                self, event, title="Remove body controls?", message="Saved poses, unkeyed poses and custom rig edits will be lost.")
        return self.execute(context)

    def execute(self, context):
        instance = get_active_rig_instance()
        rig = instance.control_rig
        op = self.operation
        try:
            if op == "BUILD":
                build(context, instance)
            elif not owned(instance):
                raise ValueError("Select a character with generated body controls")
            elif op in {"POSE", "FACE"}:
                target = rig if op == "POSE" else instance.face_board
                if not target or is_readonly_id(target) or target.name not in context.view_layer.objects:
                    raise ValueError("The requested controls are unavailable in this view layer")
                utilities.switch_to_pose_mode(target)
            elif op == "UPGRADE":
                mechanics.upgrade(context, rig)
            elif op == "SPACE":
                mechanics.switch_space(context, rig, LIMBS[self.limb], self.space)
            elif op == "KEY":
                keys.key_pose(rig)
            elif op == "RESET":
                pose.reset(context, rig)
            elif op in {"ENABLE", "MUTE"}:
                for _, constraint in links(instance.body_rig, rig):
                    constraint.mute = op == "MUTE"
                context.view_layer.update()
            elif op in {"IK", "FK"}:
                pose.switch(context, rig, LIMBS[self.limb], op == "IK")
            elif op == "REMOVE":
                if rig.children or rig.users_scene[:] != (context.scene,) or rig.data.users > 1:
                    raise ValueError("Unlink shared users and children before removing controls")
                if rig.animation_data:
                    if rig.animation_data.nla_tracks:
                        raise ValueError("Preserve or move NLA tracks before removing controls")
                    if rig.animation_data.action and not is_readonly_id(rig.animation_data.action):
                        rig.animation_data.action.use_fake_user = True
                discard(instance, rig)
        except (ValueError, KeyError, RuntimeError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


def button(layout, operation, label, icon="NONE", *, limb=0, active=False):
    op = layout.operator(BodyControl.bl_idname, text=label, icon=icon, depress=active)
    op.operation = operation
    op.limb = limb


class CHARACTER_DNA_PT_body_controls(bpy.types.Panel):
    kit_command = staticmethod(maya.command)
    kit_parents = staticmethod(maya.parents)
    kit_channels = staticmethod(maya.channels)
    kit_set_key = staticmethod(maya.set_key)
    kit_menu = staticmethod(maya.menu)
    bl_label = "Body Controls"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Character DNA"
    bl_order = PanelOrder.ANIMATION.value - 1

    @classmethod
    def poll(cls, context):
        instance = get_active_rig_instance()
        return bool(instance and instance.body_rig)

    def draw(self, context):
        layout = self.layout
        instance = get_active_rig_instance()
        rig = instance.control_rig
        layout.label(text=instance.name, icon="ARMATURE_DATA")
        if rig and not owned(instance):
            layout.label(text="External control rig assigned", icon="INFO")
            return
        if not editable(instance):
            layout.label(text="Linked rig is read-only", icon="LOCKED")
            return
        if not rig:
            if instance.body_rig.animation_data and instance.body_rig.animation_data.action:
                layout.label(text="Starts from the current frame", icon="INFO")
            row = layout.row()
            row.scale_y = 1.4
            button(row, "BUILD", "Build Body Controls", "CON_ARMATURE")
            return
        root = instance.body_rig.pose.bones.get("root")
        link = root.constraints.get(LINK) if root else None
        if not link or getattr(link, "target", None) != rig:
            layout.label(text="Missing body binding", icon="ERROR")
        elif link.mute:
            layout.label(text="Body animation active", icon="INFO")
            button(layout, "ENABLE", "Use Controls", "CON_ARMATURE")
        else:
            row = layout.row(align=True)
            button(row, "POSE", "Pose Body", "POSE_HLT")
            if instance.face_board:
                button(row, "FACE", "Pose Face", "USER")
            box = layout.box()
            for index, limb in enumerate(LIMBS):
                row = box.row(align=True)
                row.label(text=f"{limb.kind} {limb.side.upper()}")
                blend = rig.get(limb.blend, 0)
                button(row, "FK", "FK", limb=index, active=blend == 0)
                row.prop(rig, f'["{limb.blend}"]', text="", slider=True)
                button(row, "IK", "IK", limb=index, active=blend == 1)
            for side in ("l", "r"):
                if f"grip_{side}" in rig and f"spread_{side}" in rig:
                    row = box.row(align=True)
                    row.label(text="Hand " + side.upper())
                    row.prop(rig, f'["grip_{side}"]', text="Grip", slider=True)
                    row.prop(rig, f'["spread_{side}"]', text="Spread", slider=True)
            grid = layout.grid_flow(columns=2, even_columns=True, align=True)
            for name in GROUPS:
                group = rig.data.collections.get(name)
                if group:
                    grid.prop(group, "is_visible", text=name, toggle=True)
            row = layout.row(align=True)
            button(row, "KEY", "Key Body", "KEY_HLT")
            button(row, "RESET", "Reset Body", "LOOP_BACK")
            for title, draw in (("Body Picker and Poses", animator.picker), ("Spaces and Mechanics", animator.advanced)):
                header, content = layout.panel("twi_" + draw.__name__, default_closed=True)
                header.label(text=title)
                if content:
                    draw(content, rig)
            button(layout, "MUTE", "Use Body Animation", "ACTION")
        layout.operator(motion.ConvertMotion.bl_idname, text="Convert Motion", icon="ACTION")
        button(layout, "REMOVE", "Remove Controls", "TRASH")


classes = (BodyControl, animator.PoseTool, motion.ConvertMotion, CHARACTER_DNA_PT_body_controls)
