# SPDX-License-Identifier: GPL-2.0-or-later

"""Compare generated controls to the upstream Unreal 5.8.4 Ada LOD0 capture."""

from pathlib import Path
import hashlib
import json
import shutil
import tempfile

import bpy
from mathutils import Quaternion, Vector

fixtures = Path(__file__).resolve().parents[3] / "extern/character-dna-addon/tests/test_files"
capture = fixtures / "json/poses_unreal/ada_body_rig"
inputs = json.loads((capture / "inputs.json").read_text())
dna = fixtures / "dna/ada_unreal/body.dna"
assert hashlib.sha256(dna.read_bytes()).hexdigest() == inputs["dna_sha256"]
assert len(inputs["frames"]) == 215
with tempfile.TemporaryDirectory() as work:
    source = shutil.copyfile(dna, Path(work) / "body.dna")
    assert bpy.ops.character_dna_pro.import_dna(
        filepath=str(source), import_mesh=True, import_bones=True, import_materials=False,
        **{f"import_lod{i}": i == 0 for i in range(8)}) == {"FINISHED"}
    assert bpy.ops.character_dna_pro.body_control(operation="BUILD") == {"FINISHED"}
    inst = bpy.context.scene.character_dna_pro.rig_instance_list[0]
    rig = inst.control_rig
    worst = (0., "", "")
    count = outside = 0
    last = []
    for frame in inputs["frames"]:
        for pb in last:
            pb.rotation_quaternion.identity()
        last = []
        for name, (x, y, z, w) in frame["drivers"].items():
            pb = rig.pose.bones["CTRL-" + name]
            pb.rotation_quaternion = Quaternion((w, x, -z, y))
            last.append(pb)
        bpy.context.view_layer.update()
        body = inst.body_rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        expected = json.loads((capture / (frame["solver"] or "_neutral") / (frame["pose"] + ".json")).read_text())
        assert len(expected) == 342
        for name, point in expected.items():
            error = (body.matrix_world @ body.pose.bones[name].head - Vector(point)).length
            worst = max(worst, (error, frame["pose"], name))
            count += 1
            outside += int(error > .001)
    print(f"Unreal comparison: {count} joint positions, {outside} outside 1 mm, maximum {worst}")
    assert not outside
