# SPDX-License-Identifier: GPL-2.0-or-later

"""Ensure extension activation order and reloads do not duplicate commands."""

import addon_utils
import bpy

if not bpy.app.background:
    raise RuntimeError("Use a separate background Blender process")

pro = "bl_ext.system.character_dna_pro"
kit = "bl_ext.system.allset"
panel = "CHARACTER_DNA_PT_body_controls"

assert getattr(bpy.types, panel).__module__ == "_twi.twi_control_rig"
addon_utils.disable(pro)
assert not hasattr(bpy.types, panel)

from bl_ext.system.allset.marking import menus
from bl_ext.system.allset.operators import joint_pick_walk

walk = joint_pick_walk.walk_bone
assert walk.__module__ == "_twi.maya_workflow"
assert menus.with_object_name(menus.RMB_JOINT, "joint").radial == menus.RMB_JOINT.radial
addon_utils.disable(kit)
assert not addon_utils.check(kit)[1]
for name in (pro, kit):
    assert addon_utils.enable(name) is not None
    assert getattr(bpy.types, panel).__module__ == "_twi.twi_control_rig"

from bl_ext.system.character_dna_pro import classes
from _twi import twi_control_rig

assert all(classes.count(cls) == 1 for cls in twi_control_rig.classes)
assert joint_pick_walk.walk_bone is walk
print("PASS independent extension activation and reload")
