# SPDX-License-Identifier: GPL-2.0-or-later

"""Generate a non-deforming controller from the active body's rest skeleton."""

from dataclasses import dataclass

import bpy
from mathutils import Vector

from bl_ext.system.character_dna_pro import utilities
from .widgets import style


TAG = "twi_dna_controls"
LINK = "TWI Body Control"
FK = "CTRL-"
OUTPUT = "MCH-out-"
SOLVER = "MCH-solve-"
MATCH = "MCH-match-"
GROUPS = ("Torso", "Arms FK", "Legs FK", "Arms IK", "Legs IK", "Fingers", "Toes")
TORSO = ("root", "pelvis", *(f"spine_{n:02}" for n in range(1, 6)), "neck_01", "neck_02", "head")
DIGITS = ("thumb", "index", "middle", "ring", "pinky")
TOES = ("bigtoe", "indextoe", "middletoe", "ringtoe", "littletoe")


@dataclass(frozen=True)
class Limb:
    kind: str
    side: str

    @property
    def joints(self):
        parts = ("upperarm", "lowerarm", "hand") if self.kind == "Arm" else ("thigh", "calf", "foot")
        return tuple(f"{part}_{self.side}" for part in parts)

    @property
    def blend(self):
        return f"ik_{self.kind.lower()}_{self.side}"

    @property
    def target(self):
        return "IK-" + self.joints[2]

    @property
    def pole(self):
        return ("Pole-elbow_" if self.kind == "Arm" else "Pole-knee_") + self.side

    @property
    def roll(self):
        return "Roll-ball_" + self.side


LIMBS = tuple(Limb(kind, side) for kind in ("Arm", "Leg") for side in ("l", "r"))
LIMB_JOINTS = {name for limb in LIMBS for name in limb.joints}
HAND_PROPERTIES = ("grip_l", "grip_r", "spread_l", "spread_r")


def controls(body):
    """Whitelist inputs. Never clone or constrain RigLogic outputs or facial joints."""
    names = list(TORSO)
    for side in ("l", "r"):
        names.append("clavicle_" + side)
        for limb in LIMBS:
            if limb.side == side:
                names.extend(limb.joints)
        names.append("ball_" + side)
        for digit in DIGITS:
            names.extend(f"{digit}_{part}_{side}" for part in ("metacarpal", "01", "02", "03"))
        for toe in TOES:
            names.extend(f"{toe}_{part}_{side}" for part in ("01", "02"))
    return [name for name in names if name in body.data.bones]


def validate(body):
    bones = body.data.bones
    required = {"root", "pelvis", "spine_01", "head", *LIMB_JOINTS}
    missing = sorted(required.difference(bones.keys()))
    if missing:
        raise ValueError("Missing MetaHuman joints: " + ", ".join(missing))
    if any(c.name == LINK for b in body.pose.bones for c in b.constraints):
        raise ValueError("This body already has controls. Restore its Control Rig field first.")
    for limb in LIMBS:
        a, b, c = (bones[name] for name in limb.joints)
        if b.parent != a or c.parent != b or min(
            (a.head_local - b.head_local).length, (b.head_local - c.head_local).length,
            (a.head_local - c.head_local).length,
        ) < 1e-5:
            raise ValueError(f"Invalid joint chain at {a.name}")
    if (bones["head"].head_local - bones["root"].head_local).length < 1e-5:
        raise ValueError("Invalid body height")


def pole_position(limb, start, middle, end):
    axis = (end - start).normalized()
    bend = middle - start
    bend -= axis * bend.dot(axis)
    if bend.length < 1e-5:
        # Straight rest pose. Elbows face back, knees forward in Blender.
        bend = Vector((0, 1 if limb.kind == "Arm" else -1, 0))
        bend -= axis * bend.dot(axis)
        if bend.length < 1e-5:
            bend = axis.orthogonal()
    return middle + bend.normalized() * ((middle - start).length + (end - middle).length) * .55


def output(name):
    return (OUTPUT if name in LIMB_JOINTS else FK) + name


