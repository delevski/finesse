# Source of the finesse Blender assets. Every model, pose and light is code, so
# the renders are reproducible and an agent can edit them like any other file.
#
#   blender --background --python blender/scenes.py -- vault-lock
#   blender --background --python blender/scenes.py -- all
#   blender --background --python blender/scenes.py -- parcel-box --preview
#
# Rendered scenes  -> docs/assets/blender/<name>.webp (one transparent sprite atlas)
# Realtime scene   -> docs/assets/blender/agent-bot.glb (three baked clips) + poster
# --preview writes a few low-sample frames to the --out folder instead.
import argparse
import math
import pathlib
import sys
import tempfile

import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "docs/assets/blender"
FRAME = 420  # px per atlas cell: 210 css px at 2x
SAMPLES = 96

# The gallery palette, in one place. Baked pixels cannot read CSS tokens, so a
# project with a different brand edits these and renders again.
TEAL = "#14b8a6"
AMBER = "#f5b453"
ROSE = "#fb7185"
GREEN = "#34d399"
IVORY = "#e9e6df"
INK = "#1b232e"
KRAFT = "#c99a66"


# ---------------------------------------------------------------- easing

def clamp01(x):
    return max(0.0, min(1.0, x))


def seg(t, a, b):
    """Progress of t inside [a, b], clamped."""
    return clamp01((t - a) / (b - a))


def smooth(x):
    return x * x * (3 - 2 * x)


def spring(x, bounces=1.6, damp=5.0):
    """0 -> 1 with overshoot; lands exactly on 1."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    ring = math.exp(-damp * x) * math.cos(bounces * 2 * math.pi * x)
    return 1 - ring * (1 - x)


def mix(a, b, x):
    return a + (b - a) * x


# ---------------------------------------------------------------- modelling helpers

def linear(hex_color):
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb] + [1.0]


def material(name, color, rough=0.4, metal=0.0, coat=0.0, glow=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value = linear(color)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    p.inputs["Coat Weight"].default_value = coat
    p.inputs["Coat Roughness"].default_value = 0.08
    if glow:
        p.inputs["Emission Color"].default_value = linear(color)
        p.inputs["Emission Strength"].default_value = glow
    return m


def set_glow(mat, color_a, color_b, x, strength):
    p = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    c = [mix(a, b, x) for a, b in zip(linear(color_a), linear(color_b))]
    p.inputs["Base Color"].default_value = c
    p.inputs["Emission Color"].default_value = c
    p.inputs["Emission Strength"].default_value = strength


def empty(name, parent=None, loc=(0, 0, 0)):
    o = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(o)
    o.parent = parent
    o.location = loc
    return o


def finish(o, name, mat, parent, loc, rot=(0, 0, 0)):
    o.name = name
    o.parent = parent
    o.location = loc
    o.rotation_euler = rot
    o.data.materials.clear()
    o.data.materials.append(mat)
    for poly in getattr(o.data, "polygons", []):
        poly.use_smooth = True
    return o


def bevel(o, width, segments):
    b = o.modifiers.new("bevel", "BEVEL")
    b.width = width
    b.segments = segments
    b.limit_method = "ANGLE"
    n = o.modifiers.new("normals", "WEIGHTED_NORMAL")
    n.keep_sharp = True


def box(name, size, mat, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), r=0.05, segments=5):
    bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.object
    o.data.transform(Matrix.Diagonal((*size, 1)))
    bevel(o, r, segments)
    return finish(o, name, mat, parent, loc, rot)


def disc(name, radius, depth, mat, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), r=0.02, verts=96, segments=4):
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=depth, vertices=verts)
    o = bpy.context.object
    bevel(o, r, segments)
    return finish(o, name, mat, parent, loc, rot)


def torus(name, major, minor, mat, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), seg_major=96, seg_minor=24):
    bpy.ops.mesh.primitive_torus_add(major_radius=major, minor_radius=minor,
                                     major_segments=seg_major, minor_segments=seg_minor)
    return finish(bpy.context.object, name, mat, parent, loc, rot)


def ball(name, radius, mat, parent=None, loc=(0, 0, 0), scale=(1, 1, 1), segments=48):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=radius, segments=segments, ring_count=segments // 2)
    o = finish(bpy.context.object, name, mat, parent, loc)
    o.scale = scale
    return o


def tube(name, points, radius, mat, parent=None, loc=(0, 0, 0), flat=1.0, resolution=8):
    """A smooth pipe through points; flat < 1 squashes the profile sideways."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    if flat == 1.0:
        curve.bevel_depth = radius
        curve.bevel_resolution = resolution
    else:
        bpy.ops.curve.primitive_bezier_circle_add(radius=radius)
        profile = bpy.context.object
        profile.scale = (1, flat, 1)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        profile.hide_render = True
        curve.bevel_mode = "OBJECT"
        curve.bevel_object = profile
    curve.use_fill_caps = True
    s = curve.splines.new("POLY")
    s.points.add(len(points) - 1)
    for p, co in zip(s.points, points):
        p.co = (*co, 1)
    s.use_smooth = True
    o = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(o)
    curve.materials.append(mat)
    o.parent = parent
    o.location = loc
    return o


