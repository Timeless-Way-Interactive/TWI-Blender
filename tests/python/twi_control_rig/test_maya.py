# SPDX-License-Identifier: GPL-2.0-or-later

"""Exercise the bundled kit in Maya mode without touching user preferences."""
from pathlib import Path
import shutil
import tempfile

import bpy
from bl_ext.system.allset import switch, compat
from bl_ext.system.allset.ui import cb_nodes, cb_values
from bl_ext.system.allset.operators import joint_pick_walk as walk

if not bpy.app.background:
    raise RuntimeError("Use a separate background Blender process")

tmp = tempfile.TemporaryDirectory()
work = Path(tmp.name)
dna = Path(bpy.utils.system_resource("EXTENSIONS")) / "system/character_dna_pro/editors/shared/resources/dna/metahuman/full_body/body.dna"
path = shutil.copyfile(dna, work / "body.dna")
ops = bpy.ops.character_dna_pro
assert ops.import_dna(filepath=str(path), import_mesh=True, import_materials=False,
                      **{f"import_lod{i}": i == 0 for i in range(8)}) == {"FINISHED"}
assert ops.body_control(operation="BUILD") == {"FINISHED"}
assert ops.body_control(operation="IK", limb=2) == {"FINISHED"}
assert bpy.ops.wm.save_as_mainfile(filepath=str(work / "maya.blend")) == {"FINISHED"}
switch.set_mode(True, layout=False)
assert switch.is_on()
context = bpy.context
inst = context.scene.character_dna_pro.rig_instance_list[0]
rig = inst.control_rig
checks = {}


def pick(name):
    bpy.ops.pose.select_all(action="DESELECT")
    pb = rig.pose.bones[name]
    rig.data.bones.active = pb.bone
    cb_nodes.set_bone_selected(pb, True)
    context.view_layer.update()
    assert cb_nodes.lead(context) == pb
    return pb


def command(operator):
    try:
        return operator() == {"FINISHED"}
    except RuntimeError as exc:
        print(str(exc))
        return False


def keyed(pb, channel):
    return any(f.data_path == pb.path_from_id(channel) for f in compat.id_fcurves(rig))


pb = pick("CTRL-upperarm_l")
before = inst.body_rig.pose.bones["hand_l"].head.copy()
cb_values.set_value(pb, "rx", .22)
context.view_layer.update()
checks["Channel Box edit drives wrist"] = (
    abs(cb_values.get_value(pb, "rx") - .22) < .00001 and
    (inst.body_rig.pose.bones["hand_l"].head - before).length > .01
)
checks["Set Key on FK"] = command(bpy.ops.allset.set_key) and keyed(pb, "rotation_quaternion")
pb = pick("IK-foot_l")
checks["Set Key on IK"] = command(bpy.ops.allset.set_key) and keyed(pb, "location")
finger = rig.data.bones["CTRL-index_metacarpal_l"]
checks["Pick Walk from palm to wrist"] = walk.walk_bone(finger, "UP", True).name == "CTRL-hand_l"

from bl_ext.system.allset.marking.menus import RMB_JOINT, with_object_name
context.window_manager.allset_mm_target = rig.name
context.window_manager.allset_mm_joint = pb.name
menu = with_object_name(RMB_JOINT, pb.name)
checks["RMB menu"] = menu is not RMB_JOINT and menu.radial["SE"][0] == "Match IK"
assert "SE" not in RMB_JOINT.radial or RMB_JOINT.radial["SE"][0] != "Match IK"
checks["Set Key includes IK property"] = any(fc.data_path == '["ik_leg_l"]' for fc in compat.id_fcurves(rig))

for op in ("ik_fk_key", "move_ik_to_fk", "ik_solver_toggle"):
    pick("IK-foot_l")
    checks["Kit accepts " + op] = command(getattr(bpy.ops.allset, op))

checks["Toggle switches to FK"] = rig["ik_leg_l"] == 0.
# Reload to isolate layer tests from any successful IK commands.
bpy.ops.wm.open_mainfile(filepath=bpy.data.filepath, load_ui=False, use_scripts=False)
rig = context.scene.character_dna_pro.rig_instance_list[0].control_rig
pb = pick("IK-foot_l")
assert bpy.ops.allset.anim_layer_create(from_selected=True) == {"FINISHED"}
context.scene.frame_set(5)
pb.location.x += .025
context.view_layer.update()
expected = pb.location.copy()
assert command(bpy.ops.allset.set_key)
context.scene.frame_set(1)
context.scene.frame_set(5)
checks["Layered Set Key replays"] = (pb.location - expected).length < 1e-5

context.scene.frame_set(8)
pb.location.z += .044
context.view_layer.update()
expected = pb.location.copy()
try:
    result = bpy.ops.character_dna_pro.body_control(operation="KEY")
except RuntimeError as exc:
    print(str(exc))
    result = {"CANCELLED"}
for track in rig.animation_data.nla_tracks:
    paths = [f.data_path for strip in track.strips for layer in strip.action.layers
             for keys in layer.strips for bag in keys.channelbags for f in bag.fcurves
             if any(abs(k.co.x - 8) < .001 for k in f.keyframe_points)]
    print("Frame 8 keys", track.name, len(paths))
context.scene.frame_set(20)
context.scene.frame_set(8)
error = (pb.location - expected).length
print("Foot control local translation error (scene units)", error)
checks["Layered Key Body replays foot"] = result == {"FINISHED"} and error < 1e-5
context.scene.allset_anim_layers[1].lock = True
try:
    ops.body_control(operation="KEY")
except RuntimeError as exc:
    checks["Locked layer refuses Key Body"] = "Cannot key" in str(exc)
else:
    checks["Locked layer refuses Key Body"] = False
tmp.cleanup()
for test, passed in checks.items():
    print("PASS" if passed else "FAIL", test)
if not all(checks.values()):
    raise AssertionError("Maya Workflow Kit parity checks failed")