def _skeleton(body, rig, names):
    edit = rig.data.edit_bones
    bones = body.data.bones

    def clone(key, source, parent=None):
        joint = bones[source]
        bone = edit.new(key)
        bone.length = joint.length
        bone.matrix = joint.matrix_local
        bone.use_deform = False
        bone.parent = parent
        return bone

    for name in names:
        clone(FK + name, name)
        if name in LIMB_JOINTS:
            clone(OUTPUT + name, name)

    for name in names:
        parent = bones[name].parent
        while parent and parent.name not in names:
            parent = parent.parent
        if parent:
            follow = edit[output(parent.name)]
            edit[FK + name].parent = edit[FK + parent.name] if name in LIMB_JOINTS else follow
            if name in LIMB_JOINTS:
                edit[OUTPUT + name].parent = follow

    # Place the hand pose offsets above the FK rings. Animators can refine each
    # knuckle independently, even when a grip is keyed on the entire hand.
    for name, prop, _, _ in _finger_offsets(bones):
        control = edit[FK + name]
        offset = clone(f"MCH-{prop}-{name}", name, control.parent)
        control.parent = offset

    root = edit[FK + "root"]
    for limb in LIMBS:
        first, second, last = limb.joints
        a, b, c = (bones[name].head_local for name in limb.joints)
        pole = clone(limb.pole, second, root)
        pole.translate(pole_position(limb, a, b, c) - b)
        target = clone(limb.target, last, root)
        if limb.kind == "Leg" and "ball_" + limb.side in names:
            target = clone(limb.roll, "ball_" + limb.side, target)
        clone(MATCH + last, last, target)

        # Construct an actual two-segment chain. Imported DNA markers need not
        # point at their children. The local X axis faces the pole at rest.
        normal = (pole.head - a).cross(c - a).normalized()
        parent = edit[FK + first].parent
        for name, head, tail in ((first, a, b), (second, b, c)):
            segment = edit.new(SOLVER + name)
            segment.head, segment.tail = head, tail
            segment.align_roll(normal)
            segment.use_deform = False
            segment.parent = parent
            segment.use_connect = name == second
            clone(MATCH + name, name, segment)
            parent = segment


def _copy(owner, rig, name, kind="COPY_ROTATION"):
    constraint = owner.constraints.new(kind)
    constraint.target = rig
    constraint.subtarget = name
    constraint.target_space = constraint.owner_space = "POSE"
    return constraint


def _drive(owner, path, rig, prop, expression=None, index=-1):
    driver = owner.driver_add(path, index).driver
    variable = driver.variables.new()
    variable.name = "value"
    variable.type = "SINGLE_PROP"
    variable.targets[0].id = rig
    variable.targets[0].data_path = f'["{prop}"]'
    if expression:
        driver.expression = expression
    else:
        driver.type = "AVERAGE"
    return driver


def _finger_offsets(bones):
    for side in ("l", "r"):
        landmarks = [part + "_" + side for part in ("hand", "index_01", "middle_01", "pinky_01")]
        if not all(name in bones for name in landmarks):
            continue
        wrist, index, middle, pinky = (bones[name].head_local for name in landmarks)
        across = (index - pinky).normalized()
        palm = (middle - wrist).cross(across).normalized() * (1 if side == "l" else -1)
        for digit, fan in zip(DIGITS, (0, .27, .06, -.13, -.32)):
            for part in range(1, 4):
                name = f"{digit}_{part:02}_{side}"
                if name not in bones or not bones[name].parent:
                    continue
                bone = bones[name]
                child = bones.get(f"{digit}_{part + 1:02}_{side}")
                direction = (child.head_local - bone.head_local if child else
                             bone.head_local - bone.parent.head_local).normalized()
                local = bone.matrix_local.to_quaternion().inverted()
                if part == 1 and fan:
                    yield name, "spread", local @ direction.cross(across).normalized(), fan
                thumb = digit == "thumb"
                toward = pinky - bone.head_local if thumb else palm
                angle = (.52, .58, .52) if thumb else (1.03, 1.30, .82)
                yield name, "grip", local @ direction.cross(toward).normalized(), angle[part - 1]


