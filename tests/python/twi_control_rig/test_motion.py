# SPDX-License-Identifier: GPL-2.0-or-later

"""Retarget the real MetaHuman ROM FBX, switch an animated limb, and bake it back."""

from pathlib import Path
import shutil
import sys
import tempfile

import bpy

from _twi.twi_control_rig.rig import controls

fixtures = Path(__file__).resolve().parents[3] / "extern/character-dna-addon/tests/test_files"
ops = bpy.ops.character_dna_pro
scene = bpy.context.scene


def sample(frame):
    scene.frame_set(frame)
    return {n: body.pose.bones[n].matrix.copy() for n in names}


def compare(label):
    errors = []
    for frame, reference in samples.items():
        result = sample(frame)
        for name in result:
            errors.append((max(abs(a-b) for row, ref in zip(result[name], reference[name])
                               for a, b in zip(row, ref)), name, frame))
    print("Maximum matrix error", label, max(errors))
    assert max(errors)[0] < .001


with tempfile.TemporaryDirectory() as folder:
    dna = shutil.copyfile(fixtures / "dna/ada/body.dna", Path(folder) / "body.dna")
    assert ops.import_dna(filepath=str(dna), import_mesh=True, import_materials=False, import_bones=True,
                          **{f"import_lod{i}": i == 0 for i in range(8)}) == {"FINISHED"}
    inst = scene.character_dna_pro.rig_instance_list[0]
    body = inst.body_rig
    names = controls(body)
    assert ops.body_control(operation="BUILD") == {"FINISHED"}
    rig = inst.control_rig
    assert ops.body_control(operation="MUTE") == {"FINISHED"}
    fbx = fixtures / "animation/body/MHC_BodyROM.fbx"
    assert ops.import_component_animation(filepath=str(fbx), component_type="body") == {"FINISHED"}
    source = body.animation_data.action
    print("FBX", source.name, source.frame_range)
    # Find a moving section of the clip for the left arm.
    start = int(source.frame_range.x)
    end = int(source.frame_range.y)
    a = body.pose.bones["hand_l"]
    def hand(frame):
        scene.frame_set(frame)
        return a.head.copy()
    jump, first = max(((hand(f + 6) - hand(f)).length, f) for f in range(start, end - 7, 8))
    print("Wrist travel", jump, first)
    assert jump > .005
    samples = {f: sample(f) for f in range(first, first+7)}
    for mode in ("BODY", "IK", "FK"):
        prior = rig.animation_data.action
        assert ops.convert_body_motion(mode=mode, limb="0", start=first, end=first+6) == {"FINISHED"}
        assert body.animation_data.action == source
        assert rig.animation_data.action != prior
        if prior:
            assert prior.use_fake_user
        compare(mode)
    assert ops.bake_component_animation(component_type="body", action_name="ROM Test", start_frame=first,
                                        end_frame=first+6, replace_action=False) == {"FINISHED"}
    assert ops.body_control(operation="MUTE") == {"FINISHED"}
    compare("DNA bake")
    if "--" in sys.argv:
        target = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
        bpy.ops.object.mode_set(mode="OBJECT")
        bpy.ops.object.select_all(action="DESELECT")
        for ob in (body, inst.body_mesh):
            ob.hide_set(False)
            ob.select_set(True)
        body.name = "Armature"
        scene.frame_start, scene.frame_end = first, first + 6
        assert bpy.ops.export_scene.fbx(
            filepath=str(target), use_selection=True, object_types={"MESH", "ARMATURE"},
            add_leaf_bones=False, bake_anim=True, bake_anim_use_nla_strips=False,
            bake_anim_use_all_actions=False, bake_anim_simplify_factor=0.,
            use_mesh_modifiers=False, use_custom_props=False) == {"FINISHED"}
