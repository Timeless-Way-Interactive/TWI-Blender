# SPDX-License-Identifier: GPL-2.0-or-later

"""Optional TWI integrations. Never import one extension to enable the other."""


def prepare_extension(module):
    if module.__name__ == "bl_ext.system.character_dna_pro":
        import bpy
        from . import twi_control_rig
        from bl_ext.system.character_dna_pro.utilities import action

        # Pro 0.15.1 looks up this operator by its Python name on disable.
        # Its registered RNA identifier has an extra _PRO. Only retire the
        # stale class belonging to this extension before it registers again.
        sync = getattr(module.native_runtime, "CHARACTER_DNA_OT_sync_native_runtime", None)
        if sync and sync.is_registered and sync.bl_rna.identifier == "CHARACTER_DNA_PRO_OT_sync_native_runtime":
            bpy.utils.unregister_class(sync)

        # Character DNA unregisters the same list in reverse order. Replace
        # earlier TWI classes on reload or when upgrading a locally patched Pro.
        classes = module.classes
        legacy = module.__name__ + ".twi_control_rig"
        existing = [cls for cls in classes if not cls.__module__.startswith((legacy, twi_control_rig.__name__))]
        classes[:] = [*twi_control_rig.classes, *existing]

        # In 0.15.1 the visual bake transforms the root out of world space
        # twice. PoseBone.matrix is already in armature space.
        original = action.get_pose_bone_local_transform
        if "matrix_world" in original.__code__.co_names:
            def local_transform(pose_bone):
                if pose_bone.parent:
                    return original(pose_bone)
                matrix = pose_bone.bone.matrix_local.inverted_safe() @ pose_bone.matrix
                location, rotation, scale = matrix.decompose()
                return location, rotation.normalized(), scale

            action.get_pose_bone_local_transform = local_transform

    elif module.__name__ == "bl_ext.system.allset":
        from . import maya_workflow
        maya_workflow.connect()
