# SPDX-License-Identifier: GPL-2.0-or-later

"""Route Maya Workflow Kit commands through the currently registered DNA panel.

Maya mode can be toggled independently of Character DNA. Look up the panel
at invocation time so disabled extensions and ordinary rigs keep kit behavior.
"""

import bpy


def _panel():
    return getattr(bpy.types, "CHARACTER_DNA_PT_body_controls", None)


def _command(original, command):
    def execute(self, context):
        panel = _panel()
        if panel:
            result = panel.kit_command(self, context, command)
            if result is not None:
                return result
        return original(self, context)

    return execute


def connect():
    from bl_ext.system.allset.marking import menus
    from bl_ext.system.allset.operators import ik_fk, joint_pick_walk, time_keys
    from bl_ext.system.allset.ui import cb_panel

    # A disable/enable cycle reuses the same Python modules. Older local
    # builds also have dispatch calls installed directly in the kit.
    walk = joint_pick_walk.walk_bone
    if walk.__module__ == __name__ or "kit_parents" in walk.__code__.co_consts:
        return

    key = time_keys.set_key
    body = cb_panel.ALLSET_PT_channel_box._body
    title = menus.with_object_name
    commands = {
        name: getattr(ik_fk, "ALLSET_OT_" + name)
        for name in ("ik_fk_key", "ik_solver_toggle", "move_ik_to_fk")
    }

    def walk_bone(bone, direction, skip_hidden=False):
        panel = _panel()
        if panel and (parents := panel.kit_parents(bone)):
            return joint_pick_walk._mapped_walk(bone, direction, parents)
        return walk(bone, direction, skip_hidden)

    def set_key(context, breakdown=False, channels=""):
        count = key(context, breakdown, channels)
        panel = _panel()
        if panel and not channels and not breakdown and context.scene.keying_sets.active is None:
            count += panel.kit_set_key(context)
        return count

    def channel_box(layout, context):
        panel = _panel()
        extra = panel.kit_channels(layout, context, cb_panel.lead(context)) if panel else 0
        return body(layout, context) + extra

    def with_object_name(menu, name):
        result = title(menu, name)
        panel = _panel()
        if panel and menu.name == "RMB_JOINT":
            context = bpy.context
            wm = context.window_manager
            return panel.kit_menu(result, context, getattr(wm, "allset_mm_target", ""),
                                  getattr(wm, "allset_mm_joint", ""))
        return result

    for command, operator in commands.items():
        operator.execute = _command(operator.execute, command)
    joint_pick_walk.walk_bone = walk_bone
    time_keys.set_key = set_key
    cb_panel.ALLSET_PT_channel_box._body = staticmethod(channel_box)
    menus.with_object_name = with_object_name
