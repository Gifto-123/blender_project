"""
Roblox-style (R6) CHARACTER KIT  -  Blender 4.0+
=================================================
Paste into Blender's Text Editor and press Run Script.

* Two genders (male / female), four age groups (child / adult / middle / old)
* Swappable: facial expression, head type, hair, cap, extras (glasses, beard...)
* Every character wears the same outfit style: ONE flat outfit colour
  (only the colour changes), skin-coloured hands, optional yellow trim.
  The cap is the only part with its own colours.

Scale: 1 Blender unit = 1 Roblox stud. Characters stand on Z=0, face -Y
(Front view, numpad 1, sees the face).

HOW TO USE IN A FUTURE VIDEO
----------------------------
1. Build:   build_character(name="Sam", gender="male", age="adult",
                            expression="happy", head="round", hair="short",
                            cap="police", outfit="blue")
2. Swap:    swap("Sam", expression="angry")
            swap("Sam", cap="none", hair="afro", hair_color="black")
            swap("Sam", outfit="red", age="old")
3. Options: print_options()  lists every valid value.
Edit the CAST list at the bottom for a ready-made line-up.

Tip: swap BEFORE you animate. Head-part swaps keep the body pose/animation;
age / gender / outfit / skin swaps rebuild the body parts.
"""

import json
import math
import bpy
import bmesh
from mathutils import Vector

KIT_COLLECTION = "RobloxKit"
CLEAR_SCENE = True          # demo block only: wipe the scene before building

# --------------------------------------------------------------------------
# Palettes (names or any "#RRGGBB" hex can be used everywhere)
# --------------------------------------------------------------------------
OUTFIT_COLORS = {
    "blue": "#246BCE", "red": "#C93434", "green": "#2E9E57", "yellow": "#E0B422",
    "orange": "#E07A1F", "purple": "#7C4DBA", "teal": "#1E9C9C", "pink": "#D96A9A",
    "black": "#26262B", "white": "#E6E6EA", "grey": "#7D838C", "brown": "#7A4B2A",
}
SKIN_TONES = {
    "light": "#F3C69F", "fair": "#F6D5B8", "tan": "#D9A577",
    "brown": "#A8703F", "dark": "#6E4326",
}
HAIR_COLORS = {
    "black": "#1E1A18", "brown": "#4B2E1E", "blonde": "#E0B85A", "ginger": "#B5502A",
    "darkgrey": "#6B6662", "grey": "#B9B9BD", "white": "#EDEDEF", "blue": "#2B5FC4",
    "pink": "#E26FA8",
}
CAP_COLORS = dict(OUTFIT_COLORS)

COL_FACE = "#2A1B14"
COL_WHITE = "#F4F4F4"
COL_BLUSH = "#EE9B8C"
COL_VISOR = "#14141C"
COL_TRIM = "#F5CD30"


def _pick(value, table, label):
    if isinstance(value, str) and value.startswith("#"):
        return value
    if value in table:
        return table[value]
    raise ValueError(f"Unknown {label} '{value}'. Options: {', '.join(table)} or '#RRGGBB'")


# --------------------------------------------------------------------------
# Materials (hex colours are sRGB, Blender wants linear)
# --------------------------------------------------------------------------
def _lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_rgba(h):
    h = h.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return (_lin(r), _lin(g), _lin(b), 1.0)


def shade(h, f):
    """Darken (f<1) or lighten (f>1) a hex colour."""
    h = h.lstrip('#')
    rgb = [min(255, max(0, int(int(h[i:i + 2], 16) * f))) for i in (0, 2, 4)]
    return "#%02X%02X%02X" % tuple(rgb)


def get_mat(hex_color, roughness=0.45):
    """One shared material per colour (re-used across all characters)."""
    name = f"RK_{hex_color.lstrip('#').upper()}_{int(roughness * 100)}"
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = hex_to_rgba(hex_color)
    bsdf.inputs["Roughness"].default_value = roughness
    mat.diffuse_color = hex_to_rgba(hex_color)
    return mat


# --------------------------------------------------------------------------
# Object helpers
# --------------------------------------------------------------------------
_CTX = {"coll": None, "name": "", "slot": ""}


def _begin(coll, name, slot):
    _CTX.update(coll=coll, name=name, slot=slot)


def _register(obj, parent, loc, rot=None):
    obj.location = loc
    if rot:
        obj.rotation_euler = rot
    obj["rk_char"] = _CTX["name"]
    obj["rk_slot"] = _CTX["slot"]
    obj.parent = parent            # local coordinates, identity parent inverse
    _CTX["coll"].objects.link(obj)
    return obj


