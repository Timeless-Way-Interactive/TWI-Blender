# SPDX-License-Identifier: GPL-2.0-or-later

"""Small reusable wire meshes. Only the pose bones reference them, never the scene."""

from math import cos, sin, tau

import bpy
from mathutils import Vector


def widget(kind):
    name = "WGT-TWI-DNA-" + kind
    existing = bpy.data.objects.get(name)
    if existing and existing.get("twi_widget"):
        return existing

    vertices, edges = [], []

    def loop(points):
        start = len(vertices)
        vertices.extend(points)
        edges.extend((start + i, start + (i + 1) % len(points)) for i in range(len(points)))

    def ring(radius):
        loop([(radius * cos(i * tau / 48), radius * sin(i * tau / 48), 0) for i in range(48)])

    if kind == "target":
        for z in (-1, 1):
            loop([(-1, -1, z), (1, -1, z), (1, 1, z), (-1, 1, z)])
        edges.extend((i, i + 4) for i in range(4))
    elif kind == "pole":
        loop([(1, 0, 0), (0, 1, 0), (-1, 0, 0), (0, -1, 0)])
        vertices.extend([(0, 0, 1), (0, 0, -1)])
        edges.extend((i, j) for i in range(4) for j in (4, 5))
    elif kind == "root":
        ring(0.86)
        ring(1)
        for x, y in ((1, 0), (-1, 0), (0, -1), (0, 1)):
            loop([(x - y * .13, y + x * .13, 0), (x * 1.23, y * 1.23, 0),
                  (x + y * .13, y - x * .13, 0)])
    else:
        ring(1)
        if kind == "hips":
            ring(.92)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, edges, [])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj["twi_widget"] = True
    return obj


def style(bone, kind, size, group, *, normal=None, offset=None, aspect=(1, 1, 1)):
    bone.id_data.data.collections[group].assign(bone.bone)
    bone.custom_shape = widget(kind)
    bone.use_custom_shape_bone_size = False
    bone.custom_shape_scale_xyz = tuple(size * value for value in aspect)
    # DNA joint axes are independent of anatomical segment directions.
    inverse = bone.bone.matrix_local.to_quaternion().inverted()
    axis = normal if normal is not None and normal.length else Vector((0, 0, 1))
    orientation = axis.to_track_quat("Z", "Y")
    bone.custom_shape_rotation_euler = (inverse @ orientation).to_euler()
    if offset is not None:
        bone.custom_shape_translation = inverse @ offset
    bone.custom_shape_wire_width = 2 if kind != "ring" else 1.5
    bone.color.palette = "CUSTOM"
    color = bone.color.custom
    color.normal = ((.18, .58, 1) if bone.name.endswith("_l") else
                    (1, .26, .16) if bone.name.endswith("_r") else (1, .72, .12))
    color.select = (.4, 1, .65)
    color.active = (1, 1, .8)
    bone.lock_scale = (True,) * 3
    bone.lock_location = (kind not in {"hips", "root", "target", "pole"},) * 3
    bone.lock_rotation = (kind == "pole",) * 3
    bone.lock_rotation_w = kind == "pole"