# ---------------------------------------------------------------- studio

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def softbox(loc, target, size, power, color="#ffffff"):
    light = bpy.data.lights.new("softbox", "AREA")
    light.shape = "RECTANGLE"
    light.size, light.size_y = size
    light.energy = power
    light.color = linear(color)[:3]
    o = bpy.data.objects.new("softbox", light)
    bpy.context.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


def studio(cam_loc, target, lens=70):
    scene = bpy.context.scene
    world = bpy.data.worlds.new("studio")
    scene.world = world
    world.use_nodes = True
    # A vertical gradient instead of flat grey: metal needs something to reflect.
    nt = world.node_tree
    nt.nodes.clear()
    coord = nt.nodes.new("ShaderNodeTexCoord")
    split = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[0].color = (0.03, 0.04, 0.05, 1)
    ramp.color_ramp.elements[1].position = 0.95
    ramp.color_ramp.elements[1].color = (0.75, 0.82, 0.9, 1)
    remap = nt.nodes.new("ShaderNodeMapRange")
    remap.inputs["From Min"].default_value = -1
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.85
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(coord.outputs["Generated"], split.inputs[0])
    nt.links.new(split.outputs["Z"], remap.inputs["Value"])
    nt.links.new(remap.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs[0], out.inputs["Surface"])

    softbox((-3.2, -3.6, 4.6), target, (2.6, 2.6), 330, "#fff4e6")  # key
    softbox((4.2, -1.8, 1.8), target, (1.2, 3.4), 120, "#dff6ff")   # fill strip
    softbox((1.6, 4.2, 3.6), target, (3.2, 1.4), 300, "#c9fff4")    # teal rim

    cam = bpy.data.cameras.new("cam")
    cam.lens = lens
    o = bpy.data.objects.new("cam", cam)
    bpy.context.collection.objects.link(o)
    o.location = cam_loc
    o.rotation_euler = (Vector(target) - Vector(cam_loc)).to_track_quat("-Z", "Y").to_euler()
    scene.camera = o


def render_settings(size, samples):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
        try:
            prefs.compute_device_type = backend
        except TypeError:
            continue
        prefs.get_devices()
        gpus = [d for d in prefs.devices if d.type == backend]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == backend
            scene.cycles.device = "GPU"
            break
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.seed = 7  # fixed noise: a moving grain reads as flicker when scrubbed
    scene.render.use_persistent_data = True
    scene.render.film_transparent = True
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Khronos PBR Neutral"  # keeps brand colors true