def finish(name, bm, loc, mats, bevel=None, parent=None, rot=None):
    """bmesh -> smooth, bevelled object parented to `parent` (local coords)."""
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for m in mats:
        mesh.materials.append(m)
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    if hasattr(mesh, "use_auto_smooth"):      # exists on 4.0, removed in 4.1
        mesh.use_auto_smooth = True
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    _register(obj, parent, loc, rot)
    if bevel:
        width, segments = bevel
        mod = obj.modifiers.new("Bevel", 'BEVEL')
        mod.width = width
        mod.segments = segments
        mod.limit_method = 'ANGLE'
        mod.angle_limit = math.radians(30)
        wn = obj.modifiers.new("WeightedNormal", 'WEIGHTED_NORMAL')
        wn.keep_sharp = True
        wn.weight = 50
    return obj


def box_bm(size):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size[0]
        v.co.y *= size[1]
        v.co.z *= size[2]
    return bm


def cyl_bm(rx, ry, h, segments=40):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segments,
                          radius1=1.0, radius2=1.0, depth=1.0)
    for v in bm.verts:
        v.co.x *= rx
        v.co.y *= ry
        v.co.z *= h
    return bm


def translate_bm(bm, offset):
    bmesh.ops.translate(bm, vec=Vector(offset), verts=bm.verts)
    return bm


def face_dir(bm, sign):
    """Make every face normal point toward -Y (sign=-1) or +Y (sign=1)."""
    bm.normal_update()
    flip = [f for f in bm.faces if f.normal.y * sign < 0]
    if flip:
        bmesh.ops.reverse_faces(bm, faces=flip)


def mkbox(name, size, loc, mat, bevel=(0.03, 2), parent=None, rot=None):
    return finish(name, box_bm(size), loc, [mat], bevel, parent, rot)


def curve_obj(name, pts3, mat, depth=0.025, cyclic=False, parent=None):
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = depth
    cu.bevel_resolution = 3
    cu.use_fill_caps = True
    cu.materials.append(mat)
    sp = cu.splines.new('POLY')
    sp.points.add(len(pts3) - 1)
    for i, (x, y, z) in enumerate(pts3):
        sp.points[i].co = (x, y, z, 1.0)
    sp.use_cyclic_u = cyclic
    obj = bpy.data.objects.new(name, cu)
    return _register(obj, parent, (0, 0, 0))


# --------------------------------------------------------------------------
# Head definitions (local space: neck pivot at z=0, head spans 0..h)
# --------------------------------------------------------------------------
HEADS = {
    "round":  dict(shape="cyl", rx=0.60, ry=0.60, h=1.00, bevel=(0.18, 5)),
    "ball":   dict(shape="cyl", rx=0.62, ry=0.60, h=1.05, bevel=(0.30, 6)),
    "wide":   dict(shape="cyl", rx=0.70, ry=0.58, h=0.95, bevel=(0.18, 5)),
    "tall":   dict(shape="cyl", rx=0.54, ry=0.54, h=1.25, bevel=(0.16, 5)),
    "square": dict(shape="box", rx=0.58, ry=0.55, h=1.00, bevel=(0.12, 4)),
}


def surf_y(info, x, z):
    """Y of the head's front surface at (x, z) - face parts hug it."""
    if info["shape"] == "box":
        return -info["ry"]
    t = 1.0 - (x / info["rx"]) ** 2
    return -info["ry"] * math.sqrt(max(t, 0.05))


def shape_bm(info, grow, h):
    """A cylinder/box that matches the head footprint, grown by `grow`."""
    rx, ry = info["rx"] + grow, info["ry"] + grow
    if info["shape"] == "box":
        return box_bm((2 * rx, 2 * ry, h))
    return cyl_bm(rx, ry, h)


def _ellipse(cx, cz, rx, rz, n=16):
    return [(cx + rx * math.cos(2 * math.pi * i / n),
             cz + rz * math.sin(2 * math.pi * i / n)) for i in range(n)]


def _line3(info, pts2, out=0.012):
    return [(x, surf_y(info, x, z) - out, z) for x, z in pts2]


def fill_obj(name, info, pts2, mat, out=0.008, parent=None):
    bm = bmesh.new()
    vs = [bm.verts.new((x, surf_y(info, x, z) - out, z)) for x, z in pts2]
    bm.faces.new(vs)
    face_dir(bm, -1)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    mesh.polygons.foreach_set("use_smooth", [False] * len(mesh.polygons))
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    return _register(obj, parent, (0, 0, 0))


# --------------------------------------------------------------------------
# FACE  (expressions are data: eyes + mouth + brows)
# --------------------------------------------------------------------------
def _ts(n):
    return [-1 + 2 * i / (n - 1) for i in range(n)]


def _arc(n):
    return [math.pi * i / (n - 1) for i in range(n)]


