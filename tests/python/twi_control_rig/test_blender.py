# SPDX-License-Identifier: GPL-2.0-or-later

"""Headless integration test against the installed TWI Blender extension."""

from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import sys
from types import SimpleNamespace

import bpy
from mathutils import Matrix, Quaternion, Vector

from _twi.twi_control_rig.rig import FK, LIMBS, LINK, _visible_collection, controls


def op(operation, limb=0):
    result = bpy.ops.character_dna_pro.body_control(operation=operation, limb=limb)
    assert result == {"FINISHED"}, (operation, result)
    bpy.context.view_layer.update()


def instance():
    return bpy.context.scene.character_dna_pro.rig_instance_list[0]


def snapshot():
    bpy.context.view_layer.update()
    body = instance().body_rig
    # Blender can mark the synthetic root invisible while keeping its children visible.
    root = bpy.context.view_layer.layer_collection
    hidden_root = SimpleNamespace(is_visible=False, collection=root.collection, children=root.children)
    assert _visible_collection(hidden_root, body, root=True) in body.users_collection
    return {name: body.pose.bones[name].matrix.copy() for name in controls(body)}


def check_pose(expected, tolerance=1e-4):
    actual = snapshot()
    assert actual.keys() == expected.keys()
    for name, matrix in expected.items():
        error = max(abs(a - b) for row, ref in zip(actual[name], matrix) for a, b in zip(row, ref))
        assert error < tolerance, (name, error)


def check_mechanics(rig, body):
    def update():
        rig.update_tag()
        bpy.context.view_layer.update()

    def move(bone, delta):
        bone.matrix = Matrix.Translation(delta) @ bone.matrix
        update()

    def space(index):
        assert bpy.ops.character_dna_pro.body_control(operation="SPACE", limb=2, space=index) == {"FINISHED"}

    op("RESET")
    op("IK", 2)
    foot = rig.pose.bones["IK-foot_l"]
    root = rig.pose.bones["CTRL-root"]
    move(root, (.1, 0, 0))
    held = foot.head.copy()
    space(1)
    move(root, (.04, 0, 0))
    assert (foot.head - held).length < 1e-5
    for i in (2, 3, 0):
        space(i)
        assert (foot.head - held).length < 1e-5
    prop = bpy.data.objects.new("Test Handle", None)
    bpy.context.collection.objects.link(prop)
    prop.location.x = 1.
    con = rig.pose.bones["MCH-space-leg_l"].constraints["Prop"]
    con.target = prop
    space(4)
    assert (foot.head - held).length < 1e-5
    prop.location.y += .1
    update()
    expected = rig.matrix_world.inverted().to_3x3() @ Vector((0., .1, 0.))
    assert (foot.head - held - expected).length < 1e-5
    op("RESET")
    con.target = None
    bpy.data.objects.remove(prop, do_unlink=True)
    op("IK", 2)
    ankle = body.pose.bones["foot_l"]
    for key in ("bank_leg_l", "toe_leg_l", "heel_leg_l"):
        start = ankle.head.copy()
        rig[key] = .45
        update()
        assert (ankle.head - start).length > .005
        rig[key] = 0.
        update()
    move(foot, (0, 0, -.12))
    assert (ankle.head - foot.head).length > .05
    rig["stretch_leg_l"] = 1.
    update()
    assert (ankle.head - foot.head).length < .0005
    before = snapshot()
    op("FK", 2)
    check_pose(before, .001)
    op("RESET")
    tool = bpy.ops.character_dna_pro.body_pose_tool
    assert tool(operation="PICK", name="CTRL-hand_l") == {"FINISHED"}
    assert bpy.context.active_pose_bone.name == "CTRL-hand_l"
    rig["grip_l"] = .73
    update()
    assert tool(operation="SAVE", name="Hand") == {"FINISHED"}
    assert tool(operation="FLIP") == {"FINISHED"}
    assert abs(rig["grip_r"] - .73) < 1e-5 and rig["grip_l"] == 0.
    assert tool(operation="LOAD", name="Hand") == {"FINISHED"}
    assert abs(rig["grip_l"] - .73) < 1e-5 and rig["grip_r"] == 0.
    assert tool(operation="DELETE", name="Hand") == {"FINISHED"}