# ---------------------------------------------------------------- scenes
# Each builder returns (frame_count, columns, pose) where pose(i) sets the scene
# for frame i. No keyframes: a pose is a pure function of its frame.

def vault_lock():
    shell = material("shell", TEAL, rough=0.28, coat=0.7)
    steel = material("steel", "#e3e8ec", rough=0.27, metal=1.0)
    dark = material("dark", INK, rough=0.35, coat=0.4)
    led = material("led", ROSE, glow=3.0)

    root = empty("root")
    box("body", (1.7, 0.78, 1.36), shell, root, (0, 0, -0.42), r=0.24, segments=10)
    disc("plate", 0.47, 0.1, steel, root, (0, -0.4, -0.42), (math.pi / 2, 0, 0), r=0.035)
    torus("led", 0.52, 0.03, led, root, (0, -0.405, -0.42), (math.pi / 2, 0, 0))
    dial = empty("dial", root, (0, -0.45, -0.42))
    disc("dial-face", 0.34, 0.1, dark, dial, rot=(math.pi / 2, 0, 0), r=0.04)
    box("slot", (0.1, 0.05, 0.4), steel, dial, (0, -0.05, 0), r=0.024)

    shackle = empty("shackle", root, (-0.5, 0, 0.2))
    arch = [(0, 0, -0.32), (0, 0, 0.3)]
    arch += [(0.5 - 0.5 * math.cos(a), 0, 0.3 + 0.5 * math.sin(a)) for a in np.linspace(0.05, math.pi - 0.05, 40)]
    arch += [(1.0, 0, 0.3), (1.0, 0, 0.02)]
    tube("arch", arch, 0.125, steel, shackle, resolution=12)
    for x in (-0.5, 0.5):
        torus("collar", 0.15, 0.04, dark, root, (x, 0, 0.26))

    studio((0, -7.6, 1.5), (0, 0, 0.02), lens=78)

    def pose(i):
        t = i / 39
        dial.rotation_euler = (0, -math.pi / 2 * spring(seg(t, 0.0, 0.42), 1.1, 5), 0)
        lift = spring(seg(t, 0.3, 0.66), 1.4, 4.5)
        shackle.location.z = 0.2 + 0.36 * lift
        shackle.rotation_euler = (0, 0, math.radians(-58) * spring(seg(t, 0.5, 1.0), 1.3, 4.5))
        set_glow(led, ROSE, GREEN, smooth(seg(t, 0.28, 0.46)), 3.0)
        # The body answers the shackle: a dip before the pop, then it settles.
        dip = math.sin(math.pi * seg(t, 0.2, 0.42))
        root.location.z = -0.06 * dip
        root.rotation_euler = (0, 0, math.radians(mix(-20, 16, smooth(seg(t, 0.05, 0.95)))))

    return 40, 8, pose


def turntable():
    shell = material("shell", IVORY, rough=0.38, coat=0.35)
    pad = material("pad", INK, rough=0.72)
    steel = material("steel", "#cfd6db", rough=0.2, metal=1.0)
    accent = material("accent", TEAL, rough=0.25, metal=0.55, coat=0.6)

    root = empty("root")
    band = [(1.02 * math.cos(a), 0, 0.2 + 1.12 * math.sin(a)) for a in np.linspace(0.12, math.pi - 0.12, 64)]
    tube("band", band, 0.17, shell, root, flat=0.42)
    inner = [(0.93 * math.cos(a), 0, 0.2 + 1.02 * math.sin(a)) for a in np.linspace(0.75, math.pi - 0.75, 48)]
    tube("cushion", inner, 0.15, pad, root, flat=0.6)

    for side in (-1, 1):
        arm = [(side * x, 0, z) for x, z in ((1.01, 0.42), (1.04, 0.2), (1.08, 0.0), (1.1, -0.2))]
        tube("arm", arm, 0.05, steel, root)
        cup = empty("cup", root, (side * 0.98, 0, -0.42))
        cup.rotation_euler = (0, side * math.radians(4), 0)
        turn = (0, math.pi / 2, 0)
        disc("housing", 0.56, 0.3, shell, cup, (side * 0.1, 0, 0), turn, r=0.12, segments=10)
        torus("ring", 0.4, 0.028, accent, cup, (side * 0.25, 0, 0), turn)
        disc("cap", 0.36, 0.06, accent, cup, (side * 0.245, 0, 0), turn, r=0.025)
        disc("dot", 0.1, 0.04, steel, cup, (side * 0.285, 0, 0), turn, r=0.015)
        o = torus("ear", 0.4, 0.17, pad, cup, (side * -0.13, 0, 0), turn)
        o.scale = (1, 1, 0.8)

    studio((0, -8.0, 1.7), (0, 0, 0.14), lens=72)

    def pose(i):
        root.rotation_euler = (0, 0, math.radians(28) + i / 48 * 2 * math.pi)

    return 48, 8, pose