def _eye_items(kind, cx, s):
    if kind == "dot":
        return [("fill", _ellipse(cx, 0.60, 0.05 * s, 0.08 * s))]
    if kind == "arc_up":      # happy ^ ^
        return [("line", [(cx + 0.09 * s * t, 0.55 + 0.07 * s * (1 - t * t)) for t in _ts(9)])]
    if kind == "arc_down":    # sleepy / closed
        return [("line", [(cx + 0.09 * s * t, 0.62 - 0.05 * s * (1 - t * t)) for t in _ts(9)])]
    if kind == "flat":
        return [("line", [(cx - 0.09 * s, 0.58), (cx + 0.09 * s, 0.58)])]
    if kind == "wide":
        return [("loop", _ellipse(cx, 0.60, 0.10 * s, 0.10 * s, 14)),
                ("fill", _ellipse(cx, 0.60, 0.04 * s, 0.04 * s, 10))]
    if kind == "cross":
        d = 0.07 * s
        return [("line", [(cx - d, 0.60 + d), (cx + d, 0.60 - d)]),
                ("line", [(cx - d, 0.60 - d), (cx + d, 0.60 + d)])]
    raise ValueError(kind)


def _mouth_items(kind):
    if kind == "smile":
        return [("line", [(0.2 * math.cos(a), 0.45 - 0.10 * math.sin(a)) for a in _arc(13)])]
    if kind == "open_smile":
        return [("fill", [(0.2 * math.cos(a), 0.45 - 0.15 * math.sin(a)) for a in _arc(13)])]
    if kind == "laugh":
        return [("fill", [(0.26 * math.cos(a), 0.45 - 0.20 * math.sin(a)) for a in _arc(13)]),
                ("teeth", [(-0.21, 0.45), (0.21, 0.45), (0.21, 0.39), (-0.21, 0.39)])]
    if kind == "line":
        return [("line", [(-0.15, 0.40), (0.15, 0.40)])]
    if kind == "frown":
        return [("line", [(0.16 * math.cos(a), 0.33 + 0.08 * math.sin(a)) for a in _arc(13)])]
    if kind == "o":
        return [("fill", _ellipse(0, 0.38, 0.06, 0.08, 14))]
    if kind == "smirk":
        return [("line", [(-0.15, 0.40), (-0.05, 0.375), (0.05, 0.385), (0.15, 0.43), (0.2, 0.46)])]
    if kind == "grit":
        return [("fill", [(-0.18, 0.46), (0.18, 0.46), (0.18, 0.34), (-0.18, 0.34)]),
                ("teeth", [(-0.16, 0.44), (0.16, 0.44), (0.16, 0.36), (-0.16, 0.36)]),
                ("line", [(0, 0.44), (0, 0.36)])]
    raise ValueError(kind)


# brow = (inner_dz, outer_dz, lift); a pair of them = (left, right) for asymmetry
BROWS = {
    None: None,
    "flat": (0, 0, 0), "soft": (0.01, 0, 0.02), "angry": (-0.06, 0.04, 0),
    "sad": (0.06, -0.03, 0), "raised": (0.02, 0.02, 0.07),
    "skeptic": ((-0.02, 0.04, 0.0), (0.02, 0.02, 0.08)),
}

EXPRESSIONS = {
    "happy":     dict(eye="arc_up",   mouth="open_smile", brow=None),
    "smile":     dict(eye="dot",      mouth="smile",      brow="soft"),
    "neutral":   dict(eye="dot",      mouth="line",       brow="flat"),
    "sad":       dict(eye="dot",      mouth="frown",      brow="sad"),
    "angry":     dict(eye="dot",      mouth="grit",       brow="angry"),
    "surprised": dict(eye="wide",     mouth="o",          brow="raised"),
    "wink":      dict(eye=("arc_up", "dot"), mouth="smile", brow=None),
    "laugh":     dict(eye="arc_up",   mouth="laugh",      brow=None),
    "sleepy":    dict(eye="arc_down", mouth="line",       brow="soft"),
    "smirk":     dict(eye="dot",      mouth="smirk",      brow="skeptic"),
    "dizzy":     dict(eye="cross",    mouth="open_smile", brow=None),
}


def _face(name, head, info, r):
    ex = EXPRESSIONS[r["expression"]]
    s = AGE[r["age"]]["eye"]
    dark = get_mat(COL_FACE, 0.6)
    white = get_mat(COL_WHITE, 0.5)
    count = [0]

    def draw(items):
        for kind, pts in items:
            count[0] += 1
            nm = f"{name}.face.{count[0]:02d}"
            if kind == "line":
                curve_obj(nm, _line3(info, pts), dark, 0.025, False, head)
            elif kind == "loop":
                curve_obj(nm, _line3(info, pts), dark, 0.02, True, head)
            elif kind == "fill":
                fill_obj(nm, info, pts, dark, 0.008, head)
            elif kind == "teeth":
                fill_obj(nm, info, pts, white, 0.012, head)

    eyes = ex["eye"] if isinstance(ex["eye"], tuple) else (ex["eye"], ex["eye"])
    draw(_eye_items(eyes[0], 0.2, s))        # character's left  (+X)
    draw(_eye_items(eyes[1], -0.2, s))       # character's right (-X)
    draw(_mouth_items(ex["mouth"]))

    brow = BROWS[ex["brow"]]
    if brow:
        pair = brow if isinstance(brow[0], tuple) else (brow, brow)
        for side, (inner, outer, lift) in zip((1, -1), pair):
            pts = [(side * 0.08, 0.76 + lift + inner), (side * 0.33, 0.76 + lift + outer)]
            count[0] += 1
            curve_obj(f"{name}.face.{count[0]:02d}", _line3(info, pts), dark, 0.03, False, head)


