# SPDX-License-Identifier: GPL-2.0-or-later

"""Picker, mirrored local poses and a per-character pose library saved in the blend."""

import json

import bpy
from mathutils import Matrix

from bl_ext.system.character_dna_pro import utilities
from bl_ext.system.character_dna_pro.constants import ToolInfo
from bl_ext.system.character_dna_pro.ui.callbacks import get_active_rig_instance
from . import keys, mechanics
from .rig import FK, LIMBS


LIBRARY = "twi_saved_poses"


def capture(rig):
    return dict(
        bones={b.name: [list(r) for r in b.matrix_basis] for b in keys.pose_bones(rig)},
        props={name: rig[name] for name in keys.properties(rig)},
    )


def opposite(name):
    if name.endswith(("_l", "_r")):
        return name[:-1] + ("l" if name.endswith("_r") else "r")
    return name


def reflected(source, target, matrix):
    # Reflect in character X, conjugated into each joint's DNA rest frame.
    flip = Matrix.Diagonal((-1., 1., 1., 1.))
    src = source.bone.matrix_local.to_quaternion().to_matrix().to_4x4()
    dst = target.bone.matrix_local.to_quaternion().to_matrix().to_4x4()
    basis = dst.transposed() @ flip @ src
    return basis @ matrix @ basis.transposed()


def apply(context, rig, data, mirror="", auto=True):
    def include(name):
        return not mirror or mirror == "FLIP" or name.endswith("_" + mirror)

    bones = rig.pose.bones
    matrices, props = {}, {}
    for name, rows in data["bones"].items():
        dest = opposite(name) if mirror else name
        if not include(name) or dest not in bones or name not in bones:
            continue
        matrix = Matrix(rows)
        matrices[dest] = reflected(bones[name], bones[dest], matrix) if mirror else matrix
    for key, value in data["props"].items():
        dest = opposite(key) if mirror else key
        if include(key) and dest in rig:
            if dest.startswith("space_") and value == 4:
                anchor = bones[mechanics.SPACE + dest[6:]]
                if not anchor.constraints["Prop"].target:
                    raise ValueError("Set the destination prop before applying this pose")
            props[dest] = value
    changed = [bones[n] for n in matrices]
    if auto and context.scene.tool_settings.use_keyframe_insert_auto:
        keys.validate(rig, keys.channels(rig, changed, props))
    for name, matrix in matrices.items():
        bones[name].matrix_basis = matrix
    for name, value in props.items():
        rig[name] = value
    rig.update_tag()
    context.view_layer.update()
    if auto and context.scene.tool_settings.use_keyframe_insert_auto:
        keys.key(rig, changed, props)


def select(context, rig, name, extend):
    utilities.switch_to_pose_mode(rig)
    if context.active_object != rig or rig.mode != "POSE":
        raise ValueError("Show the control rig in the current view layer first")
    targets = keys.pose_bones(rig) if name == "*" else [rig.pose.bones[name]]
    if not extend:
        bpy.ops.pose.select_all(action="DESELECT")
    for bone in targets:
        if not bone.custom_shape or bone.bone.hide:
            continue
        for group in bone.bone.collections:
            if name != "*":
                group.is_visible = True
        if any(group.is_visible_effectively for group in bone.bone.collections):
            if hasattr(bone, "select"):
                bone.select = True
            else:
                bone.bone.select = True
            rig.data.bones.active = bone.bone