def _hands(body, rig):
    for name, prop, axis, amount in _finger_offsets(body.data.bones):
        key = prop + "_" + name[-1]
        if key not in rig:
            rig[key] = 0.
            rig.id_properties_ui(key).update(min=-.3 if prop == "grip" else -1., max=1.)
        offset = rig.pose.bones[f"MCH-{prop}-{name}"]
        offset.rotation_mode = "AXIS_ANGLE"
        offset.rotation_axis_angle = (0., *axis)
        _drive(offset, "rotation_axis_angle", rig, key, f"value * {amount}", 0)


def _solve(rig, limb):
    bones = rig.pose.bones
    rig[limb.blend] = 0.0
    rig.id_properties_ui(limb.blend).update(min=0., max=1., description="0 = FK, 1 = IK")
    ik = bones[SOLVER + limb.joints[1]].constraints.new("IK")
    ik.target = ik.pole_target = rig
    ik.subtarget = MATCH + limb.joints[2]
    ik.pole_subtarget = limb.pole
    ik.chain_count = 2
    ik.use_stretch = False
    ik.iterations = 128
    for name in limb.joints:
        result = bones[OUTPUT + name]
        _copy(result, rig, FK + name)
        blend = _copy(result, rig, MATCH + name)
        _drive(blend, "influence", rig, limb.blend)
        _drive(bones[FK + name].bone, "hide", rig, limb.blend, "value >= 1")
    handles = [limb.target, limb.pole]
    if limb.kind == "Leg" and limb.roll in bones:
        handles.append(limb.roll)
    for name in handles:
        _drive(bones[name].bone, "hide", rig, limb.blend, "value <= 0")


def _widgets(rig, names):
    bones = rig.pose.bones
    unit = (bones[FK + "head"].head - bones[FK + "root"].head).length
    for group in (*GROUPS, "Mechanism"):
        rig.data.collections.new(group)
    for bone in bones:
        for group in list(bone.bone.collections):
            group.unassign(bone.bone)
        if bone.name.startswith("MCH-"):
            rig.data.collections["Mechanism"].assign(bone.bone)
            bone.bone.hide_select = True
    rig.data.collections["Mechanism"].is_visible = False
    rig.data.collections["Toes"].is_visible = False
    for name in names:
        bone = bones[FK + name]
        if name == "root":
            style(bone, "root", .22 * unit, "Torso")
        elif name == "pelvis":
            style(bone, "hips", .15 * unit, "Torso", aspect=(1, .75, 1))
        elif name in TORSO:
            radius = .07 if name.startswith("neck") else .115
            style(bone, "ring", radius * unit, "Torso", aspect=(1, .83, 1))
        elif name.startswith("clavicle"):
            delta = bones[FK + "upperarm_" + name[-1]].head - bone.head
            style(bone, "ring", unit * .05, "Torso", normal=delta, offset=delta * .62)
        elif name not in LIMB_JOINTS:
            toes = name.split("_")[0] in TOES or name.startswith("ball_")
            joint = rig.parent.data.bones[name]
            direction = joint.head_local - joint.parent.head_local if joint.parent else bone.vector
            if bone.children and not name.startswith("ball_"):
                direction = bone.children[0].head - bone.head
            radius = .032 if name.startswith("ball_") else .009
            style(bone, "ring", radius * unit, "Toes" if toes else "Fingers",
                  normal=direction, offset=direction * .35)
    for limb in LIMBS:
        first, second, last = limb.joints
        group = limb.kind + "s"
        arm = limb.kind == "Arm"
        for name, child, size in ((first, second, .057), (second, last, .044)):
            bone = bones[FK + name]
            delta = bones[FK + child].head - bone.head
            style(bone, "ring", size * unit * (1 if arm else 1.45), group + " FK",
                  normal=delta, offset=delta * .38)
        style(bones[FK + last], "ring", .045 * unit, group + " FK",
              normal=bones[FK + last].head - bones[FK + second].head)
        style(bones[limb.target], "target", .047 * unit, group + " IK",
              aspect=(1, 1.22 if arm else 1.65, .7))
        style(bones[limb.pole], "pole", .031 * unit, group + " IK")
        if limb.roll in bones and not arm:
            style(bones[limb.roll], "ring", .048 * unit, group + " IK", normal=Vector((1, 0, 0)))