# --------------------------------------------------------------------------
# HAIR
# --------------------------------------------------------------------------
HAIR_STYLES = ["bald", "short", "side_part", "long", "bob", "ponytail", "bun",
               "afro", "balding"]
TALL_HAIR = ("afro", "bun")        # too tall to sit under a cap


def _hair(name, head, info, r):
    style = r["hair"]
    if style == "bald":
        return
    mat = get_mat(r["hair_hex"], 0.55)
    top, hw, hd = info["h"], info["rx"], info["ry"]

    def part(tag, bm, loc, bevel=(0.03, 3), rot=None):
        finish(f"{name}.hair.{tag}", bm, loc, [mat], bevel, head, rot)

    def base():
        part("base", shape_bm(info, 0.05, 0.28), (0, 0.04, top - 0.04))

    if style in ("short", "side_part", "long", "bob", "ponytail", "bun"):
        base()
    if style == "side_part":
        part("fringe", box_bm((hw * 1.1, 0.10, 0.20)), (0.2, -(hd + 0.03), top - 0.10))
    elif style == "long":
        part("back", box_bm((2 * hw + 0.12, 0.14, 1.5)), (0, hd + 0.05, top - 0.72))
        for sx in (1, -1):
            part(f"side{sx}", box_bm((0.12, hd * 1.5, 0.9)), (sx * (hw + 0.04), 0.12, top - 0.5))
    elif style == "bob":
        part("back", box_bm((2 * hw + 0.12, 0.14, 0.7)), (0, hd + 0.05, top - 0.35))
        for sx in (1, -1):
            part(f"side{sx}", box_bm((0.12, hd * 1.4, 0.6)), (sx * (hw + 0.04), 0.10, top - 0.32))
    elif style == "ponytail":
        part("tie", box_bm((0.30, 0.16, 0.14)), (0, hd + 0.10, top - 0.12))
        part("tail", box_bm((0.26, 0.26, 0.9)), (0, hd + 0.20, top - 0.55),
             rot=(math.radians(-10), 0, 0))
    elif style == "bun":
        part("bun", cyl_bm(0.24, 0.24, 0.26), (0, 0.10, top + 0.22), bevel=(0.08, 3))
    elif style == "afro":
        part("afro", cyl_bm(hw + 0.32, hd + 0.32, 0.95), (0, 0.32, top + 0.33), bevel=(0.30, 6))
    elif style == "balding":
        for sx in (1, -1):
            part(f"side{sx}", box_bm((0.12, 0.5, 0.30)), (sx * hw, 0.05, top - 0.40))
        part("back", box_bm((hw * 1.1, 0.12, 0.30)), (0, hd, top - 0.40))


# --------------------------------------------------------------------------
# CAPS  (only part with its own colours: cap_color + cap_trim)
# --------------------------------------------------------------------------
CAP_STYLES = ["none", "police", "baseball", "beanie", "flat", "tophat", "bucket", "hardhat"]


def _star_bm(outer=0.13, inner=0.052):
    bm = bmesh.new()
    ring = []
    for i in range(10):
        ang = math.radians(90 + i * 36)
        rr = outer if i % 2 == 0 else inner
        ring.append(bm.verts.new((rr * math.cos(ang), 0.0, rr * math.sin(ang))))
    centre = bm.verts.new((0, 0, 0))
    for i in range(10):
        bm.faces.new((centre, ring[i], ring[(i + 1) % 10]))
    face_dir(bm, -1)
    return bm