def parcel_box():
    kraft = material("kraft", KRAFT, rough=0.82)
    inside = material("inside", "#a87a4b", rough=0.9)
    tape = material("tape", TEAL, rough=0.35, coat=0.3)
    rose = material("rose", ROSE, rough=0.22, coat=0.8)
    amber = material("amber", AMBER, rough=0.25, coat=0.6)
    teal = material("teal", TEAL, rough=0.22, coat=0.8)

    root = empty("root", loc=(0, 0, -0.62))
    w, h, th = 1.5, 1.0, 0.045
    box("floor", (w, w, th), inside, root, (0, 0, -h / 2), r=0.01, segments=2)
    for k in range(4):
        side = empty("side", root)
        side.rotation_euler = (0, 0, k * math.pi / 2)
        box("wall", (w, th, h), kraft, side, (0, -w / 2 + th / 2, 0), r=0.012, segments=3)
        if k % 2 == 0:
            box("strip", (0.24, 0.012, 0.3), tape, side, (0, -w / 2 - 0.004, h / 2 - 0.15), r=0.004, segments=2)

    flaps = []
    for k in range(4):
        side = empty("side", root)
        side.rotation_euler = (0, 0, k * math.pi / 2)
        major = k % 2 == 0
        hinge = empty("hinge", side, (0, -w / 2 + th / 2, h / 2 + (0.05 if major else 0.012)))
        depth = w / 2 - 0.03
        box("flap", (w - 0.03, depth, th * 0.8), kraft, hinge, (0, depth / 2, 0), r=0.012, segments=3)
        if major:
            box("flap-tape", (0.24, depth, 0.012), tape, hinge, (0, depth / 2, th * 0.4 + 0.004), r=0.004, segments=2)
        flaps.append((hinge, major))

    # (object, resting place above the box, launch time, spin)
    items = [
        (ball("ball", 0.3, rose, root), (-0.46, -0.1, 1.24), 0.30, 0.0),
        (torus("donut", 0.24, 0.105, teal, root), (0.46, 0.0, 1.32), 0.38, -0.95),
        (box("cube", (0.42, 0.42, 0.42), amber, root, r=0.1, segments=8), (0.0, 0.1, 1.84), 0.46, 0.8),
    ]

    studio((3.6, -7.4, 4.6), (0, 0, 0.2), lens=78)

    def pose(i):
        t = i / 39
        for hinge, major in flaps:
            x = spring(seg(t, 0.06 if major else 0.17, 0.56 if major else 0.68), 1.5, 4.5)
            hinge.rotation_euler = (math.radians(216 if major else 208) * x, 0, 0)
        for o, (x, y, z), start, spin in items:
            k = spring(seg(t, start, min(1.0, start + 0.54)), 1.2, 4.2)
            o.location = (x * k, y * k, mix(-0.12, z, k))
            o.scale = [mix(0.55, 1.0, clamp01(k))] * 3
            o.rotation_euler = (spin * k * 0.9, spin * k * 0.5, spin * k * 1.4)
        # Squash before the lid bursts, stretch as it goes.
        squash = math.sin(math.pi * seg(t, 0.0, 0.16)) * 0.09 - math.sin(math.pi * seg(t, 0.16, 0.4)) * 0.06
        root.scale = (1 + squash * 0.5, 1 + squash * 0.5, 1 - squash)

    return 40, 8, pose