def links(body, rig):
    for bone in body.pose.bones:
        constraint = bone.constraints.get(LINK)
        if constraint and constraint.type == "COPY_TRANSFORMS" and constraint.target == rig:
            yield bone, constraint


def discard(instance, rig):
    """Remove only our own bindings and unshared generated data."""
    utilities.switch_to_object_mode()
    for bone, constraint in list(links(instance.body_rig, rig)):
        bone.constraints.remove(constraint)
    if instance.control_rig == rig:
        instance.control_rig = None
    data = rig.data
    bpy.data.objects.remove(rig, do_unlink=True)
    if not data.users:
        bpy.data.armatures.remove(data)


def _visible_collection(layer, body, *, root=False):
    # The synthetic Scene Collection can report is_visible=False even when
    # its children are visible and selectable (Blender 5.3).
    if not root and (not layer.is_visible or layer.collection.hide_select):
        return None
    if layer.collection in body.users_collection and not layer.collection.library:
        return layer.collection
    for child in layer.children:
        collection = _visible_collection(child, body)
        if collection:
            return collection
    return None


def build(context, instance):
    body = instance.body_rig
    if instance.control_rig:
        raise ValueError("A control rig is already assigned")
    validate(body)
    context.view_layer.update()
    if body.name not in context.view_layer.objects:
        names = ", ".join(c.name for c in body.users_collection)
        raise ValueError(f'Include "{names or body.name}" in view layer "{context.view_layer.name}" first')
    # Only the new controller has to be selectable. Respect selection locks
    # and hidden collections on the source without changing the Outliner.
    collection = _visible_collection(context.view_layer.layer_collection, body, root=True) or context.scene.collection
    if body.data.pose_position != "POSE":
        raise ValueError("Set the body armature to Pose Position before building controls")
    names = controls(body)
    previous = context.active_object
    previous_mode = context.mode
    selected = list(context.selected_objects)
    utilities.switch_to_object_mode()
    context.view_layer.update()
    original = {name: body.pose.bones[name].matrix.copy() for name in names}
    name = instance.name + "_control_rig"
    rig = bpy.data.objects.new(name, bpy.data.armatures.new(name))
    try:
        rig[TAG] = 1
        rig.parent = body
        rig.show_in_front = True
        rig.data.relation_line_position = "HEAD"
        rig.lock_location = rig.lock_rotation = rig.lock_scale = (True,) * 3
        collection.objects.link(rig)
        if not utilities.select_only(rig) or context.active_object != rig:
            raise ValueError("Cannot select the new control rig in this view")
        bpy.ops.object.mode_set(mode="EDIT")
        _skeleton(body, rig, names)
        bpy.ops.object.mode_set(mode="POSE")
        _widgets(rig, names)
        _hands(body, rig)
        for limb in LIMBS:
            _solve(rig, limb)
        # Seed FK from the evaluated pose before attaching any body constraints.
        for name in names:
            bone = rig.pose.bones[FK + name]
            parent = bone.parent
            while parent and parent.name.startswith(("MCH-grip-", "MCH-spread-")):
                parent = parent.parent
            kwargs = {}
            if parent:
                kwargs = dict(parent_matrix=original[parent.name.split("-")[-1]],
                              parent_matrix_local=parent.bone.matrix_local)
            bone.matrix_basis = bone.bone.convert_local_to_pose(
                original[name], bone.bone.matrix_local, invert=True, **kwargs)
        from . import mechanics
        mechanics.upgrade(context, rig)
        for name in names:
            constraint = _copy(body.pose.bones[name], rig, output(name), "COPY_TRANSFORMS")
            constraint.name = LINK
        instance.control_rig = rig
        context.view_layer.update()
        return rig
    except Exception:
        discard(instance, rig)
        for obj in selected:
            obj.select_set(True)
        context.view_layer.objects.active = previous
        if previous_mode == "POSE":
            bpy.ops.object.mode_set(mode="POSE")
        raise