def _cap(name, head, info, r):
    style = r["cap"]
    if style == "none":
        return
    top, hw, hd = info["h"], info["rx"], info["ry"]
    main = get_mat(r["cap_hex"], 0.5)
    trim = get_mat(r["cap_trim_hex"], 0.35)
    dark = get_mat(shade(r["cap_hex"], 0.6), 0.5)

    def part(tag, bm, loc, mat=main, bevel=(0.03, 3), rot=None):
        return finish(f"{name}.cap.{tag}", bm, loc, [mat], bevel, head, rot)

    tilt = math.radians

    if style == "police":
        part("band", shape_bm(info, 0.05, 0.40), (0, 0, top))
        part("crown", shape_bm(info, 0.16, 0.16), (0, 0, top + 0.24), bevel=(0.04, 3))
        visor = cyl_bm(hw - 0.04, (hd - 0.04) * 0.9, 0.05, 48)
        translate_bm(visor, (0, -0.2, 0))
        part("visor", visor, (0, -(hd - 0.15), top - 0.14), get_mat(COL_VISOR, 0.3),
             (0.015, 2), (tilt(12), 0, 0))
        star = finish(f"{name}.cap.star", _star_bm(), (0, -(hd + 0.05) - 0.015, top + 0.02),
                      [trim], None, head)
        sol = star.modifiers.new("Solidify", 'SOLIDIFY')
        sol.thickness = 0.04
        sol.offset = 1.0
    elif style == "baseball":
        part("crown", shape_bm(info, 0.06, 0.34), (0, 0, top), bevel=(0.06, 3))
        part("dome", shape_bm(info, 0.04, 0.10), (0, 0, top + 0.20), bevel=(0.04, 3))
        part("brim", box_bm((hw * 1.7, 0.6, 0.06)), (0, -(hd + 0.25), top - 0.10), trim,
             (0.02, 2), (tilt(8), 0, 0))
    elif style == "beanie":
        part("body", shape_bm(info, 0.08, 0.45), (0, 0, top + 0.10), bevel=(0.16, 4))
        part("cuff", shape_bm(info, 0.11, 0.16), (0, 0, top - 0.05), trim, (0.04, 3))
        part("pom", cyl_bm(0.13, 0.13, 0.14), (0, 0, top + 0.38), trim, (0.05, 3))
    elif style == "flat":
        part("body", shape_bm(info, 0.14, 0.20), (0, -0.04, top), bevel=(0.08, 3))
        part("top", shape_bm(info, 0.20, 0.08), (0, -0.06, top + 0.12), bevel=(0.04, 3))
        part("brim", box_bm((hw * 1.2, 0.3, 0.05)), (0, -(hd + 0.2), top - 0.08), dark,
             (0.015, 2), (tilt(6), 0, 0))
    elif style == "tophat":
        part("brim", shape_bm(info, 0.32, 0.07), (0, 0, top - 0.02), bevel=(0.03, 3))
        part("body", shape_bm(info, -0.08, 0.75), (0, 0, top + 0.38), bevel=(0.04, 3))
        part("band", shape_bm(info, -0.07, 0.14), (0, 0, top + 0.14), trim, (0.02, 2))
    elif style == "bucket":
        part("crown", shape_bm(info, 0.07, 0.38), (0, 0, top), bevel=(0.08, 3))
        part("brim", shape_bm(info, 0.30, 0.06), (0, 0, top - 0.16), bevel=(0.03, 3))
    elif style == "hardhat":
        part("dome", shape_bm(info, 0.08, 0.42), (0, 0, top + 0.04), bevel=(0.12, 4))
        part("brim", shape_bm(info, 0.20, 0.06), (0, 0, top - 0.13), bevel=(0.02, 2))
        part("peak", box_bm((hw * 1.3, 0.3, 0.06)), (0, -(hd + 0.22), top - 0.12), main,
             (0.02, 2))
        part("ridge", box_bm((0.16, 2 * (hd + 0.06), 0.08)), (0, 0, top + 0.27), trim,
             (0.02, 2))


# --------------------------------------------------------------------------
# EXTRAS  (glasses, facial hair, wrinkles, freckles, blush, lashes)
# --------------------------------------------------------------------------
EXTRA_OPTIONS = ["glasses", "mustache", "beard", "wrinkles", "freckles", "blush", "lashes"]


def _extras(name, head, info, r):
    top, hw = info["h"], info["rx"]
    skin_dark = get_mat(shade(r["skin_hex"], 0.78), 0.6)
    freckle = get_mat(shade(r["skin_hex"], 0.72), 0.6)
    hair = get_mat(r["hair_hex"], 0.55)
    dark = get_mat(COL_FACE, 0.6)
    n = [0]

    def nm(tag):
        n[0] += 1
        return f"{name}.extra.{tag}{n[0]:02d}"

    for ex in r["extras_list"]:
        if ex == "glasses":
            frame = get_mat("#1B1B1F", 0.3)
            for sx in (1, -1):
                cx = sx * 0.2
                curve_obj(nm("glasses"), _line3(info, _ellipse(cx, 0.58, 0.13, 0.13, 16), 0.035),
                          frame, 0.014, True, head)
                curve_obj(nm("glasses"),
                          [(sx * 0.33, surf_y(info, sx * 0.33, 0.6) - 0.035, 0.6),
                           (sx * hw * 0.98, -0.12, 0.6)], frame, 0.014, False, head)
            curve_obj(nm("glasses"), _line3(info, [(-0.07, 0.6), (0.07, 0.6)], 0.035),
                      frame, 0.014, False, head)
        elif ex == "mustache":
            pts = [(-0.2, 0.47), (-0.12, 0.52), (0, 0.505), (0.12, 0.52), (0.2, 0.47),
                   (0.12, 0.485), (0, 0.475), (-0.12, 0.485)]
            fill_obj(nm("mustache"), info, pts, hair, 0.016, head)
        elif ex == "beard":
            finish(nm("beard"), shape_bm(info, 0.02, 0.24), (0, 0, 0.14), [hair],
                   (0.05, 3), head)
        elif ex == "wrinkles":
            for sx in (1, -1):
                for pts in ([(0.34, 0.60), (0.42, 0.64)], [(0.34, 0.58), (0.43, 0.58)],
                            [(0.34, 0.56), (0.42, 0.52)],
                            [(0.12, 0.50), (0.2, 0.485), (0.28, 0.50)]):
                    curve_obj(nm("wrinkle"), _line3(info, [(sx * x, z) for x, z in pts]),
                              skin_dark, 0.012, False, head)
        elif ex == "freckles":
            for x, z in [(0.30, 0.50), (0.24, 0.47), (0.36, 0.46), (0.20, 0.51)]:
                for sx in (1, -1):
                    fill_obj(nm("freckle"), info, _ellipse(sx * x, z, 0.018, 0.018, 8),
                             freckle, 0.006, head)
        elif ex == "blush":
            for sx in (1, -1):
                fill_obj(nm("blush"), info, _ellipse(sx * 0.33, 0.46, 0.09, 0.05, 14),
                         get_mat(COL_BLUSH, 0.6), 0.004, head)
        elif ex == "lashes":
            for sx in (1, -1):
                for pts in ([(0.27, 0.60), (0.33, 0.66)], [(0.28, 0.57), (0.35, 0.58)]):
                    curve_obj(nm("lash"), _line3(info, [(sx * x, z) for x, z in pts]),
                              dark, 0.015, False, head)
        else:
            raise ValueError(f"Unknown extra '{ex}'. Options: {', '.join(EXTRA_OPTIONS)}")