# ---------------------------------------------------------------- realtime bot

def agent_bot():
    """Low-poly enough for a phone, three clips baked per frame at 24 fps.

    The material called "accent" is the hook: the component repaints it with the
    project's --primary token at runtime, which a render can never do.
    """
    shell = material("shell", "#eceae4", rough=0.35)
    dark = material("visor", "#0f151c", rough=0.12)
    accent = material("accent", TEAL, rough=0.4, glow=1.0)
    joint = material("joint", "#4a5666", rough=0.45, metal=0.6)

    root = empty("Root")
    body = empty("Body", root, (0, 0, -0.62))
    ball("Torso", 0.46, shell, body, scale=(1, 0.84, 1.02), segments=32)
    torus("Belt", 0.40, 0.03, accent, body, (0, 0, -0.16), seg_major=48, seg_minor=8).scale = (1.08, 0.92, 1)
    disc("Core", 0.11, 0.05, accent, body, (0, -0.375, 0.08), (math.radians(86), 0, 0), r=0.02, verts=32, segments=2)
    disc("Neck", 0.13, 0.2, joint, body, (0, 0, 0.5), r=0.02, verts=24, segments=2)

    head = empty("Head", root, (0, 0, 0.0))
    box("Skull", (1.24, 0.92, 0.92), shell, head, (0, 0, 0.36), r=0.3, segments=6)
    box("Visor", (0.98, 0.14, 0.6), dark, head, (0, -0.43, 0.36), r=0.069, segments=4)
    for side in (-1, 1):
        disc("Ear", 0.17, 0.12, accent, head, (side * 0.64, 0, 0.36), (0, math.pi / 2, 0), r=0.04, verts=32, segments=3)
    antenna = empty("Antenna", head, (0, 0, 0.8))
    disc("Stem", 0.025, 0.26, joint, antenna, (0, 0, 0.12), r=0.005, verts=12, segments=1)
    ball("Tip", 0.08, accent, antenna, (0, 0, 0.29), segments=20)

    face = empty("Face", head, (0, -0.515, 0.38))
    eyes, smiles = [], []
    for side in (-1, 1):
        eyes.append(ball("Eye", 0.1, accent, face, (side * 0.23, 0, 0), segments=20))
        pts = [(0.12 * math.cos(a), 0, 0.11 * math.sin(a) - 0.04) for a in np.linspace(0.1, math.pi - 0.1, 14)]
        smile = tube("Smile", pts, 0.032, accent, face, (side * 0.23, -0.01, 0), resolution=2)
        smiles.append(smile)

    arms = []
    for side in (-1, 1):
        arm = empty("Arm" + ("R" if side < 0 else "L"), body, (side * 0.47, 0, 0.16))
        ball("Shoulder", 0.1, joint, arm, segments=16)
        ball("Hand", 0.13, shell, arm, (side * 0.1, -0.02, -0.38), scale=(0.95, 0.9, 1.75), segments=20)
        arms.append((arm, side))

    # glTF stores meshes, so curves and modifiers are applied here once.
    bpy.ops.object.select_all(action="DESELECT")
    for o in list(bpy.data.objects):
        if o.type in {"MESH", "CURVE"}:
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
    bpy.ops.object.convert(target="MESH")

    animated = [root, body, head, antenna, face, *eyes, *smiles, *(a for a, _ in arms)]
    tau = 2 * math.pi

    def rest():
        root.location, root.rotation_euler = (0, 0, 0), (0, 0, 0)
        body.rotation_euler = head.rotation_euler = antenna.rotation_euler = (0, 0, 0)
        head.location = (0, 0, 0)
        face.location = (0, -0.515, 0.38)
        for o in eyes:
            o.scale = (1, 0.35, 1.25)
        for o in smiles:
            o.scale = (0.001, 0.001, 0.001)
        for arm, side in arms:
            arm.rotation_euler = (0, side * -0.16, 0)

    def idle(t):  # 3 s loop
        bob = math.sin(tau * t)
        root.location.z = 0.05 * bob
        head.location.z = 0.018 * math.sin(tau * t - 0.7)
        head.rotation_euler = (0, 0.03 * math.sin(tau * t), 0)
        antenna.rotation_euler = (0, 0.12 * math.sin(tau * t - 1.2), 0)
        for arm, side in arms:
            arm.rotation_euler = (0, side * (-0.2 - 0.07 * math.sin(tau * t - 0.9)), 0)
        blink = max(math.sin(math.pi * seg(t, a, a + 0.05)) for a in (0.42, 0.52))
        for o in eyes:
            o.scale = (1, 0.35, 1.25 * (1 - 0.92 * blink))

    def thinking(t):  # 2.5 s loop
        sway = math.sin(tau * t)
        root.location.z = 0.035 * math.sin(2 * tau * t)
        head.rotation_euler = (math.radians(-9), math.radians(9) + 0.05 * sway, 0.16 * sway)
        antenna.rotation_euler = (0.3 * math.cos(2 * tau * t), 0.3 * math.sin(2 * tau * t), 0)
        face.location = (0.09 * sway, -0.515, 0.47)
        for k, o in enumerate(eyes):
            o.scale = (0.85, 0.35, 0.8 + 0.3 * math.sin(2 * tau * t + k * math.pi))
        right, left = arms[0][0], arms[1][0]
        right.rotation_euler = (math.radians(-118), 0.5, math.radians(26) + 0.06 * sway)
        left.rotation_euler = (math.radians(-28), -0.3, 0)

    def done(t):  # 2 s, plays once and holds
        crouch = math.sin(math.pi * seg(t, 0.0, 0.16))
        jump = math.sin(math.pi * seg(t, 0.14, 0.5))
        root.location.z = -0.09 * crouch + 0.34 * jump
        root.rotation_euler = (0, 0, tau * smooth(seg(t, 0.14, 0.5)))
        land = seg(t, 0.5, 0.85)
        head.location.z = -0.07 * math.sin(tau * land) * (1 - land)
        antenna.rotation_euler = (0, 0.6 * math.sin(3 * tau * seg(t, 0.45, 1.0)) * (1 - seg(t, 0.45, 1.0)), 0)
        happy = spring(seg(t, 0.12, 0.4), 1.2, 5)
        for o in eyes:
            k = 1 - clamp01(happy * 1.4)
            o.scale = (max(k, 0.001), max(0.35 * k, 0.001), max(1.25 * k, 0.001))
        for o in smiles:
            o.scale = [max(happy, 0.001)] * 3
        up = spring(seg(t, 0.14, 0.46), 1.2, 5)
        wave = 0.32 * math.sin(3 * tau * seg(t, 0.5, 1.0)) * (1 - seg(t, 0.5, 1.0))
        for arm, side in arms:
            arm.rotation_euler = (0, side * mix(-0.16, -2.45, up) + wave, 0)

    scene = bpy.context.scene
    scene.render.fps = 24
    clips = [("idle", idle, 72), ("thinking", thinking, 60), ("done", done, 48)]

    def bake():
        for name, pose, frames in clips:
            for o in animated:
                o.animation_data_create().action = bpy.data.actions.new(f"{name}-{o.name}")
            for f in range(frames + 1):
                rest()
                pose(f / frames)
                for o in animated:
                    for path in ("location", "rotation_euler", "scale"):
                        o.keyframe_insert(path, frame=f)
            for o in animated:
                action, slot = o.animation_data.action, o.animation_data.action_slot
                track = o.animation_data.nla_tracks.new()
                track.name = name
                strip = track.strips.new(name, 0, action)
                strip.action_slot = slot
                track.mute = True
                o.animation_data.action = None
        rest()

    return clips, rest, bake