class PoseTool(bpy.types.Operator):
    bl_idname = f"{ToolInfo.NAME}.body_pose_tool"
    bl_label = "Body Pose"
    bl_options = {"UNDO"}

    operation: bpy.props.EnumProperty(items=[
        ("PICK", "Select Control", "Shift-click to add to selection"),
        ("SAVE", "Save Pose", "Save body controls and settings on this character"),
        ("LOAD", "Apply Pose", "Recall the stored body pose"),
        ("DELETE", "Delete Pose", "Delete this saved pose"),
        ("FLIP", "Mirror Body", "Reflect the entire pose across character X"),
        ("l", "Copy Left to Right", "Mirror the left limbs to the right"),
        ("r", "Copy Right to Left", "Mirror the right limbs to the left"),
    ], options={"SKIP_SAVE"})
    name: bpy.props.StringProperty(name="Pose name", options={"SKIP_SAVE"})
    extend: bpy.props.BoolProperty(options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def description(cls, context, properties):
        return properties.bl_rna.properties["operation"].enum_items[properties.operation].description

    @classmethod
    def poll(cls, context):
        from . import editable, owned
        inst = get_active_rig_instance()
        return context.mode in {"OBJECT", "POSE"} and editable(inst) and owned(inst)

    def draw(self, context):
        self.layout.prop(self, "name")

    def invoke(self, context, event):
        self.extend = event.shift
        if self.operation == "SAVE":
            return context.window_manager.invoke_props_dialog(self, title="Save Body Pose")
        if self.operation == "DELETE":
            return context.window_manager.invoke_confirm(self, event, title=f'Delete "{self.name}"?')
        return self.execute(context)

    def execute(self, context):
        rig = get_active_rig_instance().control_rig
        op = self.operation
        name = self.name.strip()
        try:
            if op == "PICK":
                select(context, rig, name, self.extend)
            elif op in {"FLIP", "l", "r"}:
                apply(context, rig, capture(rig), op)
            elif op == "SAVE":
                if not name or len(name.encode()) > 60 or name in rig.get(LIBRARY, {}):
                    raise ValueError("Use a unique, nonempty pose name of up to 60 bytes")
                if LIBRARY not in rig:
                    rig[LIBRARY] = {}
                rig[LIBRARY][name] = json.dumps(capture(rig))
            elif op == "LOAD":
                apply(context, rig, json.loads(rig[LIBRARY][name]))
            elif op == "DELETE":
                del rig[LIBRARY][name]
        except (ValueError, KeyError, RuntimeError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


def tool(layout, op, text, name="", icon="NONE"):
    button = layout.operator(PoseTool.bl_idname, text=text, icon=icon)
    button.operation, button.name = op, name


def picker(layout, rig):
    def pick(row, label, name):
        bone = rig.pose.bones.get(name)
        if not bone or bone.bone.hide:
            row.label(text="")
            return
        tool(row, "PICK", label, name)

    def limbs(row, kind, side, index):
        limb = next(l for l in LIMBS if l.side == side and l.kind == kind)
        if rig[limb.blend] == 1:
            names = [limb.pole, limb.target, limb.roll if kind == "Leg" else FK + "index_01_" + side]
            labels = ["Elbow", "Hand IK", "Index"] if kind == "Arm" else ["Knee", "Foot IK", "Roll"]
        else:
            names = [FK + n for n in limb.joints]
            labels = ["Upper", "Forearm", "Hand"] if kind == "Arm" else ["Thigh", "Calf", "Foot"]
        pick(row, labels[index], names[index])

    tool(layout, "PICK", "Select Visible Controls", "*", "RESTRICT_SELECT_OFF")
    box = layout.box()
    centers = [("Head", "head"), ("Neck", "neck_01"), ("Chest", "spine_05"), ("Spine", "spine_03"),
               ("Waist", "spine_01"), ("Hips", "pelvis"), ("Root", "root")]
    for i, (label, center) in enumerate(centers):
        row = box.row(align=True)
        for side in ("r", "c", "l"):
            if side == "c":
                pick(row, label, FK + center)
            elif not i:
                pick(row, "Shoulder " + side.upper(), FK + "clavicle_" + side)
            else:
                limbs(row, "Arm" if i < 4 else "Leg", side, (i - 1) % 3)
    row = layout.row(align=True)
    tool(row, "r", "R to L")
    tool(row, "FLIP", "Flip Pose", icon="MOD_MIRROR")
    tool(row, "l", "L to R")
    tool(layout, "SAVE", "Save Body Pose", icon="ADD")
    for name in sorted(rig.get(LIBRARY, {}).keys()):
        row = layout.row(align=True)
        tool(row, "LOAD", name, name, "POSE_HLT")
        tool(row, "DELETE", "", name, "X")


def advanced(layout, rig):
    if not rig.get("twi_extra_channels"):
        layout.operator(ToolInfo.NAME + ".body_control", text="Add Advanced Controls").operation = "UPGRADE"
        return
    row = layout.row(align=True)
    for name in ("chest", "head"):
        row.prop(rig, f'["isolate_{name}"]', text=name.title() + " isolation", slider=True)
    for index, limb in enumerate(LIMBS):
        section, body = layout.panel(f"twi_{limb.blend}", default_closed=True)
        section.label(text=limb.kind + " " + limb.side.upper())
        if body is None:
            continue
        label = mechanics.suffix(limb)
        body.prop(rig, f'["isolate_{label}"]', text="FK isolation", slider=True)
        body.prop(rig, f'["stretch_{label}"]', text="IK stretch", slider=True)
        body.label(text="Target and pole space")
        grid = body.grid_flow(columns=3, even_columns=True, align=True)
        for i, name in enumerate(mechanics.SPACES):
            button = grid.operator(ToolInfo.NAME + ".body_control", text=name,
                                   depress=rig["space_" + label] == i)
            button.operation, button.limb, button.space = "SPACE", index, i
        con = rig.pose.bones[mechanics.SPACE + label].constraints["Prop"]
        body.prop(con, "target", text="Prop")
        if limb.kind == "Leg":
            for pivot in mechanics.PIVOTS:
                if pivot + "_" + label in rig:
                    body.prop(rig, f'["{pivot}_{label}"]', text=pivot.title(), slider=True)