# --------------------------------------------------------------------------
# AGE / GENDER settings and automatic defaults
# --------------------------------------------------------------------------
GENDERS = ["male", "female"]
AGE = {   # scale = whole body, head = head scale, eye = eye size, tilt = head forward lean (deg)
    "child":  dict(scale=0.70, head=1.20, eye=1.25, tilt=0),
    "adult":  dict(scale=1.00, head=1.00, eye=1.00, tilt=0),
    "middle": dict(scale=1.00, head=1.00, eye=1.00, tilt=0),
    "old":    dict(scale=0.95, head=1.00, eye=1.00, tilt=8),
}
AUTO_HAIR = {
    ("male", "child"): "short", ("female", "child"): "ponytail",
    ("male", "adult"): "short", ("female", "adult"): "long",
    ("male", "middle"): "side_part", ("female", "middle"): "bob",
    ("male", "old"): "balding", ("female", "old"): "bun",
}
AUTO_HAIR_COLOR = {"child": "brown", "adult": "black", "middle": "darkgrey", "old": "white"}
AUTO_EXTRAS = {"child": ["freckles"], "adult": [], "middle": ["wrinkles"],
               "old": ["wrinkles", "glasses"]}

DEFAULTS = dict(
    name="Character", gender="male", age="adult", expression="happy", head="round",
    hair="auto", hair_color="auto", cap="none", cap_color="auto", cap_trim="auto",
    extras="auto", outfit="blue", skin="light", trim=True,
)
ALL_SLOTS = ["body", "head", "face", "hair", "cap", "extras"]
FULL_KEYS = {"gender", "age", "outfit", "skin", "trim"}          # rebuild the body too
SLOTS_FOR_KEY = {
    "expression": ["face"], "hair": ["hair"], "hair_color": ["hair", "extras"],
    "cap": ["cap", "hair"], "cap_color": ["cap"], "cap_trim": ["cap"],
    "extras": ["extras"], "head": ["head", "face", "hair", "cap", "extras"],
}


def _check(value, options, label):
    if value not in options:
        raise ValueError(f"Unknown {label} '{value}'. Options: {', '.join(map(str, options))}")


def resolve(raw):
    """Turn a (possibly 'auto') spec into concrete values + hex colours."""
    unknown = set(raw) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"Unknown option(s) {sorted(unknown)}. Valid: {sorted(DEFAULTS)}")
    r = dict(DEFAULTS)
    r.update(raw)
    _check(r["gender"], GENDERS, "gender")
    _check(r["age"], AGE, "age")
    _check(r["expression"], EXPRESSIONS, "expression")
    _check(r["head"], HEADS, "head")
    _check(r["cap"], CAP_STYLES, "cap")
    if r["hair"] == "auto":
        r["hair"] = AUTO_HAIR[(r["gender"], r["age"])]
    _check(r["hair"], HAIR_STYLES, "hair")
    if r["cap"] != "none" and r["hair"] in TALL_HAIR:
        print(f"[{r['name']}] hair '{r['hair']}' is too tall for a cap -> using 'short' while the cap is on")
        r["hair"] = "short"

    r["outfit_hex"] = _pick(r["outfit"], OUTFIT_COLORS, "outfit colour")
    r["skin_hex"] = _pick(r["skin"], SKIN_TONES, "skin tone")
    hc = AUTO_HAIR_COLOR[r["age"]] if r["hair_color"] == "auto" else r["hair_color"]
    r["hair_hex"] = _pick(hc, HAIR_COLORS, "hair colour")
    r["cap_hex"] = r["outfit_hex"] if r["cap_color"] == "auto" else _pick(r["cap_color"], CAP_COLORS, "cap colour")
    r["cap_trim_hex"] = COL_TRIM if r["cap_trim"] == "auto" else _pick(r["cap_trim"], CAP_COLORS, "cap trim")
    if r["trim"] is True:
        r["trim_hex"] = COL_TRIM
    elif not r["trim"]:
        r["trim_hex"] = None
    else:
        r["trim_hex"] = _pick(r["trim"], OUTFIT_COLORS, "trim colour")

    ex = r["extras"]
    if ex == "auto":
        ex = list(AUTO_EXTRAS[r["age"]]) + (["lashes"] if r["gender"] == "female" else [])
    elif ex is None:
        ex = []
    elif isinstance(ex, str):
        ex = [ex]
    r["extras_list"] = list(ex)
    return r