def run(directory, dna):
    path = shutil.copyfile(dna, directory / "body.dna")
    result = bpy.ops.character_dna_pro.import_dna(
        filepath=str(path), import_mesh=True, import_materials=False, import_bones=True,
        **{f"import_lod{i}": i == 0 for i in range(8)},
    )
    assert result == {"FINISHED"}
    body = instance().body_rig
    body.location.x += 2
    body.rotation_euler.z = .45
    source = body.pose.bones["spine_01"]
    source.rotation_quaternion = Quaternion((1, 0, 0), .14)
    source.keyframe_insert(data_path="rotation_quaternion")
    action = body.animation_data.action
    prior = source.constraints.new("LIMIT_ROTATION")
    initial = snapshot()
    hierarchy = [(b.name, b.parent and b.parent.name) for b in body.data.bones]
    op("BUILD")
    rig = instance().control_rig
    assert rig.visible_get() and rig.mode == "POSE" and rig.parent == body
    assert not any(b.use_deform for b in rig.data.bones)
    assert body.animation_data.action == action
    assert not (set(initial) & set(instance().body_driven_bone_names))
    assert all((LINK in b.constraints) == (b.name in initial) for b in body.pose.bones)
    check_pose(initial)
    try:
        op("BUILD")
    except RuntimeError as error:
        assert "already assigned" in str(error)
    else:
        raise AssertionError("Duplicate build succeeded")
    assert instance().control_rig == rig
    for i, limb in enumerate(LIMBS):
        bones = rig.pose.bones
        upper, lower, end = limb.joints
        bones[FK + upper].rotation_quaternion = Quaternion((0, 0, 1), .32)
        bones[FK + lower].rotation_quaternion = Quaternion((1, 0, 0), -.33)
        fk = snapshot()
        op("IK", i)
        check_pose(fk)
        assert rig.data.bones[FK + upper].hide and not rig.data.bones[limb.target].hide
        goal = bones[limb.target]
        goal.matrix = Matrix.Translation((body.pose.bones[upper].head - goal.head) * .22) @ goal.matrix
        ik = snapshot()
        assert (goal.head - ik[end].translation).length < .0002
        assert (ik[end].translation - fk[end].translation).length > .04
        if limb.kind == "Leg":
            bones[limb.roll].rotation_quaternion = Quaternion((1, 0, 0), .15)
            rolled = snapshot()
            assert (rolled[end].translation - ik[end].translation).length > .001
            ik = rolled
        op("FK", i)
        check_pose(ik)
    check_mechanics(rig, body)
    op("RESET")
    op("MUTE")
    check_pose(initial)
    op("ENABLE")
    op("KEY")
    neutral = snapshot()
    bpy.context.scene.frame_set(2)
    bpy.context.scene.tool_settings.use_keyframe_insert_auto = True
    op("IK")
    rig["grip_l"] = 1.
    rig["spread_r"] = .75
    rig.update_tag()
    hand = rig.pose.bones["IK-hand_l"]
    hand.matrix = Matrix.Translation((-.04, 0, .12)) @ hand.matrix
    op("KEY")
    posed = snapshot()
    assert (posed["index_03_l"].translation - neutral["index_03_l"].translation).length > .04
    assert (posed["index_03_r"].translation - neutral["index_03_r"].translation).length > .003
    assert all(curve.driver.is_valid for curve in rig.animation_data.drivers)
    assert all(curve.driver.is_valid for curve in rig.data.animation_data.drivers)
    assert [(b.name, b.parent and b.parent.name) for b in body.data.bones] == hierarchy

    prior_name = prior.name
    blend = str(directory / "controls.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False, use_scripts=False)
    rig = instance().control_rig
    body = instance().body_rig
    assert rig.pose.bones["CTRL-root"].custom_shape
    for frame, expected in ((1, neutral), (2, posed)):
        bpy.context.scene.frame_set(frame)
        check_pose(expected)
    result = bpy.ops.character_dna_pro.bake_component_animation(
        component_type="body", action_name="TestBake", start_frame=1, end_frame=2, replace_action=False)
    assert result == {"FINISHED"}
    op("MUTE")
    for frame, expected in ((1, neutral), (2, posed)):
        bpy.context.scene.frame_set(frame)
        check_pose(expected)
    saved_action = rig.animation_data.action
    op("REMOVE")
    assert not instance().control_rig and saved_action.use_fake_user
    assert not any(LINK in b.constraints for b in body.pose.bones)
    assert prior_name in body.pose.bones["spine_01"].constraints
    check_pose(posed)
    collection = body.users_collection[0]
    collection.hide_select = True
    op("BUILD")
    assert collection.hide_select and instance().control_rig.visible_get()
    assert bpy.context.scene.collection in instance().control_rig.users_collection
    op("REMOVE")
    print(f"PASS: {dna.name}, {len(hierarchy)} body joints, {len(initial)} controlled joints")


if __name__ == "__main__":
    default = Path(bpy.utils.system_resource("EXTENSIONS")) / "system/character_dna_pro"
    source = (Path(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else
              default / "editors/shared/resources/dna/metahuman/full_body/body.dna")
    with TemporaryDirectory() as folder:
        run(Path(folder), source)