def export_bot():
    _, rest, bake = agent_bot()
    # The poster holds the spot while the GLB loads, so its camera matches the
    # component: 26 degree field of view from 6.8 units away.
    studio((0, -6.8, 0.5), (0, 0, 0.1), lens=78)
    render_settings(512, SAMPLES)
    rest()
    with tempfile.TemporaryDirectory() as tmp:
        poster = pathlib.Path(tmp) / "poster.png"
        shoot(poster)
        pack([poster], 1, OUT / "agent-bot.webp", size=512)
    bake()
    bpy.ops.export_scene.gltf(
        filepath=str(OUT / "agent-bot.glb"),
        export_format="GLB",
        export_animation_mode="NLA_TRACKS",
        export_optimize_animation_size=True,
        export_force_sampling=True,
        export_yup=True,
        export_texcoords=False,
        export_apply=True,
    )


# ---------------------------------------------------------------- output

SCENES = {"vault-lock": vault_lock, "turntable": turntable, "parcel-box": parcel_box}


def shoot(path):
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def pack(frames, cols, target, size=FRAME):
    """One atlas instead of N requests: scrubbing never waits for the network."""
    rows = math.ceil(len(frames) / cols)
    sheet = np.zeros((rows * size, cols * size, 4), dtype=np.float32)
    buf = np.empty(size * size * 4, dtype=np.float32)
    for i, f in enumerate(frames):
        img = bpy.data.images.load(str(f))
        img.pixels.foreach_get(buf)
        r, c = divmod(i, cols)
        y = (rows - 1 - r) * size  # Blender stores rows bottom-up
        sheet[y:y + size, c * size:(c + 1) * size] = buf.reshape(size, size, 4)
        bpy.data.images.remove(img)
    atlas = bpy.data.images.new("atlas", cols * size, rows * size, alpha=True)
    atlas.pixels.foreach_set(sheet.ravel())
    atlas.file_format = "WEBP"
    atlas.save(filepath=str(target), quality=82)
    print(f"{target.name}: {len(frames)} frames, {cols}x{rows}, {target.stat().st_size // 1024} KB")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("scene", choices=[*SCENES, "agent-bot", "all"])
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--out", type=pathlib.Path, default=pathlib.Path(tempfile.gettempdir()))
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    OUT.mkdir(parents=True, exist_ok=True)

    for name in [*SCENES, "agent-bot"] if args.scene == "all" else [args.scene]:
        reset()
        if name == "agent-bot":
            if not args.preview:
                export_bot()
                continue
            clips, rest, _ = agent_bot()
            studio((1.6, -7.4, 1.4), (0, 0, 0.0), lens=62)
            render_settings(300, 24)
            for clip, pose, _ in clips:
                for t in (0.0, 0.35, 0.75):
                    rest()
                    pose(t)
                    shoot(args.out / f"{name}-{clip}-{int(t * 100):02}.png")
            continue
        count, cols, pose = SCENES[name]()
        if args.preview:
            render_settings(300, 24)
            for i in range(0, count, 6):
                pose(i)
                shoot(args.out / f"{name}-{i:02}.png")
            continue
        render_settings(FRAME, SAMPLES)
        with tempfile.TemporaryDirectory() as tmp:
            frames = []
            for i in range(count):
                pose(i)
                frames.append(pathlib.Path(tmp) / f"{i:03}.png")
                shoot(frames[-1])
            pack(frames, cols, OUT / f"{name}.webp")


main()