# --------------------------------------------------------------------------
# Body (flat outfit colour, skin hands, optional trim)
# --------------------------------------------------------------------------
def _build_body(root, r, coll):
    name = r["name"]
    _begin(coll, name, "body")
    mo = get_mat(r["outfit_hex"])
    ms = get_mat(r["skin_hex"])

    torso = finish(f"{name}.Torso", box_bm((2, 1, 2)), (0, 0, 3), [mo], (0.04, 3), root)

    def limb(tag, x, z, hand):
        bm = box_bm((1.0, 1.0, 2.0))
        if hand:     # bottom 0.4 becomes the hand (skin material)
            geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
            bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(0, 0, -0.6), plane_no=(0, 0, 1))
            for f in bm.faces:
                f.material_index = 1 if f.calc_center_median().z < -0.6 + 1e-4 else 0
        translate_bm(bm, (0, 0, -1.0))              # pivot at shoulder / hip
        return finish(f"{name}.{tag}", bm, (x, 0, z), [mo, ms], (0.04, 3), torso)

    # Character's own left is +X when facing -Y. Torso centre is z=3 (world).
    limb("LeftArm", 1.5, 1.0, True)
    limb("RightArm", -1.5, 1.0, True)
    limb("LeftLeg", 0.5, -1.0, False)
    limb("RightLeg", -0.5, -1.0, False)

    if r["trim_hex"]:
        tm = get_mat(r["trim_hex"], 0.35)
        mkbox(f"{name}.ChestStrip", (1.2, 0.03, 0.14), (0, -0.515, -0.45), tm, (0.01, 2), torso)
        mkbox(f"{name}.DrawstringL", (0.06, 0.04, 0.55), (0.22, -0.52, 0.6), tm, (0.012, 2), torso)
        mkbox(f"{name}.DrawstringR", (0.06, 0.04, 0.55), (-0.22, -0.52, 0.6), tm, (0.012, 2), torso)
    return torso


# --------------------------------------------------------------------------
# Head stack: head + face + hair + cap + extras
# --------------------------------------------------------------------------
_SLOT_BUILDERS = {"face": _face, "hair": _hair, "cap": _cap, "extras": _extras}


def _build_head_parts(root, r, coll, slots):
    name = r["name"]
    info = dict(HEADS[r["head"]])
    if "head" in slots:
        torso = bpy.data.objects[f"{name}.Torso"]
        a = AGE[r["age"]]
        gx = 0.95 if r["gender"] == "female" else 1.0
        _begin(coll, name, "head")
        bm = translate_bm(shape_bm(info, 0.0, info["h"]), (0, 0, info["h"] / 2))
        head = finish(f"{name}.Head", bm, (0, 0, 1.0), [get_mat(r["skin_hex"])],
                      info["bevel"], torso, (math.radians(a["tilt"]), 0, 0))
        head.scale = (a["head"] * gx, a["head"], a["head"])
    else:
        head = bpy.data.objects[f"{name}.Head"]
    for slot in ("face", "hair", "cap", "extras"):
        if slot in slots:
            _begin(coll, name, slot)
            _SLOT_BUILDERS[slot](name, head, info, r)


def _purge(name, slots):
    for obj in list(bpy.data.objects):
        if obj.get("rk_char") == name and obj.get("rk_slot") in slots:
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data is not None and data.users == 0:
                pool = bpy.data.meshes if isinstance(data, bpy.types.Mesh) else bpy.data.curves
                pool.remove(data)


def _master_collection():
    coll = bpy.data.collections.get(KIT_COLLECTION)
    if coll is None:
        coll = bpy.data.collections.new(KIT_COLLECTION)
        bpy.context.scene.collection.children.link(coll)
    return coll


# --------------------------------------------------------------------------
# PUBLIC API
# --------------------------------------------------------------------------
def build_character(location=(0, 0, 0), rotation_z=0.0, **spec):
    """Create a character. Returns the root empty (move/rotate/scale this)."""
    raw = dict(DEFAULTS)
    raw.update(spec)
    r = resolve(raw)
    name = r["name"]
    if bpy.data.objects.get(name):
        raise ValueError(f"'{name}' already exists - use swap('{name}', ...) or delete_character('{name}')")

    coll = bpy.data.collections.new(f"Char_{name}")
    _master_collection().children.link(coll)

    root = bpy.data.objects.new(name, None)
    root.empty_display_type = 'PLAIN_AXES'
    root.empty_display_size = 1.0
    root.location = location
    root.rotation_euler = (0, 0, rotation_z)
    s = AGE[r["age"]]["scale"]
    root.scale = (s, s, s)
    root["rk_char"] = name
    root["rk_slot"] = "root"
    root["spec"] = json.dumps(raw)
    coll.objects.link(root)

    _build_body(root, r, coll)
    _build_head_parts(root, r, coll, ALL_SLOTS)
    return root


def swap(name, **changes):
    """Change any option of an existing character, e.g. swap("Sam", cap="none", expression="sad")."""
    root = bpy.data.objects.get(name)
    if root is None or "spec" not in root:
        raise ValueError(f"No kit character called '{name}'")
    if "name" in changes:
        raise ValueError("A character's name can't be changed")
    raw = json.loads(root["spec"])
    raw.update(changes)
    r = resolve(raw)                       # validates before anything is deleted
    coll = root.users_collection[0]

    if FULL_KEYS & set(changes):
        slots = ALL_SLOTS
    else:
        slots = sorted({s for k in changes for s in SLOTS_FOR_KEY[k]})
    _purge(name, slots)
    if "body" in slots:
        _build_body(root, r, coll)
        s = AGE[r["age"]]["scale"]
        root.scale = (s, s, s)
    _build_head_parts(root, r, coll, slots)
    root["spec"] = json.dumps(raw)
    return root


def delete_character(name):
    _purge(name, ALL_SLOTS + ["root"])
    coll = bpy.data.collections.get(f"Char_{name}")
    if coll:
        bpy.data.collections.remove(coll)


def clear_scene():
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)
    for pool in (bpy.data.meshes, bpy.data.curves):
        for block in list(pool):
            pool.remove(block)


def print_options():
    print("gender      :", ", ".join(GENDERS))
    print("age         :", ", ".join(AGE))
    print("expression  :", ", ".join(EXPRESSIONS))
    print("head        :", ", ".join(HEADS))
    print("hair        :", ", ".join(HAIR_STYLES), "(or 'auto')")
    print("cap         :", ", ".join(CAP_STYLES))
    print("extras      :", ", ".join(EXTRA_OPTIONS), "(list, or 'auto' / None)")
    print("outfit      :", ", ".join(OUTFIT_COLORS), "or '#RRGGBB'")
    print("skin        :", ", ".join(SKIN_TONES), "or '#RRGGBB'")
    print("hair_color  :", ", ".join(HAIR_COLORS), "or '#RRGGBB'")
    print("cap_color / cap_trim : outfit colour names or '#RRGGBB' (default: outfit / yellow)")
    print("trim        : True (yellow), False, or a colour")


# --------------------------------------------------------------------------
# DEMO CAST - edit this list for your own video. Run Script builds them all.
# --------------------------------------------------------------------------
CAST = [
    # ---- male -------------------------------------------------------------
    dict(name="Tom",  gender="male", age="child", expression="happy", head="ball",
         cap="baseball", outfit="green", cap_color="red", skin="fair"),
    dict(name="Sam",  gender="male", age="adult", expression="happy", head="round",
         cap="police", outfit="blue"),                     # the original officer
    dict(name="Bob",  gender="male", age="middle", expression="smirk", head="square",
         outfit="grey", extras=["wrinkles", "mustache"], skin="tan"),
    dict(name="Walt", gender="male", age="old", expression="smile", head="wide",
         cap="flat", outfit="brown", cap_color="grey", extras=["wrinkles", "glasses", "beard"],
         hair_color="grey", skin="brown"),
    # ---- female -----------------------------------------------------------
    dict(name="Mia",  gender="female", age="child", expression="wink", head="ball",
         outfit="pink", skin="fair"),
    dict(name="Ana",  gender="female", age="adult", expression="smile", head="round",
         outfit="purple", hair_color="brown"),
    dict(name="Sue",  gender="female", age="middle", expression="neutral", head="square",
         outfit="teal", extras=["wrinkles", "glasses", "lashes"], skin="tan"),
    dict(name="Rose", gender="female", age="old", expression="laugh", head="tall",
         outfit="red", skin="dark"),
]

if __name__ == "__main__":
    if CLEAR_SCENE:
        clear_scene()
    xs = [-14.4, -10.8, -7.2, -3.6, 3.6, 7.2, 10.8, 14.4]
    for spec, x in zip(CAST, xs):
        build_character(location=(x, 0, 0), **spec)
    bpy.ops.object.select_all(action='DESELECT')
    print(f"Built {len(CAST)} characters in collection '{KIT_COLLECTION}'.")
    print_options()
