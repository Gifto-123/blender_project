"""
Low-poly isometric eco-city diorama  -  Blender 4.0+  (bpy, no external assets)

HOW TO RUN
  Blender > Scripting workspace > New > paste this file > Run Script.
  Render with F12 (EEVEE). Everything is procedural: Principled BSDF materials,
  bmesh-built geometry, linked-data instances for trees / cars / lights.

WORLD LAYOUT (units ~ metres)
  Slab: X 0..100 (left -> right), Y 0..70 (front -> back), top surface at Z = 0.
  Camera sits front-right and looks back-left, so you see the front face (rocks)
  and the right face of the slab, with the turbines on the far-left edge.

  The left strip (X 8.3..16.2, Y 28.8..61.7) is a fenced residential neighbourhood
  area: 3 neighbourhoods x 2 houses, separated by green pockets with footpaths.

  The old front forest strip (X 8.3..54, Y 8.3..23.2) is now a BANK: columned portico,
  gold coin sign, drive-through teller lane, parking lot and an armoured truck.

CAMERA-FRIENDLY HOUSES (houses with an interior: 1, 2, 3)
  * Each has a real doorway (0.7 m x 1.3 m) with a separate door object 'House_NN_Door' whose origin is
    the hinge. The door swings outward and is driven by the custom property ["open_deg"]
    (0 = closed, 90 = wide open) -> keyframe that property from the camera script.
  * Windows are real openings with a frame, mullions and a transparent glass pane.
  * Porch stairs are flush with the door threshold, so a camera can dolly straight inside.
  * Every furnished house gets a warm point light 'House_NN_Light'.
"""
import bpy
import bmesh
import math
import random
from mathutils import Euler

# ----------------------------------------------------------------------------
# SETTINGS
# ----------------------------------------------------------------------------
SEED = 11
USE_ORTHO = False          # True = true orthographic isometric look
CAM_AZIMUTH_DEG = 24       # 0 = straight-on from the front, + = rotate to the right
CAM_ELEVATION_DEG = 38
CAM_DISTANCE = 150
RENDER_W, RENDER_H = 1920, 1080

random.seed(SEED)
SX, SY = 100.0, 70.0
# Z-fight guard: every decal / marking / window / sign sits at least this far
# off its parent surface (along the surface normal).
DECAL = 0.015


# ----------------------------------------------------------------------------
# SCENE CLEANUP
# ----------------------------------------------------------------------------
def clear_scene():
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.curves,
                 bpy.data.lights, bpy.data.cameras, bpy.data.worlds):
        for blk in list(coll):
            if blk.users == 0:
                coll.remove(blk)


clear_scene()
scene = bpy.context.scene
COLL = bpy.data.collections.new("EcoCity")
scene.collection.children.link(COLL)


# ----------------------------------------------------------------------------
# MATERIALS  (Principled BSDF + a few procedural node setups)
# ----------------------------------------------------------------------------
M = {}


def _procedural(m, bsdf, kind, c):
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    tc = N.new('ShaderNodeTexCoord')
    if kind == 'rock':
        tex = N.new('ShaderNodeTexVoronoi')
        tex.inputs['Scale'].default_value = 2.5
        out = 'Distance'
    else:
        tex = N.new('ShaderNodeTexNoise')
        tex.inputs['Scale'].default_value = {'grass': 3.0, 'asphalt': 35.0, 'soil': 1.5}.get(kind, 3.0)
        tex.inputs['Detail'].default_value = 6.0
        out = 'Fac'
    L.new(tc.outputs['Object'], tex.inputs['Vector'])
    ramp = N.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (c[0] * 0.7, c[1] * 0.7, c[2] * 0.7, 1)
    ramp.color_ramp.elements[1].color = (min(c[0] * 1.25, 1), min(c[1] * 1.25, 1), min(c[2] * 1.25, 1), 1)
    L.new(tex.outputs[out], ramp.inputs['Fac'])
    L.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])
    bump = N.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 0.15
    L.new(tex.outputs[out], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], bsdf.inputs['Normal'])


def mk(name, color, rough=0.6, metal=0.0, emit=0.0, kind=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get('Principled BSDF')
    rgba = (color[0], color[1], color[2], 1.0)
    bsdf.inputs['Base Color'].default_value = rgba
    bsdf.inputs['Roughness'].default_value = rough
    bsdf.inputs['Metallic'].default_value = metal
    if emit > 0:
        for key in ('Emission Color', 'Emission'):
            if key in bsdf.inputs:
                bsdf.inputs[key].default_value = rgba
                break
        if 'Emission Strength' in bsdf.inputs:
            bsdf.inputs['Emission Strength'].default_value = emit
    if kind:
        _procedural(m, bsdf, kind, color)
    m.diffuse_color = rgba
    M[name] = m
    return m


def mk_glass(name, color, alpha):
    """Transparent glass (real see-through windows for camera shots)."""
    m = mk(name, color, 0.05)
    bsdf = m.node_tree.nodes.get('Principled BSDF')
    bsdf.inputs['Alpha'].default_value = alpha
    for attr, val in (('surface_render_method', 'BLENDED'), ('blend_method', 'BLEND')):
        try:
            setattr(m, attr, val)
        except Exception:
            pass
    m.diffuse_color = (color[0], color[1], color[2], alpha)
    return m


def make_materials():
    mk('soil', (0.13, 0.12, 0.12), 0.95, kind='soil')
    mk('rock', (0.40, 0.41, 0.44), 0.9, kind='rock')
    mk('sidewalk', (0.82, 0.84, 0.86), 0.8)
    mk('asphalt', (0.07, 0.07, 0.075), 0.9, kind='asphalt')
    mk('line_white', (0.95, 0.95, 0.95), 0.7, emit=0.15)
    mk('grass', (0.22, 0.60, 0.10), 0.9, kind='grass')
    mk('forest_floor', (0.10, 0.34, 0.06), 0.9, kind='grass')
    mk('leaf1', (0.28, 0.62, 0.07), 0.8)
    mk('leaf2', (0.38, 0.72, 0.10), 0.8)
    mk('leaf3', (0.18, 0.50, 0.06), 0.8)
    mk('trunk', (0.30, 0.18, 0.08), 0.9)
    mk('white', (0.92, 0.93, 0.95), 0.6)
    mk('red_tip', (0.80, 0.08, 0.08), 0.5)
    mk('grey', (0.50, 0.50, 0.52), 0.7)
    mk('dark_grey', (0.15, 0.15, 0.17), 0.8)
    mk('charcoal', (0.10, 0.10, 0.12), 0.5)
    mk('metal', (0.75, 0.77, 0.80), 0.3, metal=0.9)
    mk('panel', (0.02, 0.05, 0.16), 0.2, metal=0.3)
    mk('panel_line', (0.15, 0.25, 0.50), 0.3, metal=0.5)
    mk('window', (0.25, 0.55, 0.95), 0.1, emit=0.35)
    mk_glass('window_glass', (0.55, 0.75, 0.95), 0.18)
    mk('dark_window', (0.05, 0.10, 0.18), 0.1)
    mk('glass', (0.10, 0.15, 0.20), 0.1, metal=0.5)
    mk('blue_bld', (0.10, 0.38, 0.78), 0.5)
    mk('blue_dark', (0.05, 0.20, 0.50), 0.5)
    mk('light_blue', (0.55, 0.70, 0.90), 0.6)
    mk('red', (0.80, 0.10, 0.08), 0.5)
    mk('orange', (0.95, 0.50, 0.10), 0.5)
    mk('yellow', (0.95, 0.80, 0.10), 0.5)
    mk('green_c', (0.15, 0.55, 0.20), 0.5)
    mk('pink', (0.90, 0.40, 0.60), 0.5)
    mk('brown', (0.45, 0.28, 0.15), 0.8)
    mk('crate', (0.85, 0.40, 0.20), 0.8)
    mk('tan', (0.80, 0.65, 0.45), 0.8)
    mk('cream', (0.90, 0.85, 0.70), 0.8)
    mk('blue_house', (0.35, 0.55, 0.80), 0.8)
    mk('roof_red', (0.60, 0.20, 0.15), 0.8)
    mk('roof_grey', (0.35, 0.36, 0.40), 0.8)
    # neighbourhood palette
    mk('roof_navy', (0.18, 0.22, 0.34), 0.8)
    mk('wall_peach', (0.93, 0.72, 0.58), 0.8)
    mk('wall_mint', (0.62, 0.82, 0.74), 0.8)
    mk('wall_yellow', (0.95, 0.85, 0.48), 0.8)
    mk('fence_white', (0.96, 0.96, 0.94), 0.7)
    mk('hedge', (0.10, 0.42, 0.10), 0.9)
    mk('soil_bed', (0.22, 0.13, 0.07), 0.95)
    mk('path', (0.76, 0.76, 0.74), 0.9)
    mk('pool_water', (0.15, 0.62, 0.92), 0.1, emit=0.25)
    mk('hotel_navy', (0.08, 0.13, 0.32), 0.5)
    mk('hotel_gold', (0.85, 0.65, 0.18), 0.4, metal=0.3, emit=0.4)
    mk('beacon_blue', (0.1, 0.3, 1.0), 0.3, emit=3.0)
    mk('court_red', (0.70, 0.18, 0.15), 0.7)
    mk('court_blue', (0.15, 0.35, 0.70), 0.7)
    mk('helipad', (0.15, 0.15, 0.18), 0.6)
    mk('tire', (0.02, 0.02, 0.02), 0.9)
    mk('wall_light', (0.82, 0.83, 0.85), 0.8)
    mk('wall_brick', (0.62, 0.60, 0.58), 0.9)
    mk('door_grey', (0.45, 0.47, 0.50), 0.6)
    mk('concrete', (0.62, 0.63, 0.65), 0.9)
    mk('brick_orange', (0.80, 0.38, 0.28), 0.85)
    mk('barrel_red', (0.70, 0.08, 0.08), 0.5)
    mk('barrel_blue', (0.15, 0.35, 0.70), 0.5)
    mk('tank_dark', (0.08, 0.08, 0.09), 0.6)
    mk('shelter_blue', (0.20, 0.45, 0.85), 0.5)
    mk('trim', (0.74, 0.72, 0.68), 0.8)
    mk('shop_glass', (0.08, 0.14, 0.26), 0.1, metal=0.5, emit=0.15)
    mk('tower_glass', (0.06, 0.10, 0.18), 0.1, metal=0.6)
    mk('sign_red', (0.75, 0.08, 0.10), 0.5, emit=0.15)
    mk('roof_brown', (0.26, 0.16, 0.12), 0.8)
    mk('roof_light', (0.70, 0.72, 0.75), 0.8)
    mk('white_stripe', (0.95, 0.95, 0.95), 0.7)
    mk('lamp', (1.0, 0.95, 0.7), 0.3, emit=3.0)
    mk('tl_red', (1.0, 0.1, 0.1), 0.3, emit=3.0)
    mk('tl_green', (0.1, 1.0, 0.2), 0.3, emit=3.0)
    # interior palette
    mk('wood_floor', (0.62, 0.43, 0.25), 0.7)
    mk('wood_dark', (0.35, 0.22, 0.12), 0.8)
    mk('int_wall', (0.96, 0.93, 0.85), 0.9)
    mk('tile_white', (0.88, 0.90, 0.92), 0.4)
    mk('tile_blue', (0.55, 0.78, 0.88), 0.4)
    mk('rug_red', (0.72, 0.25, 0.22), 0.95)
    mk('fabric_teal', (0.20, 0.48, 0.52), 0.9)
    mk('fabric_teal_l', (0.30, 0.62, 0.64), 0.9)
    mk('fabric_mustard', (0.88, 0.66, 0.20), 0.9)
    mk('bedding_white', (0.95, 0.94, 0.90), 0.9)
    mk('counter_top', (0.22, 0.23, 0.26), 0.4)
    mk('fabric_rust', (0.72, 0.35, 0.20), 0.9)
    mk('fabric_grey', (0.45, 0.47, 0.52), 0.9)
    mk('ember', (1.0, 0.45, 0.10), 0.5, emit=2.5)
    mk('fabric_sage', (0.48, 0.62, 0.44), 0.9)
    mk('fabric_sage_l', (0.60, 0.74, 0.55), 0.9)
    mk('wood_light', (0.80, 0.62, 0.40), 0.7)
    mk('terracotta', (0.76, 0.40, 0.26), 0.85)
    mk('rug_cream', (0.90, 0.84, 0.70), 0.95)
    mk('rug_green', (0.36, 0.52, 0.38), 0.95)
    mk('screen', (0.10, 0.32, 0.50), 0.1, emit=0.8)
    for n, col in (('car_red', (0.75, 0.08, 0.08)), ('car_blue', (0.10, 0.30, 0.75)),
                   ('car_yellow', (0.95, 0.75, 0.05)), ('car_white', (0.90, 0.90, 0.92)),
                   ('car_grey', (0.40, 0.42, 0.45)), ('car_green', (0.10, 0.50, 0.25)),
                   ('car_black', (0.05, 0.05, 0.06))):
        mk(n, col, 0.35, metal=0.4)


make_materials()


# ----------------------------------------------------------------------------
# GEOMETRY BUILDER  (bmesh, multi-material, no bpy.ops)
# ----------------------------------------------------------------------------
class Builder:
    def __init__(self, name):
        self.name = name
        self.bm = bmesh.new()
        self.slots = []

    def _slot(self, mat):
        if mat not in self.slots:
            self.slots.append(mat)
        return self.slots.index(mat)

    def _finish(self, verts, faces, mat, c, rot, off):
        bm = self.bm
        if faces:
            bmesh.ops.recalc_face_normals(bm, faces=faces)
        if tuple(off) != (0, 0, 0):
            bmesh.ops.translate(bm, verts=verts, vec=off)
        if tuple(rot) != (0, 0, 0):
            bmesh.ops.rotate(bm, verts=verts, cent=(0, 0, 0), matrix=Euler(rot, 'XYZ').to_matrix())
        bmesh.ops.translate(bm, verts=verts, vec=c)
        idx = self._slot(mat)
        fs = faces if faces else list({f for v in verts for f in v.link_faces})
        for f in fs:
            f.material_index = idx

    def box(self, mat, c, s, rot=(0, 0, 0), off=(0, 0, 0)):
        r = bmesh.ops.create_cube(self.bm, size=1.0)
        v = r['verts']
        bmesh.ops.scale(self.bm, vec=s, verts=v)
        self._finish(v, None, mat, c, rot, off)

    def slab(self, mat, x0, y0, x1, y1, z0, z1):
        self.box(mat, ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), (x1 - x0, y1 - y0, z1 - z0))

    def cyl(self, mat, c, r1, r2, h, seg=8, rot=(0, 0, 0), off=(0, 0, 0)):
        r = bmesh.ops.create_cone(self.bm, cap_ends=True, cap_tris=False, segments=seg,
                                  radius1=r1, radius2=r2, depth=h)
        self._finish(r['verts'], None, mat, c, rot, off)

    def sphere(self, mat, c, s, rot=(0, 0, 0)):
        r = bmesh.ops.create_icosphere(self.bm, subdivisions=1, radius=1.0)
        v = r['verts']
        bmesh.ops.scale(self.bm, vec=s, verts=v)
        self._finish(v, None, mat, c, rot, (0, 0, 0))

    def prism(self, mat, c, w, d, h, rot=(0, 0, 0)):
        """Gable roof: ridge runs along Y, base at z=0."""
        bm = self.bm
        pts = [(-w / 2, -d / 2, 0), (w / 2, -d / 2, 0), (w / 2, d / 2, 0), (-w / 2, d / 2, 0),
               (0, -d / 2, h), (0, d / 2, h)]
        v = [bm.verts.new(p) for p in pts]
        faces = [bm.faces.new([v[i] for i in f]) for f in
                 ((0, 3, 2, 1), (1, 2, 5, 4), (0, 4, 5, 3), (0, 1, 4), (3, 5, 2))]
        self._finish(v, faces, mat, c, rot, (0, 0, 0))

    def arch(self, mat, c, L, W, H, n=10, rot=(0, 0, 0), off=(0, 0, 0)):
        """Half-cylinder (arched roof) running along X, base at z=0."""
        bm = self.bm
        left, right = [], []
        for i in range(n + 1):
            a = math.pi * i / n
            y, z = math.cos(a) * W / 2, max(math.sin(a) * H, 0.0)
            left.append(bm.verts.new((-L / 2, y, z)))
            right.append(bm.verts.new((L / 2, y, z)))
        faces = [bm.faces.new((left[i], left[i + 1], right[i + 1], right[i])) for i in range(n)]
        faces.append(bm.faces.new(left))
        faces.append(bm.faces.new(list(reversed(right))))
        faces.append(bm.faces.new((left[0], right[0], right[n], left[n])))
        self._finish(left + right, faces, mat, c, rot, off)

    def mesh(self):
        me = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(me)
        self.bm.free()
        for m in self.slots:
            me.materials.append(m)
        me.update()
        return me

    def object(self):
        ob = bpy.data.objects.new(self.name, self.mesh())
        COLL.objects.link(ob)
        return ob


def spawn(mesh, loc, rot=(0, 0, 0), scale=(1, 1, 1), name='inst'):
    ob = bpy.data.objects.new(name, mesh)
    ob.location = loc
    ob.rotation_euler = rot
    ob.scale = scale
    COLL.objects.link(ob)
    return ob


# ----------------------------------------------------------------------------
# LAYOUT CONSTANTS
# ----------------------------------------------------------------------------
# Road centrelines (perimeter width 4, inner roads width 3)
# Intersections: (x, y, arms-with-crosswalks)
INTERS = [
    (19, 26, 'NEW'), (19, 47, 'NSE'), (48, 26, 'NEW'), (48, 47, 'NSEW'),
    (82, 26, 'NEW'), (82, 47, 'NSEW'),
    (5, 26, 'E'), (95, 26, 'W'), (95, 47, 'W'),
    (19, 65, 'S'), (48, 65, 'S'), (82, 65, 'S'),
    (5, 5, ''), (95, 5, ''), (5, 65, ''), (95, 65, ''),
]
# (orientation, centre coord, start, end, lane offset)
ROADS = [
    ('H', 5, 7, 93, 1.0), ('H', 65, 7, 93, 1.0), ('V', 5, 7, 63, 1.0), ('V', 95, 7, 63, 1.0),
    ('H', 26, 8, 92, 0.85), ('H', 47, 18, 92, 0.85),
    ('V', 19, 25, 63, 0.85), ('V', 48, 25, 63, 0.85), ('V', 82, 25, 63, 0.85),
]


# Left-side neighbourhood block (replaces the old left forest strip)
NB_X0, NB_X1 = 8.3, 16.2          # block footprint, west -> east
NB_Y0, NB_Y1 = 28.8, 61.7         # block footprint, south -> north
NB_CX, NB_D = (NB_X0 + NB_X1) / 2, NB_X1 - NB_X0
NB_COUNT = 3                      # neighbourhoods
NB_HOUSES = 2                     # houses per neighbourhood
NB_LOT_W = 4.38                   # width of one fenced lot
NB_LEN = NB_HOUSES * NB_LOT_W
NB_GAP = (NB_Y1 - NB_Y0 - NB_COUNT * NB_LEN) / (NB_COUNT - 1)     # open green space between neighbourhoods
NB_CY = [NB_Y0 + i * (NB_LEN + NB_GAP) + NB_LEN / 2 for i in range(NB_COUNT)]
NB_GAP_Y = [NB_Y0 + (i + 1) * NB_LEN + i * NB_GAP + NB_GAP / 2 for i in range(NB_COUNT - 1)]
# Back row behind the supermarket (replaces the four office towers)
ROW_X0, ROW_X1 = 50.8, 79.2
ROW_Y0, ROW_Y1 = 56.2, 61.7
ROW_COUNT, ROW_HOUSES, ROW_LOT_W = 3, 2, 3.9
ROW_LEN = ROW_HOUSES * ROW_LOT_W
ROW_GAP = (ROW_X1 - ROW_X0 - ROW_COUNT * ROW_LEN) / (ROW_COUNT - 1)
ROW_CX = [ROW_X0 + i * (ROW_LEN + ROW_GAP) + ROW_LEN / 2 for i in range(ROW_COUNT)]
ROW_GAP_X = [ROW_X0 + (i + 1) * ROW_LEN + i * ROW_GAP + ROW_GAP / 2 for i in range(ROW_COUNT - 1)]
# extra zebra crossings: (x, y, half stripe count, 'V' = across a vertical road, 'H' = across a horizontal road)
NB_XWALKS = ([(19.0, NB_GAP_Y[0], 2, 'V')] +                  # east street: gap 2 is served by the junction crossing at y=50
             [(5.0, y, 3, 'V') for y in NB_GAP_Y] +           # west perimeter road
             [(x, 65.0, 3, 'H') for x in ROW_GAP_X])          # north perimeter road


def near_inter(x, y, d=4.3):
    return (any(abs(x - ix) < d and abs(y - iy) < d for ix, iy, _ in INTERS) or
            any((abs(x - cx) < 3.0 and abs(y - cy) < 2.2) if o == 'V' else (abs(x - cx) < 2.2 and abs(y - cy) < 3.0)
                for cx, cy, _, o in NB_XWALKS))


# ----------------------------------------------------------------------------
# 1. SOIL BASE SLAB + EMBEDDED ROCKS + SIDEWALK CAP
# ----------------------------------------------------------------------------
def build_base():
    b = Builder('Base_Slab')
    b.box(M['soil'], (SX / 2, SY / 2, -4.3), (SX, SY, 7.4))          # z -8 .. -0.6
    b.box(M['sidewalk'], (SX / 2, SY / 2, -0.3), (SX, SY, 0.6))      # white-grey top cap
    b.object()

    r = Builder('Embedded_Rocks')
    def strat(n, lo, hi):
        return [lo + (i + random.random()) * (hi - lo) / n for i in range(n)]
    for x in strat(42, 2, 98):                                       # front face (y = 0)
        r.sphere(M['rock'], (x, 0.08, random.uniform(-6.6, -1.3)),
                 (random.uniform(0.45, 0.95), random.uniform(0.25, 0.4), random.uniform(0.4, 0.75)),
                 rot=(0, random.uniform(0, 3), random.uniform(0, 3)))
    for y in strat(24, 2, 68):                                       # right face (x = 100)
        r.sphere(M['rock'], (SX - 0.08, y, random.uniform(-6.6, -1.3)),
                 (random.uniform(0.25, 0.4), random.uniform(0.45, 0.95), random.uniform(0.4, 0.75)),
                 rot=(random.uniform(0, 3), 0, random.uniform(0, 3)))
    for y in strat(12, 2, 68):                                       # left face (x = 0)
        r.sphere(M['rock'], (0.08, y, random.uniform(-6.6, -1.3)),
                 (random.uniform(0.25, 0.4), random.uniform(0.45, 0.85), random.uniform(0.4, 0.7)))
    r.object()


# ----------------------------------------------------------------------------
# 2. ROADS, CROSSWALKS, LANE MARKINGS
# ----------------------------------------------------------------------------
def build_roads():
    rd = Builder('Roads')
    Z0, Z1 = 0.0, 0.12

    placed = []

    def road(x0, y0, x1, y1):
        # subtract already-placed rectangles so no two road tops overlap
        pieces = [(x0, y0, x1, y1)]
        for px0, py0, px1, py1 in placed:
            nxt = []
            for a0, b0, a1, b1 in pieces:
                if a0 >= px1 or a1 <= px0 or b0 >= py1 or b1 <= py0:
                    nxt.append((a0, b0, a1, b1))
                    continue
                if a0 < px0:
                    nxt.append((a0, b0, px0, b1))
                if a1 > px1:
                    nxt.append((px1, b0, a1, b1))
                lo, hi = max(a0, px0), min(a1, px1)
                if b0 < py0:
                    nxt.append((lo, b0, hi, py0))
                if b1 > py1:
                    nxt.append((lo, py1, hi, b1))
            pieces = nxt
        for q in pieces:
            rd.slab(M['asphalt'], *q, Z0, Z1)
        placed.append((x0, y0, x1, y1))

    # perimeter loop (width 4)
    road(3, 3, 97, 7)
    road(3, 63, 97, 67)
    road(3, 7, 7, 63)
    road(93, 7, 97, 63)
    # internal grid (width 3)
    road(7, 24.5, 93, 27.5)        # H1
    road(17.5, 45.5, 93, 48.5)     # H2
    road(17.5, 24.5, 20.5, 63)     # V1
    road(46.5, 24.5, 49.5, 63)     # V2
    road(80.5, 24.5, 83.5, 63)     # V3
    rd.object()

    ln = Builder('Road_Markings')
    LZ0, LZ1 = Z1 + DECAL, Z1 + DECAL + 0.03   # stripes + crosswalks
    # dashed centre lines
    for o, cc, a, bb, _ in ROADS:
        t = a + 3.0
        while t < bb - 3.0:
            x, y = (t + 0.6, cc) if o == 'H' else (cc, t + 0.6)
            if not near_inter(x, y):
                if o == 'H':
                    ln.slab(M['line_white'], x - 0.6, y - 0.08, x + 0.6, y + 0.08, LZ0, LZ1)
                else:
                    ln.slab(M['line_white'], x - 0.08, y - 0.6, x + 0.08, y + 0.6, LZ0, LZ1)
            t += 2.4
    # crosswalk zebras
    d = 3.0
    for ix, iy, arms in INTERS:
        for a in arms:
            for k in range(-2, 3):
                off = k * 0.6
                if a in 'NS':
                    cy = iy + (d if a == 'N' else -d)
                    ln.slab(M['line_white'], ix + off - 0.16, cy - 0.9, ix + off + 0.16, cy + 0.9, LZ0, LZ1)
                else:
                    cx = ix + (d if a == 'E' else -d)
                    ln.slab(M['line_white'], cx - 0.9, iy + off - 0.16, cx + 0.9, iy + off + 0.16, LZ0, LZ1)
    # neighbourhood crossings (east street + west perimeter road)
    for cx, cy, half, o in NB_XWALKS:
        for k in range(-half, half + 1):
            off = k * 0.6
            if o == 'V':
                ln.slab(M['line_white'], cx + off - 0.16, cy - 0.9, cx + off + 0.16, cy + 0.9, LZ0, LZ1)
            else:
                ln.slab(M['line_white'], cx - 0.9, cy + off - 0.16, cx + 0.9, cy + off + 0.16, LZ0, LZ1)
    ln.object()


# ----------------------------------------------------------------------------
# 3. GRASS BLOCKS
# ----------------------------------------------------------------------------
GRASS_TOP = 0.18


def build_grass():
    g = Builder('Grass_Blocks')
    f = Builder('Bank_Lawn')
    # front strip: was the forest, now the bank block
    f.slab(M['grass'], 8.3, 8.3, 54.0, 23.2, 0, GRASS_TOP)
    f.object()
    # neighbourhood lawn
    g.slab(M['grass'], NB_X0, NB_Y0, NB_X1, NB_Y1, 0, GRASS_TOP)
    # solar field
    g.slab(M['grass'], 56.0, 8.3, 91.7, 23.2, 0, GRASS_TOP)
    # hospital block
    g.slab(M['grass'], 21.8, 49.8, 45.2, 61.7, 0, GRASS_TOP)
    # sports block (court is a sunken hole)
    x0, y0, x1, y1 = 21.8, 28.8, 45.2, 44.2
    hx0, hy0, hx1, hy1 = 27.5, 32.5, 39.5, 41.5
    g.slab(M['grass'], x0, y0, x1, hy0, 0, GRASS_TOP)
    g.slab(M['grass'], x0, hy1, x1, y1, 0, GRASS_TOP)
    g.slab(M['grass'], x0, hy0, hx0, hy1, 0, GRASS_TOP)
    g.slab(M['grass'], hx1, hy0, x1, hy1, 0, GRASS_TOP)
    # warehouse block, right-mid block, commercial and housing blocks
    g.slab(M['grass'], 50.8, 28.8, 79.2, 44.2, 0, GRASS_TOP)
    g.slab(M['grass'], 84.8, 28.8, 91.7, 44.2, 0, GRASS_TOP)
    g.slab(M['grass'], 50.8, 49.8, 79.2, 61.7, 0, GRASS_TOP)
    g.slab(M['grass'], 84.8, 49.8, 91.7, 61.7, 0, GRASS_TOP)
    g.object()


# ----------------------------------------------------------------------------
# 4. TREES  (multi-sphere low-poly, linked-data instances)
# ----------------------------------------------------------------------------
def make_tree(a, b_, c):
    t = Builder('tree_proto')
    t.cyl(M['trunk'], (0, 0, 0.6), 0.18, 0.22, 1.2, seg=5)
    t.sphere(M[a], (0, 0, 1.9), (1.15, 1.15, 1.0))
    t.sphere(M[b_], (0.5, 0.3, 2.5), (0.8, 0.8, 0.8))
    t.sphere(M[c], (-0.5, -0.3, 2.4), (0.8, 0.8, 0.8))
    t.sphere(M[a], (0.0, 0.1, 3.0), (0.7, 0.7, 0.65))
    return t.mesh()


TREE_PROTOS = [make_tree('leaf1', 'leaf2', 'leaf3'),
               make_tree('leaf2', 'leaf1', 'leaf1'),
               make_tree('leaf3', 'leaf1', 'leaf2')]


TREE_SCALE = 0.72


def forest(x0, y0, x1, y1, sp=2.2, jit=0.6, skip=0.06, sc=(0.85, 1.35), dry=False):
    sp *= 0.82
    nx, ny = max(1, int((x1 - x0) / sp)), max(1, int((y1 - y0) / sp))
    for i in range(nx):
        for j in range(ny):
            if random.random() < skip:
                continue
            x = x0 + (i + 0.5) * (x1 - x0) / nx + random.uniform(-jit, jit)
            y = y0 + (j + 0.5) * (y1 - y0) / ny + random.uniform(-jit, jit)
            s = random.uniform(*sc) * TREE_SCALE
            proto = random.choice(TREE_PROTOS)
            rz = random.uniform(0, 6.28)
            sz = s * random.uniform(0.9, 1.2)
            if not dry:                      # dry = draw the random numbers but plant nothing
                spawn(proto, (x, y, GRASS_TOP - 0.02), (0, 0, rz), (s, s, sz), 'tree')


def build_trees():
    # front forest strip. The old left strip is now a neighbourhood block; its forest() call is kept
    # as a dry run so every other tree / car keeps exactly the position it had before.
    forest(9.0, 24.0, 15.5, 61.0, sp=2.1, dry=True)
    forest(9.0, 9.0, 53.5, 23.0, sp=2.1, jit=0.7, dry=True)     # old front forest -> now the bank
    # around the sports court
    forest(22.5, 41.8, 44.5, 43.8, sp=2.3)
    forest(22.5, 29.6, 44.5, 31.8, sp=2.3)
    forest(22.5, 32.2, 26.8, 41.6, sp=2.3)
    forest(40.2, 32.2, 44.5, 41.6, sp=2.3)
    # hospital surroundings and warehouse back-yard
    forest(22.5, 50.4, 27.0, 52.0, sp=2.4, skip=0.3)
    forest(42.0, 60.0, 44.8, 61.5, sp=2.4, skip=0.2)
    # scattered street trees on the housing block
    forest(85.2, 50.2, 86.5, 61.4, sp=3.0, skip=0.4, sc=(0.6, 0.8))


# ----------------------------------------------------------------------------
# 4b. LEFT-SIDE NEIGHBOURHOODS  (replaces the old left forest strip)
#     3 neighbourhoods x 2 houses. Every house has its own picket fence + gate,
#     path, mailbox, flower beds, back garden (pool / patio / veg beds) and trees.
#     Open green pockets with a footpath, bench and trees separate the
#     neighbourhoods, and zebra crossings sit in front of each one.
# ----------------------------------------------------------------------------
class Lot:
    """Local lot frame: +x runs along the street, +y points to the back of the lot, the house front
    is -y. rz = pi/2 -> front faces +X (east street); rz = pi -> front faces +Y (north road)."""

    def __init__(self, b, cx, cy, rz=math.pi / 2):
        self.b, self.cx, self.cy, self.rz = b, cx, cy, rz

    def pt(self, lx, ly, z=0.0):
        c, s_ = math.cos(self.rz), math.sin(self.rz)
        return (self.cx + lx * c - ly * s_, self.cy + lx * s_ + ly * c, z)

    def box(self, mat, lx, ly, z0, sx, sy, sz):
        self.b.box(mat, (self.cx, self.cy, 0.0), (sx, sy, sz), rot=(0, 0, self.rz),
                   off=(lx, ly, z0 + sz / 2))

    def cyl(self, mat, lx, ly, z0, r1, r2, h, seg=8):
        self.b.cyl(mat, (self.cx, self.cy, 0.0), r1, r2, h, seg=seg, rot=(0, 0, self.rz),
                   off=(lx, ly, z0 + h / 2))

    def ball(self, mat, lx, ly, zc, r):
        self.b.sphere(mat, self.pt(lx, ly, zc), (r, r, r * 0.85))

    def roof(self, mat, lx, ly, z0, w, d, h, ridge='y', ov=0.25):
        bm = self.b.bm
        a, c = w / 2 + ov, d / 2 + ov
        if ridge == 'y':      # gable faces the street
            P = [(-a, -c, 0), (a, -c, 0), (a, c, 0), (-a, c, 0), (0, -c, h), (0, c, h)]
            F = ((0, 3, 2, 1), (1, 2, 5, 4), (0, 4, 5, 3), (0, 1, 4), (3, 5, 2))
        else:                 # ridge runs along the street
            P = [(-a, -c, 0), (a, -c, 0), (a, c, 0), (-a, c, 0), (-a, 0, h), (a, 0, h)]
            F = ((0, 3, 2, 1), (0, 1, 5, 4), (2, 3, 4, 5), (0, 4, 3), (1, 2, 5))
        v = [bm.verts.new(self.pt(lx + p[0], ly + p[1], z0 + p[2])) for p in P]
        faces = [bm.faces.new([v[i] for i in f]) for f in F]
        bmesh.ops.recalc_face_normals(bm, faces=faces)
        idx = self.b._slot(mat)
        for f in faces:
            f.material_index = idx

    def fence_x(self, ly, xa, xb, gate=None, h=0.7):
        """Picket fence running along the street direction at depth ly (optional gate gap)."""
        segs = [(xa, xb)] if gate is None else [(xa, gate[0]), (gate[1], xb)]
        for a, b_ in segs:
            length = b_ - a
            if length < 0.05:
                continue
            m = (a + b_) / 2
            self.box(M['fence_white'], m, ly, GRASS_TOP + 0.15, length, 0.05, 0.06)
            self.box(M['fence_white'], m, ly, GRASS_TOP + 0.45, length, 0.05, 0.06)
            n = max(1, round(length / 0.3))
            for i in range(n):
                self.box(M['fence_white'], a + (i + 0.5) * length / n, ly, GRASS_TOP, 0.1, 0.04, h)

    def fence_y(self, lx, ya, yb, h=0.7):
        """Picket fence running front -> back at lateral position lx."""
        length, m = yb - ya, (ya + yb) / 2
        self.box(M['fence_white'], lx, m, GRASS_TOP + 0.15, 0.05, length, 0.06)
        self.box(M['fence_white'], lx, m, GRASS_TOP + 0.45, 0.05, length, 0.06)
        n = max(1, round(length / 0.3))
        for i in range(n):
            self.box(M['fence_white'], lx, ya + (i + 0.5) * length / n, GRASS_TOP, 0.04, 0.1, h)


def nb_tree(x, y, s, rng):
    spawn(rng.choice(TREE_PROTOS), (x, y, GRASS_TOP - 0.02), (0, 0, rng.uniform(0, 6.28)),
          (s, s, s * rng.uniform(0.95, 1.15)), 'tree')


# ----------------------------------------------------------------------------
# 4d. HOUSE INTERIORS  (one house at a time)
#     House ids: 1-6 = west block, south -> north (2 per neighbourhood);
#                7-12 = back row behind the supermarket, west -> east.
#     A designed house gets hollow walls, a wood floor and furniture. Everything above CUT_H
#     (upper walls + roof + chimney) is a separate object 'House_NN_Top' -> a dollhouse cutaway.
#     INTERIOR_CUTAWAY = True hides that object; click its eye icon (or set False) to close the house.
#
#     CAMERA-FRIENDLY: each designed house also gets
#       - a real doorway + separate door object 'House_NN_Door' (hinge origin, swings outward,
#         driven by the custom property ["open_deg"]: 0 = closed, 90 = wide open)
#       - framed windows with a transparent glass pane
#       - porch stairs flush with the threshold
#       - a warm interior point light 'House_NN_Light'
# ----------------------------------------------------------------------------
INTERIOR_CUTAWAY = False
CUT_H = 0.95                     # cutaway height above ground (windows start exactly here)
DOOR_OPEN_DEG = 75               # 0 = closed, 90 = wide open (animate the 'open_deg' property on House_NN_Door)
DOOR_HALF = 0.35                 # half width of the doorway
DOOR_H = 1.30                    # doorway height above the threshold (G+0.30 .. G+1.60)
INTERIOR_LIGHTS = True           # one warm point light inside every furnished house
INTERIOR_LIGHT_W = 120
HOUSE_INTERIORS = {}             # house id -> function(ctx)


def _segs(a, b, ops, za, zb):
    """Rectangles (u0, u1, v0, v1) left of the strip [a,b] x [za,zb] after cutting openings (u0, u1, v0, v1)."""
    pts = sorted({a, b} | {min(max(o[0], a), b) for o in ops} | {min(max(o[1], a), b) for o in ops})
    out = []
    for u0, u1 in zip(pts, pts[1:]):
        if u1 - u0 < 1e-4:
            continue
        m = (u0 + u1) / 2
        hit = [o for o in ops if o[0] < m < o[1]]
        if not hit:
            out.append((u0, u1, za, zb))
            continue
        lo, hi = min(o[2] for o in hit), max(o[3] for o in hit)
        if lo > za:
            out.append((u0, u1, za, min(lo, zb)))
        if hi < zb:
            out.append((u0, u1, max(hi, za), zb))
    return out


def wall_x(L, mat, ly, t, xa, xb, za, zb, ops=()):
    """Wall running along the lot's x axis at depth ly (thickness t) with openings (x0, x1, z0, z1)."""
    for u0, u1, v0, v1 in _segs(xa, xb, ops, za, zb):
        L.box(mat, (u0 + u1) / 2, ly, v0, u1 - u0, t, v1 - v0)


def wall_y(L, mat, lx, t, ya, yb, za, zb, ops=()):
    """Wall running front -> back at lateral position lx with openings (y0, y1, z0, z1)."""
    for u0, u1, v0, v1 in _segs(ya, yb, ops, za, zb):
        L.box(mat, lx, (u0 + u1) / 2, v0, t, u1 - u0, v1 - v0)


class HouseCtx:
    """Everything an interior function needs. Local frame: x along the street, y front (-) -> back (+)."""
    T_OUT, T_IN = 0.08, 0.04            # outer wall layer (house colour) + inner liner (interior paint)

    def __init__(self, hid, b, L, style, w, d, h, yf, dx):
        self.id, self.b, self.L, self.style = hid, b, L, style
        self.w, self.d, self.h, self.yf, self.dx = w, d, h, yf, dx
        self.yb, self.hy = yf + d, yf + d / 2
        self.top = Builder('House_%02d_Top' % hid)
        self.Lt = Lot(self.top, L.cx, L.cy, L.rz)
        self.G = GRASS_TOP
        self.t = self.T_OUT + self.T_IN
        self.cut = self.G + CUT_H
        self.FZ = self.G + 0.345                                  # finished floor level
        self.x0, self.x1 = -w / 2 + self.t, w / 2 - self.t        # inner room bounds
        self.y0, self.y1 = yf + self.t, yf + d - self.t
        self.fp = []
        self.chimney_at = None                                    # interiors may move the chimney over their hearth
        self.door = Builder('House_%02d_Door' % hid)              # separate, hinged, animatable door leaf
        self.hs = 1 if dx > 0 else -1                             # hinge side (outer side of the door)

    # --- footprint bookkeeping: warns in the Blender console if two pieces overlap or leave the room
    def item(self, name, cx, cy, sx, sy):
        r = (cx - sx / 2, cy - sy / 2, cx + sx / 2, cy + sy / 2)
        if r[0] < self.x0 - 0.01 or r[2] > self.x1 + 0.01 or r[1] < self.y0 - 0.01 or r[3] > self.y1 + 0.01:
            print('  [interior %d] %s sticks out of the room' % (self.id, name))
        for n, q in self.fp:
            if r[0] < q[2] - 1e-3 and r[2] > q[0] + 1e-3 and r[1] < q[3] - 1e-3 and r[3] > q[1] + 1e-3:
                print('  [interior %d] %s overlaps %s' % (self.id, name, n))
        self.fp.append((name, r))

    def deco(self, mat, lx, ly, z0, sx, sy, sz):
        """Exterior detail that may straddle the cutaway line: split it between house and Top."""
        c, e = self.cut, 1e-6
        if z0 + sz <= c + e:
            self.L.box(mat, lx, ly, z0, sx, sy, sz)
        elif z0 >= c - e:
            self.Lt.box(mat, lx, ly, z0, sx, sy, sz)
        else:
            self.L.box(mat, lx, ly, z0, sx, sy, c - z0)
            self.Lt.box(mat, lx, ly, c, sx, sy, z0 + sz - c)

    def window(self, kind, pos, side=1, wd=0.7, ht=0.7):
        """Framed window with a transparent pane. kind 'front' = in the front wall at lateral x = pos,
        kind 'side' = in a side wall (side = -1 / +1) at depth y = pos."""
        zb, W = self.G + 0.95, M['white']
        if kind == 'front':
            yw = self.yf + 0.06
            self.deco(W, pos, self.yf - 0.02, zb - 0.05, wd + 0.2, 0.18, 0.05)           # sill
            self.deco(W, pos, yw, zb + ht, wd + 0.12, 0.14, 0.05)                         # header
            for k in (-1, 1):
                self.deco(W, pos + k * (wd / 2 + 0.03), yw, zb, 0.06, 0.14, ht)           # jambs
            self.deco(W, pos, yw, zb, 0.03, 0.05, ht)                                     # mullions
            self.deco(W, pos, yw, zb + ht / 2 - 0.015, wd, 0.05, 0.03)
            self.deco(M['window_glass'], pos, yw, zb, wd, 0.012, ht)
        else:
            xw = side * (self.w / 2 - 0.06)
            self.deco(W, side * (self.w / 2 + 0.02), pos, zb - 0.05, 0.18, wd + 0.2, 0.05)
            self.deco(W, xw, pos, zb + ht, 0.14, wd + 0.12, 0.05)
            for k in (-1, 1):
                self.deco(W, xw, pos + k * (wd / 2 + 0.03), zb, 0.14, 0.06, ht)
            self.deco(W, xw, pos, zb, 0.05, 0.03, ht)
            self.deco(W, xw, pos, zb + ht / 2 - 0.015, 0.05, wd, 0.03)
            self.deco(M['window_glass'], xw, pos, zb, 0.012, wd, ht)

    def part_x(self, ly, xa, xb, doors=()):
        """Interior partition along x (doorways = list of (x0, x1))."""
        wall_x(self.L, M['int_wall'], ly, 0.06, xa, xb, self.G + 0.30, self.cut, [(a, b, -9, 99) for a, b in doors])

    def part_y(self, lx, ya, yb, doors=()):
        wall_y(self.L, M['int_wall'], lx, 0.06, ya, yb, self.G + 0.30, self.cut, [(a, b, -9, 99) for a, b in doors])

    def build_shell(self):
        G, w, yf, yb, dx, hy = self.G, self.w, self.yf, self.yb, self.dx, self.hy
        To, Ti = self.T_OUT, self.T_IN
        DH = DOOR_HALF
        front = [(dx - DH, dx + DH, G + 0.30, G + 0.30 + DOOR_H),        # doorway
                 (-dx - 0.35, -dx + 0.35, G + 0.95, G + 1.65)]           # front window
        side = [(hy - 0.35, hy + 0.35, G + 0.95, G + 1.65)]              # side windows
        wall, liner = M[self.style['wall']], M['int_wall']
        for Lx, za, zb in ((self.L, G + 0.30, self.cut), (self.Lt, self.cut, G + self.h)):
            wall_x(Lx, wall, yf + To / 2, To, -w / 2, w / 2, za, zb, front)
            wall_x(Lx, wall, yb - To / 2, To, -w / 2, w / 2, za, zb)
            wall_x(Lx, liner, yf + To + Ti / 2, Ti, -w / 2 + To, w / 2 - To, za, zb, front)
            wall_x(Lx, liner, yb - To - Ti / 2, Ti, -w / 2 + To, w / 2 - To, za, zb)
            for sx in (-1, 1):
                wall_y(Lx, wall, sx * (w / 2 - To / 2), To, yf + To, yb - To, za, zb, side)
                wall_y(Lx, liner, sx * (w / 2 - To - Ti / 2), Ti, yf + self.t, yb - self.t, za, zb, side)
        self.L.box(M['wood_floor'], (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2, G + 0.30,
                   self.x1 - self.x0, self.y1 - self.y0, 0.04)

        # windows (real openings + frame + transparent glass)
        self.window('front', -dx)
        for sx in (-1, 1):
            self.window('side', hy, sx)

        # door frame, canopy, porch stairs (landing is flush with the threshold)
        yw = yf + 0.06
        for k in (-1, 1):
            self.deco(M['white'], dx + k * (DH + 0.03), yw, G + 0.30, 0.06, 0.14, DOOR_H + 0.06)
        self.deco(M['white'], dx, yw, G + 0.30 + DOOR_H, 2 * DH + 0.12, 0.14, 0.06)
        self.deco(M['trim'], dx, yf - 0.4, G + 1.8, 1.3, 0.8, 0.08)
        for sx in (-0.62, 0.62):
            self.deco(M['white'], dx + sx, yf - 0.72, G, 0.06, 0.06, 1.8)
        self.deco(M['concrete'], dx, yf - 0.275, G, 1.1, 0.55, 0.30)
        self.deco(M['concrete'], dx, yf - 0.75, G, 1.1, 0.40, 0.15)

    def finish(self):
        st, G, s = self.style, self.G, self.hs
        span = self.w if st['ridge'] == 'y' else self.d
        self.Lt.roof(M[st['roof']], 0, self.hy, G + self.h, self.w, self.d, span / 2 * 0.7, st['ridge'])
        if st['chimney']:
            chx, chy = self.chimney_at or (0.9, self.hy + self.d * 0.2)
            self.Lt.box(M['brick_orange'], chx, chy, G + self.h, 0.4, 0.4, 1.5)
            self.Lt.box(M['dark_grey'], chx, chy, G + self.h + 1.5, 0.5, 0.5, 0.08)
        ob = self.top.object()
        if INTERIOR_CUTAWAY:
            ob.hide_viewport = True
            ob.hide_render = True

        # ---- door leaf: its own object, origin on the hinge, swings OUTWARD, driven by 'open_deg'
        d, wdt = self.door, 2 * DOOR_HALF - 0.02
        cxl, hh = -s * wdt / 2, DOOR_H - 0.03
        d.box(M['brown'], (cxl, 0, G + 0.31 + hh / 2), (wdt, 0.05, hh))
        for zc in (G + 0.75, G + 1.25):
            for sy in (-0.03, 0.03):
                d.box(M['wood_dark'], (cxl, sy, zc), (wdt - 0.22, 0.012, 0.40))
        for sy in (-0.055, 0.055):
            d.box(M['metal'], (-s * (wdt - 0.08), sy, G + 0.95), (0.04, 0.05, 0.04))
        dob = d.object()
        base = self.L.rz
        dob.location = self.L.pt(self.dx + s * (DOOR_HALF - 0.01), self.yf + 0.06, 0.0)
        dob['open_deg'] = float(DOOR_OPEN_DEG)
        # geometry for the camera rig (read back by the Shorts camera script)
        for k, v in (('lot_cx', self.L.cx), ('lot_cy', self.L.cy), ('lot_rz', self.L.rz), ('house_w', self.w),
                     ('house_d', self.d), ('house_yf', self.yf), ('house_dx', self.dx)):
            dob[k] = float(v)
        dob.rotation_euler = (0, 0, base + s * math.radians(DOOR_OPEN_DEG))
        try:
            drv = dob.driver_add('rotation_euler', 2).driver
            drv.type = 'SCRIPTED'
            v = drv.variables.new()
            v.name, v.type = 'o', 'SINGLE_PROP'
            v.targets[0].id = dob
            v.targets[0].data_path = '["open_deg"]'
            drv.expression = '%.6f + (%d) * radians(o)' % (base, s)
        except Exception as e:
            print('door driver skipped:', e)

        # ---- interior light
        if INTERIOR_LIGHTS:
            ld = bpy.data.lights.new('House_%02d_Light' % self.id, 'POINT')
            ld.energy, ld.color, ld.shadow_soft_size = INTERIOR_LIGHT_W, (1.0, 0.88, 0.70), 0.15
            lo = bpy.data.objects.new('House_%02d_Light' % self.id, ld)
            lo.location = self.L.pt(0, self.hy, G + self.h - 0.4)
            COLL.objects.link(lo)


def interior(hid):
    def reg(fn):
        HOUSE_INTERIORS[hid] = fn
        return fn
    return reg


# ---------------------------------------------------------------------------
# HOUSE 1  -  blue cottage (west block, south end).  Living room + kitchen in front,
#             bedroom and bathroom behind.
# ---------------------------------------------------------------------------
@interior(1)
def interior_house_1(c):
    L, FZ, G = c.L, c.FZ, c.G
    x0, x1, y0, y1 = c.x0, c.x1, c.y0, c.y1
    yp, xs = y1 - 1.15, 0.35                                  # partition line, bedroom | bathroom split
    c.part_x(yp, x0, x1, doors=[(-0.30, 0.25), (0.55, 1.0)])
    c.part_y(xs, yp, y1)
    # floors: tile in kitchen + bathroom
    L.box(M['tile_white'], (0.1 + x1) / 2, (y0 + yp) / 2, G + 0.30, x1 - 0.1, yp - y0, 0.045)
    L.box(M['tile_white'], (xs + 0.03 + x1) / 2, (yp + y1) / 2, G + 0.30, x1 - xs - 0.03, y1 - yp, 0.045)

    # ---- living room (left front)
    L.box(M['rug_red'], x0 + 0.75, y0 + 0.93, FZ, 1.0, 0.95, 0.015)
    sx_, sy_ = x0 + 0.25, y0 + 0.93
    c.item('sofa', sx_, sy_, 0.5, 0.9)
    L.box(M['fabric_teal'], sx_, sy_, FZ, 0.5, 0.9, 0.16)                       # base
    L.box(M['fabric_teal'], x0 + 0.06, sy_, FZ + 0.16, 0.12, 0.9, 0.30)         # back
    for k in (-1, 1):
        L.box(M['fabric_teal'], sx_, sy_ + k * 0.39, FZ + 0.16, 0.5, 0.12, 0.20)   # arms
        L.box(M['fabric_teal_l'], sx_ + 0.06, sy_ + k * 0.19, FZ + 0.16, 0.34, 0.34, 0.08)
    L.box(M['fabric_mustard'], x0 + 0.2, sy_ - 0.25, FZ + 0.24, 0.1, 0.2, 0.2)    # scatter cushion
    c.item('coffee table', x0 + 0.95, sy_, 0.36, 0.55)
    L.box(M['wood_dark'], x0 + 0.95, sy_, FZ + 0.14, 0.36, 0.55, 0.04)
    for ax in (-1, 1):
        for ay in (-1, 1):
            L.box(M['wood_dark'], x0 + 0.95 + ax * 0.15, sy_ + ay * 0.23, FZ, 0.04, 0.04, 0.14)
    L.box(M['red'], x0 + 0.95, sy_ + 0.1, FZ + 0.18, 0.14, 0.18, 0.03)            # book
    L.cyl(M['white'], x0 + 0.95, sy_ - 0.12, FZ + 0.18, 0.04, 0.035, 0.06)        # mug
    c.item('armchair', -0.12, y0 + 0.22, 0.4, 0.4)
    L.box(M['fabric_mustard'], -0.12, y0 + 0.22, FZ, 0.4, 0.4, 0.14)
    L.box(M['fabric_mustard'], -0.12, y0 + 0.06, FZ + 0.14, 0.4, 0.08, 0.28)
    for k in (-1, 1):
        L.box(M['fabric_mustard'], -0.12 + k * 0.17, y0 + 0.24, FZ + 0.14, 0.06, 0.36, 0.1)
    c.item('plant', x0 + 0.15, y0 + 0.15, 0.22, 0.22)
    L.cyl(M['crate'], x0 + 0.15, y0 + 0.15, FZ, 0.1, 0.08, 0.16)
    L.ball(M['green_c'], x0 + 0.15, y0 + 0.15, FZ + 0.3, 0.14)
    L.ball(M['hedge'], x0 + 0.15, y0 + 0.15, FZ + 0.42, 0.1)

    # ---- kitchen (right front): sink run under the window, fridge, stove, counter
    c.item('sink counter', 0.6, y0 + 0.16, 0.8, 0.32)
    L.box(M['white'], 0.6, y0 + 0.16, FZ, 0.8, 0.32, 0.5)
    L.box(M['counter_top'], 0.6, y0 + 0.16, FZ + 0.5, 0.84, 0.36, 0.04)
    L.box(M['metal'], 0.4, y0 + 0.16, FZ + 0.535, 0.3, 0.2, 0.02)                 # basin
    L.cyl(M['metal'], 0.4, y0 + 0.05, FZ + 0.54, 0.02, 0.02, 0.16)                # tap
    for hx in (0.4, 0.8):
        L.box(M['metal'], hx, y0 + 0.33, FZ + 0.35, 0.12, 0.02, 0.03)
    c.item('fridge', x1 - 0.19, y0 + 0.19, 0.36, 0.36)
    L.box(M['white'], x1 - 0.19, y0 + 0.19, FZ, 0.36, 0.36, 0.95)
    L.box(M['metal'], x1 - 0.06, y0 + 0.38, FZ + 0.55, 0.03, 0.03, 0.28)
    c.item('stove', x1 - 0.18, y0 + 0.62, 0.34, 0.46)
    L.box(M['dark_grey'], x1 - 0.18, y0 + 0.62, FZ, 0.34, 0.46, 0.5)
    L.box(M['charcoal'], x1 - 0.18, y0 + 0.62, FZ + 0.5, 0.34, 0.46, 0.03)
    for bx in (-0.08, 0.08):
        for by in (-0.1, 0.1):
            L.cyl(M['metal'], x1 - 0.18 + bx, y0 + 0.62 + by, FZ + 0.53, 0.05, 0.05, 0.02)
    c.item('counter', x1 - 0.17, y0 + 1.12, 0.34, 0.5)
    L.box(M['white'], x1 - 0.17, y0 + 1.12, FZ, 0.34, 0.5, 0.5)
    L.box(M['counter_top'], x1 - 0.17, y0 + 1.12, FZ + 0.5, 0.36, 0.52, 0.04)
    for k, fruit in enumerate(('red', 'orange', 'yellow')):                      # fruit bowl
        L.ball(M[fruit], x1 - 0.17, y0 + 1.04 + k * 0.08, FZ + 0.58, 0.04)

    # ---- bedroom (left back)
    bx_, by_ = x0 + 0.46, y1 - 0.53
    c.item('bed', bx_, by_, 0.92, 1.05)
    L.box(M['brown'], bx_, by_, FZ, 0.92, 1.05, 0.14)
    L.box(M['brown'], bx_, y1 - 0.03, FZ, 0.92, 0.06, 0.42)                       # headboard
    L.box(M['bedding_white'], bx_, by_, FZ + 0.14, 0.86, 0.98, 0.1)
    L.box(M['blue_house'], bx_, y1 - 1.05 + 0.33, FZ + 0.24, 0.88, 0.62, 0.03)    # blanket
    for k in (-1, 1):
        L.box(M['bedding_white'], bx_ + k * 0.21, y1 - 0.2, FZ + 0.24, 0.34, 0.2, 0.07)
    nx_ = bx_ + 0.46 + 0.12                                                       # nightstand beside the bed
    c.item('nightstand', nx_, y1 - 0.14, 0.24, 0.24)
    L.box(M['wood_dark'], nx_, y1 - 0.14, FZ, 0.24, 0.24, 0.3)
    L.cyl(M['white'], nx_, y1 - 0.14, FZ + 0.3, 0.04, 0.04, 0.08)
    L.cyl(M['lamp'], nx_, y1 - 0.14, FZ + 0.38, 0.09, 0.06, 0.1)                  # glowing bedside lamp
    c.item('wardrobe', 0.04, y1 - 0.17, 0.52, 0.30)
    L.box(M['brown'], 0.04, y1 - 0.17, FZ, 0.52, 0.30, 1.1)
    L.box(M['wood_dark'], 0.04, y1 - 0.325, FZ + 0.05, 0.02, 0.01, 1.0)
    for k in (-1, 1):
        L.box(M['metal'], 0.04 + k * 0.05, y1 - 0.33, FZ + 0.55, 0.025, 0.02, 0.1)

    # ---- bathroom (right back)
    c.item('shower', x1 - 0.29, y1 - 0.29, 0.54, 0.54)
    L.box(M['tile_blue'], x1 - 0.29, y1 - 0.29, FZ, 0.54, 0.54, 0.05)
    L.box(M['light_blue'], x1 - 0.54, y1 - 0.27, FZ, 0.02, 0.54, 0.9)             # glass panels
    L.box(M['light_blue'], x1 - 0.27, y1 - 0.54, FZ, 0.54, 0.02, 0.9)
    L.cyl(M['metal'], x1 - 0.06, y1 - 0.06, FZ + 0.05, 0.02, 0.02, 1.0)
    c.item('toilet', 0.66, y1 - 0.2, 0.26, 0.34)
    L.box(M['white'], 0.66, y1 - 0.17, FZ, 0.2, 0.24, 0.2)
    L.box(M['white'], 0.66, y1 - 0.18, FZ + 0.2, 0.24, 0.26, 0.03)
    L.box(M['white'], 0.66, y1 - 0.07, FZ + 0.2, 0.26, 0.1, 0.3)
    c.item('vanity', x1 - 0.16, yp + 0.32, 0.28, 0.4)
    L.box(M['white'], x1 - 0.16, yp + 0.32, FZ, 0.28, 0.4, 0.45)
    L.box(M['metal'], x1 - 0.16, yp + 0.32, FZ + 0.45, 0.3, 0.42, 0.03)
    L.cyl(M['metal'], x1 - 0.06, yp + 0.32, FZ + 0.48, 0.02, 0.02, 0.14)
    L.box(M['fabric_mustard'], 0.78, yp + 0.3, FZ, 0.4, 0.25, 0.012)              # bath mat



# ---------------------------------------------------------------------------
# HOUSE 2  -  cream family house (west block, south end, next to house 1).
#             Kitchen + dining + living with a fireplace under the chimney, bathroom in the
#             front-left corner, parents' room and kid's room behind.
# ---------------------------------------------------------------------------
@interior(2)
def interior_house_2(c):
    L, FZ, G = c.L, c.FZ, c.G
    x0, x1, y0, y1 = c.x0, c.x1, c.y0, c.y1
    yp, xs = y1 - 1.15, 0.05                                  # back-zone partition, parents | kid split
    bx, by = x0 + 0.9, y0 + 0.95                              # bathroom east / north walls
    c.part_x(yp, x0, x1, doors=[(x0 + 1.0, 0.0), (0.2, 0.65)])
    c.part_y(xs, yp, y1)
    c.part_y(bx, y0, by, doors=[(y0 + 0.1, y0 + 0.6)])
    c.part_x(by, x0, bx)
    c.chimney_at = (1.1, yp - 0.1)                            # chimney sits right above the hearth
    L.box(M['tile_white'], (x0 + bx) / 2, (y0 + by) / 2, G + 0.30, bx - x0, by - y0, 0.045)
    L.box(M['tile_white'], (bx + 0.03 + 0.4) / 2, y0 + 0.3, G + 0.30, 0.4 - bx - 0.03, 0.6, 0.045)

    # ---- bathroom (front left)
    c.item('shower', x0 + 0.24, y0 + 0.24, 0.46, 0.46)
    L.box(M['tile_blue'], x0 + 0.24, y0 + 0.24, FZ, 0.46, 0.46, 0.05)
    L.box(M['light_blue'], x0 + 0.47, y0 + 0.24, FZ, 0.02, 0.46, 0.9)
    L.box(M['light_blue'], x0 + 0.24, y0 + 0.47, FZ, 0.46, 0.02, 0.9)
    L.cyl(M['metal'], x0 + 0.06, y0 + 0.06, FZ + 0.05, 0.02, 0.02, 1.0)
    c.item('toilet', x0 + 0.17, y0 + 0.78, 0.34, 0.26)
    L.box(M['white'], x0 + 0.16, y0 + 0.78, FZ, 0.24, 0.2, 0.2)
    L.box(M['white'], x0 + 0.17, y0 + 0.78, FZ + 0.2, 0.26, 0.24, 0.03)
    L.box(M['white'], x0 + 0.07, y0 + 0.78, FZ + 0.2, 0.1, 0.26, 0.3)
    c.item('vanity', x0 + 0.65, y0 + 0.79, 0.38, 0.28)
    L.box(M['white'], x0 + 0.65, y0 + 0.79, FZ, 0.38, 0.28, 0.45)
    L.box(M['metal'], x0 + 0.65, y0 + 0.79, FZ + 0.45, 0.4, 0.3, 0.03)
    L.cyl(M['metal'], x0 + 0.65, y0 + 0.9, FZ + 0.48, 0.02, 0.02, 0.14)
    L.box(M['fabric_mustard'], x0 + 0.66, y0 + 0.4, FZ, 0.3, 0.2, 0.012)            # bath mat

    # ---- kitchen along the front wall (left of the door) + fridge in the corner
    c.item('sink counter', -0.23, y0 + 0.16, 0.4, 0.32)
    L.box(M['white'], -0.23, y0 + 0.16, FZ, 0.4, 0.32, 0.5)
    L.box(M['counter_top'], -0.23, y0 + 0.16, FZ + 0.5, 0.44, 0.36, 0.04)
    L.box(M['metal'], -0.23, y0 + 0.16, FZ + 0.535, 0.24, 0.18, 0.02)
    L.cyl(M['metal'], -0.23, y0 + 0.05, FZ + 0.54, 0.02, 0.02, 0.16)
    c.item('stove', 0.14, y0 + 0.2, 0.34, 0.4)
    L.box(M['dark_grey'], 0.14, y0 + 0.2, FZ, 0.34, 0.4, 0.5)
    L.box(M['charcoal'], 0.14, y0 + 0.2, FZ + 0.5, 0.34, 0.4, 0.03)
    for ax in (-0.08, 0.08):
        for ay in (-0.08, 0.08):
            L.cyl(M['metal'], 0.14 + ax, y0 + 0.2 + ay, FZ + 0.53, 0.05, 0.05, 0.02)
    c.item('fridge', x1 - 0.19, y0 + 0.19, 0.36, 0.36)
    L.box(M['white'], x1 - 0.19, y0 + 0.19, FZ, 0.36, 0.36, 0.95)
    L.box(M['metal'], x1 - 0.06, y0 + 0.38, FZ + 0.55, 0.03, 0.03, 0.28)

    # ---- dining table + two chairs
    c.item('dining table', 0.0, y0 + 0.95, 0.44, 0.44)
    L.cyl(M['wood_dark'], 0.0, y0 + 0.95, FZ, 0.04, 0.04, 0.3)
    L.cyl(M['wood_dark'], 0.0, y0 + 0.95, FZ + 0.3, 0.22, 0.22, 0.04, seg=10)
    L.cyl(M['white'], 0.0, y0 + 0.95, FZ + 0.34, 0.07, 0.06, 0.1)                   # vase
    L.ball(M['pink'], 0.0, y0 + 0.95, FZ + 0.5, 0.05)
    for name, (qx, qy) in (('chair E', (0.38, y0 + 0.95)), ('chair S', (0.0, y0 + 0.58))):
        c.item(name, qx, qy, 0.2, 0.2)
        L.box(M['wood_dark'], qx, qy, FZ + 0.14, 0.2, 0.2, 0.04)
        for ax in (-1, 1):
            for ay in (-1, 1):
                L.box(M['wood_dark'], qx + ax * 0.08, qy + ay * 0.08, FZ, 0.03, 0.03, 0.14)
    L.box(M['wood_dark'], 0.47, 0.0 + y0 + 0.95, FZ + 0.18, 0.03, 0.2, 0.22)       # chair E back
    L.box(M['wood_dark'], 0.0, y0 + 0.67, FZ + 0.18, 0.2, 0.03, 0.22)             # chair S back

    # ---- living area: rug, loveseat on the right wall, coffee table, fireplace
    L.box(M['rug_red'], 0.85, y0 + 0.82, FZ, 0.9, 0.9, 0.015)
    sx_, sy_ = x1 - 0.25, y0 + 0.82
    c.item('loveseat', sx_, sy_, 0.5, 0.62)
    L.box(M['fabric_rust'], sx_, sy_, FZ, 0.5, 0.62, 0.16)
    L.box(M['fabric_rust'], x1 - 0.06, sy_, FZ + 0.16, 0.12, 0.62, 0.30)
    for k in (-1, 1):
        L.box(M['fabric_rust'], sx_, sy_ + k * 0.26, FZ + 0.16, 0.5, 0.1, 0.2)
    L.box(M['fabric_grey'], sx_ + 0.04, sy_, FZ + 0.16, 0.34, 0.4, 0.08)
    L.box(M['fabric_mustard'], x1 - 0.2, sy_ - 0.12, FZ + 0.24, 0.1, 0.18, 0.18)
    c.item('coffee table', 0.68, y0 + 0.82, 0.3, 0.5)
    L.box(M['wood_dark'], 0.68, y0 + 0.82, FZ + 0.14, 0.3, 0.5, 0.04)
    for ax in (-1, 1):
        for ay in (-1, 1):
            L.box(M['wood_dark'], 0.68 + ax * 0.12, y0 + 0.82 + ay * 0.21, FZ, 0.04, 0.04, 0.14)
    L.box(M['blue_bld'], 0.68, y0 + 0.9, FZ + 0.18, 0.14, 0.18, 0.03)               # magazine

    fx, fy = 1.1, yp - 0.14
    c.item('fireplace', fx, fy, 0.5, 0.22)
    L.box(M['brick_orange'], fx, fy, FZ, 0.5, 0.22, 0.55)
    L.box(M['brick_orange'], fx, fy + 0.03, FZ + 0.55, 0.34, 0.16, 0.4)            # chimney breast
    L.box(M['wood_dark'], fx, fy - 0.01, FZ + 0.55, 0.56, 0.26, 0.04)               # mantel
    L.box(M['charcoal'], fx, fy - 0.115, FZ + 0.05, 0.26, 0.02, 0.26)               # firebox
    L.box(M['ember'], fx, fy - 0.1, FZ + 0.06, 0.18, 0.05, 0.07)                    # glowing embers
    L.box(M['wood_dark'], fx - 0.06, fy - 0.1, FZ + 0.1, 0.1, 0.04, 0.04)           # logs
    L.box(M['wood_dark'], fx + 0.06, fy - 0.1, FZ + 0.1, 0.1, 0.04, 0.04)
    L.box(M['white'], fx - 0.15, fy - 0.01, FZ + 0.59, 0.07, 0.07, 0.14)            # mantel decor
    L.ball(M['green_c'], fx + 0.15, fy - 0.01, FZ + 0.66, 0.06)

    # ---- parents' room (left back)
    bx_, by_ = x0 + 0.46, y1 - 0.53
    c.item('double bed', bx_, by_, 0.92, 1.05)
    L.box(M['brown'], bx_, by_, FZ, 0.92, 1.05, 0.14)
    L.box(M['brown'], bx_, y1 - 0.03, FZ, 0.92, 0.06, 0.42)
    L.box(M['bedding_white'], bx_, by_, FZ + 0.14, 0.86, 0.98, 0.1)
    L.box(M['rug_red'], bx_, y1 - 1.05 + 0.33, FZ + 0.24, 0.88, 0.62, 0.03)         # quilt
    for k in (-1, 1):
        L.box(M['bedding_white'], bx_ + k * 0.21, y1 - 0.2, FZ + 0.24, 0.34, 0.2, 0.07)
    nx_ = bx_ + 0.46 + 0.12
    c.item('nightstand', nx_, y1 - 0.14, 0.24, 0.24)
    L.box(M['wood_dark'], nx_, y1 - 0.14, FZ, 0.24, 0.24, 0.3)
    L.cyl(M['white'], nx_, y1 - 0.14, FZ + 0.3, 0.04, 0.04, 0.08)
    L.cyl(M['lamp'], nx_, y1 - 0.14, FZ + 0.38, 0.09, 0.06, 0.1)
    L.box(M['fabric_teal_l'], bx_ + 0.05, yp + 0.3, FZ, 0.6, 0.35, 0.015)           # bedside rug

    # ---- kid's room (right back): bed on the right wall, desk, toy chest, play rug
    kx = x1 - 0.3
    c.item('kid bed', kx, y1 - 0.52, 0.6, 1.04)
    L.box(M['wood_dark'], kx, y1 - 0.52, FZ, 0.6, 1.04, 0.12)
    L.box(M['wood_dark'], kx, y1 - 0.03, FZ, 0.6, 0.06, 0.36)
    L.box(M['bedding_white'], kx, y1 - 0.52, FZ + 0.12, 0.56, 0.98, 0.08)
    L.box(M['shelter_blue'], kx, y1 - 0.75, FZ + 0.2, 0.58, 0.55, 0.03)             # blanket
    L.box(M['bedding_white'], kx, y1 - 0.17, FZ + 0.2, 0.34, 0.2, 0.07)
    L.ball(M['brown'], kx + 0.12, y1 - 0.38, FZ + 0.27, 0.07)                       # teddy
    L.ball(M['brown'], kx + 0.12, y1 - 0.38, FZ + 0.36, 0.05)
    c.item('desk', 0.35, y1 - 0.17, 0.5, 0.3)
    L.box(M['brown'], 0.35, y1 - 0.17, FZ + 0.36, 0.5, 0.3, 0.03)
    for ax in (-1, 1):
        L.box(M['brown'], 0.35 + ax * 0.22, y1 - 0.17, FZ, 0.03, 0.26, 0.36)
    L.box(M['red'], 0.25, y1 - 0.17, FZ + 0.39, 0.12, 0.16, 0.03)                   # book
    L.cyl(M['lamp'], 0.5, y1 - 0.12, FZ + 0.39, 0.05, 0.03, 0.08)                   # desk lamp
    c.item('desk chair', 0.35, y1 - 0.47, 0.22, 0.22)
    L.box(M['fabric_mustard'], 0.35, y1 - 0.47, FZ + 0.18, 0.2, 0.2, 0.04)
    L.cyl(M['metal'], 0.35, y1 - 0.47, FZ, 0.02, 0.02, 0.18)
    L.box(M['fabric_mustard'], 0.35, y1 - 0.37, FZ + 0.22, 0.2, 0.03, 0.2)
    c.item('toy chest', 0.64, y1 - 0.62, 0.22, 0.26)
    L.box(M['crate'], 0.64, y1 - 0.62, FZ, 0.22, 0.26, 0.2)
    L.box(M['yellow'], 0.64, y1 - 0.62, FZ + 0.2, 0.24, 0.28, 0.03)
    L.cyl(M['fabric_teal_l'], 0.38, yp + 0.3, FZ, 0.24, 0.24, 0.015, seg=12)         # play rug
    for k, col in enumerate(('red', 'yellow', 'blue_bld')):
        L.box(M[col], 0.28 + k * 0.1, yp + 0.3 + (k % 2) * 0.06, FZ + 0.015, 0.07, 0.07, 0.07)   # toy blocks


# ---------------------------------------------------------------------------
# HOUSE 3  -  peach garden cottage (west block, middle neighbourhood, first house).
#             Open-plan front: TV nook + sofa + reading armchair, kitchen with a
#             breakfast bar and herb shelf. Behind: bedroom (left), bathroom with bathtub (right).
#             Door is on the left, front window / sink on the right.
# ---------------------------------------------------------------------------
@interior(3)
def interior_house_3(c):
    L, FZ, G = c.L, c.FZ, c.G
    x0, x1, y0, y1 = c.x0, c.x1, c.y0, c.y1
    yp, xa = y1 - 1.15, x0 + 1.3                              # back-zone partition, bedroom | bathroom split
    c.part_x(yp, x0, x1, doors=[(x0 + 0.08, x0 + 0.44), (x1 - 0.5, x1 - 0.1)])
    c.part_y(xa, yp, y1)
    L.box(M['tile_white'], (xa + 0.03 + x1) / 2, (yp + y1) / 2, G + 0.30, x1 - xa - 0.03, y1 - yp, 0.045)

    # ---- entry: runner rug + coat stand left of the door
    L.box(M['rug_cream'], c.dx, y0 + 0.38, FZ, 0.55, 0.55, 0.012)
    c.item('coat stand', x0 + 0.15, y0 + 0.14, 0.15, 0.15)
    L.cyl(M['wood_dark'], x0 + 0.15, y0 + 0.14, FZ, 0.06, 0.06, 0.03)
    L.cyl(M['wood_dark'], x0 + 0.15, y0 + 0.14, FZ, 0.02, 0.02, 0.95)
    L.box(M['wood_dark'], x0 + 0.15, y0 + 0.14, FZ + 0.9, 0.2, 0.02, 0.02)
    L.box(M['fabric_rust'], x0 + 0.15, y0 + 0.14, FZ + 0.55, 0.1, 0.05, 0.3)        # hanging coat

    # ---- living: TV on a console (front wall), sofa facing it, coffee table, armchair, bookshelf
    sx_ = x1 - 1.53                                                                  # TV / sofa axis
    c.item('tv console', sx_, y0 + 0.17, 0.5, 0.28)
    L.box(M['wood_light'], sx_, y0 + 0.17, FZ, 0.5, 0.28, 0.25)
    L.box(M['wood_dark'], sx_, y0 + 0.315, FZ + 0.05, 0.02, 0.01, 0.15)             # door split
    L.box(M['charcoal'], sx_, y0 + 0.16, FZ + 0.25, 0.46, 0.04, 0.28)                # TV body
    L.box(M['screen'], sx_, y0 + 0.185, FZ + 0.275, 0.40, 0.01, 0.22)               # glowing screen
    L.cyl(M['charcoal'], sx_, y0 + 0.16, FZ + 0.25, 0.04, 0.04, 0.02)               # TV foot

    sy_ = yp - 0.26
    c.item('sofa', sx_, sy_, 1.05, 0.44)
    L.box(M['fabric_sage'], sx_, sy_, FZ, 1.05, 0.44, 0.16)                          # base
    L.box(M['fabric_sage'], sx_, sy_ + 0.17, FZ + 0.16, 1.05, 0.10, 0.30)           # back
    for k in (-1, 1):
        L.box(M['fabric_sage'], sx_ + k * 0.475, sy_ - 0.04, FZ + 0.16, 0.10, 0.36, 0.2)   # arms
        L.box(M['fabric_sage_l'], sx_ + k * 0.23, sy_ - 0.04, FZ + 0.16, 0.44, 0.3, 0.07)  # seat cushions
    L.box(M['fabric_mustard'], sx_ - 0.36, sy_ + 0.06, FZ + 0.23, 0.14, 0.07, 0.14)  # scatter cushion
    L.box(M['rug_red'], sx_ + 0.36, sy_ + 0.08, FZ + 0.23, 0.13, 0.07, 0.13)

    L.box(M['rug_green'], sx_, y0 + 0.72, FZ, 0.95, 0.62, 0.012)                     # living rug
    c.item('coffee table', sx_, y0 + 0.72, 0.46, 0.3)
    L.box(M['wood_light'], sx_, y0 + 0.72, FZ + 0.14, 0.46, 0.3, 0.04)
    for ax in (-1, 1):
        for ay in (-1, 1):
            L.box(M['wood_dark'], sx_ + ax * 0.2, y0 + 0.72 + ay * 0.12, FZ, 0.04, 0.04, 0.14)
    L.cyl(M['white'], sx_ - 0.1, y0 + 0.72, FZ + 0.18, 0.04, 0.035, 0.06)            # mug
    L.box(M['blue_bld'], sx_ + 0.08, y0 + 0.72, FZ + 0.18, 0.16, 0.2, 0.025)         # magazine

    ax_, ay_ = x0 + 0.45, y0 + 0.85
    c.item('armchair', ax_, ay_, 0.38, 0.38)
    L.box(M['fabric_mustard'], ax_, ay_, FZ, 0.38, 0.38, 0.14)
    L.box(M['fabric_mustard'], ax_, ay_ + 0.15, FZ + 0.14, 0.38, 0.08, 0.28)
    for k in (-1, 1):
        L.box(M['fabric_mustard'], ax_ + k * 0.16, ay_ - 0.02, FZ + 0.14, 0.06, 0.34, 0.1)

    c.item('floor lamp', sx_ - 0.65, yp - 0.12, 0.15, 0.15)
    L.cyl(M['metal'], sx_ - 0.65, yp - 0.12, FZ, 0.05, 0.05, 0.02)
    L.cyl(M['metal'], sx_ - 0.65, yp - 0.12, FZ, 0.015, 0.015, 0.8)
    L.cyl(M['lamp'], sx_ - 0.65, yp - 0.12, FZ + 0.78, 0.08, 0.06, 0.12)

    c.item('bookshelf', x0 + 0.1, y0 + 0.65, 0.18, 0.5)
    L.box(M['wood_light'], x0 + 0.1, y0 + 0.65, FZ, 0.18, 0.5, 0.9)
    cols = ('red', 'blue_bld', 'yellow', 'green_c', 'orange', 'pink')
    for r_, zr in enumerate((0.10, 0.34, 0.58)):
        for i in range(5):
            L.box(M[cols[(i + r_ * 2) % len(cols)]], x0 + 0.215, y0 + 0.44 + i * 0.09, FZ + zr, 0.05, 0.065, 0.17)

    # ---- kitchen run on the front wall (right): stove, sink under the window, fridge
    c.item('stove', x1 - 1.08, y0 + 0.2, 0.30, 0.36)
    L.box(M['dark_grey'], x1 - 1.08, y0 + 0.2, FZ, 0.30, 0.36, 0.5)
    L.box(M['charcoal'], x1 - 1.08, y0 + 0.2, FZ + 0.5, 0.30, 0.36, 0.03)
    for bx in (-0.07, 0.07):
        for by in (-0.08, 0.08):
            L.cyl(M['metal'], x1 - 1.08 + bx, y0 + 0.2 + by, FZ + 0.53, 0.04, 0.04, 0.02)
    L.cyl(M['metal'], x1 - 1.08 + 0.07, y0 + 0.28, FZ + 0.55, 0.06, 0.06, 0.07)      # pot on the hob
    c.item('sink counter', x1 - 0.65, y0 + 0.17, 0.5, 0.32)
    L.box(M['white'], x1 - 0.65, y0 + 0.17, FZ, 0.5, 0.32, 0.5)
    L.box(M['counter_top'], x1 - 0.65, y0 + 0.17, FZ + 0.5, 0.52, 0.34, 0.04)
    L.box(M['metal'], x1 - 0.7, y0 + 0.17, FZ + 0.535, 0.26, 0.2, 0.02)
    L.cyl(M['metal'], x1 - 0.7, y0 + 0.05, FZ + 0.54, 0.02, 0.02, 0.16)
    c.item('fridge', x1 - 0.19, y0 + 0.19, 0.36, 0.36)
    L.box(M['white'], x1 - 0.19, y0 + 0.19, FZ, 0.36, 0.36, 0.95)
    L.box(M['metal'], x1 - 0.06, y0 + 0.38, FZ + 0.55, 0.03, 0.03, 0.28)

    # ---- breakfast bar + two stools, herb shelf on the east wall
    bx_, by_ = x1 - 0.62, y0 + 0.8
    c.item('breakfast bar', bx_, by_, 0.76, 0.3)
    L.box(M['white'], bx_, by_, FZ, 0.72, 0.26, 0.5)
    L.box(M['counter_top'], bx_, by_, FZ + 0.5, 0.76, 0.3, 0.04)
    for k, fruit in enumerate(('red', 'orange', 'red')):                              # fruit bowl
        L.ball(M[fruit], bx_ + 0.1 + k * 0.06, by_, FZ + 0.6, 0.04)
    L.cyl(M['wood_dark'], bx_ + 0.14, by_, FZ + 0.54, 0.1, 0.08, 0.04)
    for k in (-1, 1):
        stx = bx_ + k * 0.2
        c.item('stool', stx, y0 + 1.1, 0.16, 0.16)
        L.cyl(M['metal'], stx, y0 + 1.1, FZ, 0.015, 0.015, 0.3)
        L.cyl(M['wood_dark'], stx, y0 + 1.1, FZ + 0.3, 0.075, 0.075, 0.04, seg=8)

    c.item('herb shelf', x1 - 0.1, y0 + 0.8, 0.18, 0.6)
    L.box(M['wood_light'], x1 - 0.1, y0 + 0.8, FZ, 0.18, 0.6, 0.3)
    L.box(M['wood_light'], x1 - 0.1, y0 + 0.8, FZ + 0.3, 0.18, 0.6, 0.03)
    for k in (-1, 0, 1):
        L.cyl(M['terracotta'], x1 - 0.1, y0 + 0.8 + k * 0.2, FZ + 0.33, 0.045, 0.035, 0.08)    # upper pots
        L.ball(M['green_c'], x1 - 0.1, y0 + 0.8 + k * 0.2, FZ + 0.45, 0.06)
        L.cyl(M['terracotta'], x1 - 0.1, y0 + 0.8 + k * 0.2, FZ, 0.045, 0.035, 0.08)           # lower pots
        L.ball(M['hedge'], x1 - 0.1, y0 + 0.8 + k * 0.2, FZ + 0.12, 0.06)

    # ---- bedroom (back left): bed against the divider, door side kept clear
    bd_x, bd_y = xa - 0.04 - 0.42, y1 - 0.53
    c.item('bed', bd_x, bd_y, 0.84, 1.05)
    L.box(M['wood_light'], bd_x, bd_y, FZ, 0.84, 1.05, 0.14)
    L.box(M['wood_light'], bd_x, y1 - 0.03, FZ, 0.84, 0.06, 0.42)                    # headboard
    L.box(M['bedding_white'], bd_x, bd_y, FZ + 0.14, 0.78, 0.98, 0.1)
    L.box(M['fabric_sage'], bd_x, y1 - 1.05 + 0.33, FZ + 0.24, 0.8, 0.62, 0.03)       # blanket
    for k in (-1, 1):
        L.box(M['bedding_white'], bd_x + k * 0.19, y1 - 0.2, FZ + 0.24, 0.32, 0.2, 0.07)
    c.item('nightstand', x0 + 0.17, y1 - 0.14, 0.24, 0.24)
    L.box(M['wood_dark'], x0 + 0.17, y1 - 0.14, FZ, 0.24, 0.24, 0.3)
    L.cyl(M['white'], x0 + 0.17, y1 - 0.14, FZ + 0.3, 0.04, 0.04, 0.08)
    L.cyl(M['lamp'], x0 + 0.17, y1 - 0.14, FZ + 0.38, 0.09, 0.06, 0.1)
    L.box(M['rug_cream'], x0 + 0.4, yp + 0.5, FZ, 0.3, 0.5, 0.012)                  # bedside rug
    c.item('bedroom plant', x0 + 0.15, y1 - 0.5, 0.22, 0.22)
    L.cyl(M['terracotta'], x0 + 0.15, y1 - 0.5, FZ, 0.09, 0.07, 0.14)
    L.ball(M['green_c'], x0 + 0.15, y1 - 0.5, FZ + 0.27, 0.13)

    # ---- bathroom (back right): bathtub along the back wall, toilet in the corner, vanity by the divider
    tx_ = xa + 0.55
    c.item('bathtub', tx_, y1 - 0.23, 1.0, 0.44)
    L.box(M['white'], tx_, y1 - 0.23, FZ, 1.0, 0.44, 0.3)
    L.box(M['light_blue'], tx_, y1 - 0.23, FZ + 0.29, 0.88, 0.32, 0.02)               # bath water
    L.cyl(M['metal'], xa + 0.12, y1 - 0.04, FZ + 0.3, 0.02, 0.02, 0.1)               # tap
    L.box(M['metal'], xa + 0.12, y1 - 0.06, FZ + 0.4, 0.03, 0.06, 0.03)
    c.item('toilet', x1 - 0.16, y1 - 0.18, 0.26, 0.36)
    L.box(M['white'], x1 - 0.16, y1 - 0.24, FZ, 0.22, 0.26, 0.2)
    L.box(M['white'], x1 - 0.16, y1 - 0.24, FZ + 0.2, 0.24, 0.28, 0.03)
    L.box(M['white'], x1 - 0.16, y1 - 0.06, FZ, 0.26, 0.1, 0.38)
    c.item('vanity', xa + 0.2, yp + 0.28, 0.34, 0.4)
    L.box(M['white'], xa + 0.2, yp + 0.28, FZ, 0.34, 0.4, 0.45)
    L.box(M['metal'], xa + 0.2, yp + 0.28, FZ + 0.45, 0.36, 0.42, 0.03)
    L.cyl(M['metal'], xa + 0.12, yp + 0.28, FZ + 0.48, 0.02, 0.02, 0.14)
    L.box(M['fabric_teal_l'], x1 - 0.5, yp + 0.38, FZ, 0.4, 0.25, 0.012)              # bath mat


HOUSE_STYLES = [
    dict(wall='blue_house', roof='roof_grey', ridge='y', yard='pool', chimney=False),
    dict(wall='cream', roof='roof_red', ridge='x', yard='patio', chimney=True),
    dict(wall='wall_peach', roof='roof_brown', ridge='y', yard='veg', chimney=False),
    dict(wall='wall_mint', roof='roof_navy', ridge='x', yard='patio', chimney=True),
    dict(wall='wall_yellow', roof='roof_grey', ridge='y', yard='pool', chimney=False),
    dict(wall='tan', roof='roof_red', ridge='x', yard='veg', chimney=True),
]


def build_lot(b, cx, cy, style, dx, rng, rz=math.pi / 2, depth=NB_D, lot_w=NB_LOT_W, compact=False, house_id=None):
    """One fenced house lot. rz turns the lot so its front faces the street; compact = shallow strip."""
    G = GRASS_TOP
    L = Lot(b, cx, cy, rz)
    hw = lot_w / 2 - 0.04                             # fence line, half width
    fy0, fy1 = -depth / 2 + 0.15, depth / 2 - 0.15    # front / back fence lines
    if compact:
        w, d, h = rng.uniform(2.6, 2.85), rng.uniform(2.3, 2.5), rng.uniform(2.2, 2.5)
        front_yard, ts = 1.15, 0.8
    else:
        w, d, h = rng.uniform(3.0, 3.3), rng.uniform(2.8, 3.1), rng.uniform(2.2, 2.5)
        front_yard, ts = 1.6, 1.0
    yf = fy0 + front_yard                             # front wall
    hy = yf + d / 2                                   # house centre (depth axis)
    yb = yf + d                                       # back wall
    bk = fy1 - yb                                     # back-garden depth

    # --- own fence with a gate in front of the door ---------------------------------
    L.fence_x(fy0, -hw, hw, gate=(dx - 0.5, dx + 0.5))
    L.fence_x(fy1, -hw, hw)
    L.fence_y(-hw, fy0, fy1)
    L.fence_y(hw, fy0, fy1)
    for sx in (-0.5, 0.5):
        L.box(M['fence_white'], dx + sx, fy0, G, 0.14, 0.14, 0.95)

    # --- house -----------------------------------------------------------------------
    L.box(M['wall_light'], 0, hy, G - 0.02, w + 0.08, d + 0.08, 0.32)          # plinth
    if house_id not in HOUSE_INTERIORS:
        L.box(M[style['wall']], 0, hy, G - 0.02, w, d, h + 0.02)
        span = w if style['ridge'] == 'y' else d
        L.roof(M[style['roof']], 0, hy, G + h, w, d, span / 2 * 0.7, style['ridge'])
        if style['chimney']:
            L.box(M['brick_orange'], 0.9, hy + d * 0.2, G + h, 0.4, 0.4, 1.5)
            L.box(M['dark_grey'], 0.9, hy + d * 0.2, G + h + 1.5, 0.5, 0.5, 0.08)

        def front_window(lx):
            L.box(M['white'], lx, yf - 0.02, G + 0.85, 0.9, 0.06, 0.9)
            L.box(M['window'], lx, yf - 0.04, G + 0.95, 0.7, 0.06, 0.7)
            L.box(M['white'], lx, yf - 0.04, G + 0.95, 0.05, 0.08, 0.7)

        front_window(-dx)
        for sx in (-1, 1):                                                         # side windows
            L.box(M['white'], sx * (w / 2 + 0.02), hy, G + 0.85, 0.06, 0.9, 0.9)
            L.box(M['window'], sx * (w / 2 + 0.04), hy, G + 0.95, 0.06, 0.7, 0.7)
        # door, canopy, step
        L.box(M['white'], dx, yf - 0.02, G, 0.85, 0.06, 1.4)
        L.box(M['brown'], dx, yf - 0.04, G, 0.65, 0.06, 1.25)
        L.box(M['trim'], dx, yf - 0.4, G + 1.5, 1.2, 0.7, 0.08)
        for sx in (-0.5, 0.5):
            L.box(M['white'], dx + sx, yf - 0.68, G, 0.06, 0.06, 1.5)
        L.box(M['concrete'], dx, yf - 0.3, G, 1.0, 0.5, 0.08)
    else:                                    # designed house: hollow walls + furniture + cutaway top
        ctx = HouseCtx(house_id, b, L, style, w, d, h, yf, dx)
        ctx.build_shell()
        HOUSE_INTERIORS[house_id](ctx)
        ctx.finish()

    # --- front garden: path, flower bed, shrubs, mailbox -------------------------------
    p0, p1 = -depth / 2, yf - (0.95 if house_id in HOUSE_INTERIORS else 0.55)
    L.box(M['path'], dx, (p0 + p1) / 2, G, 0.9, p1 - p0, 0.04)
    L.box(M['soil_bed'], -dx, yf - 0.3, G, 1.3, 0.4, 0.1)
    for i in range(6):
        L.ball(M[rng.choice(('pink', 'red', 'yellow', 'orange', 'white'))],
               -dx - 0.5 + i * 0.2, yf - 0.3 + rng.uniform(-0.1, 0.1), G + 0.16, 0.1)
    for sx in (-1, 1):
        L.ball(M['hedge'], sx * (w / 2 + 0.1), yf - 0.2, G + 0.22, 0.28)
    mx = dx - math.copysign(0.85, dx)
    L.box(M['metal'], mx, fy0 + 0.25, G, 0.07, 0.07, 0.8)
    L.box(M['shelter_blue'], mx, fy0 + 0.25, G + 0.8, 0.28, 0.42, 0.3)

    # --- back garden -----------------------------------------------------------------
    kind = style['yard']
    tree_at = (-(hw - 0.5), fy1 - 0.45)
    if kind == 'pool':
        cd = min(1.7, bk - 0.4)                                                # pool depth
        cy_ = yb + min(0.3, (bk - cd) / 2) + cd / 2
        L.box(M['white'], 0, cy_, G, 2.6, cd, 0.12)                            # coping
        L.box(M['pool_water'], 0, cy_, G + 0.115, 2.2, cd - 0.4, 0.04)
        ll = min(1.0, cd)
        L.box(M['white'], hw - 0.3, cy_, G, 0.4, ll, 0.14)                     # sun lounger
        L.box(M['yellow'], hw - 0.3, cy_, G + 0.14, 0.34, ll - 0.1, 0.05)
    elif kind == 'patio':
        dd = min(1.7, bk - 0.2)
        cy_ = yb + 0.15 + dd / 2
        L.box(M['brown'], 0, cy_, G, 2.4, dd, 0.05)                            # timber deck
        L.cyl(M['metal'], 0, cy_, G + 0.05, 0.05, 0.05, 0.45)
        L.cyl(M['white'], 0, cy_, G + 0.5, 0.38, 0.38, 0.05, seg=10)
        L.cyl(M['metal'], 0, cy_, G + 0.05, 0.03, 0.03, 1.7)
        L.cyl(M[rng.choice(('red', 'yellow', 'blue_bld', 'orange'))], 0, cy_, G + 1.5, 0.9, 0.04, 0.35, seg=8)
        for sx in (-0.7, 0.7):
            L.box(M['white'], sx, cy_, G + 0.05, 0.32, 0.32, 0.42)
        tree_at = (hw - 0.5, fy1 - 0.45)
    else:                                                                       # vegetable garden
        nbeds, gap_, start = (3, 0.75, 0.65) if not compact else (2, 0.6, 0.45)
        for k in range(nbeds):
            ly = yb + start + k * gap_
            L.box(M['soil_bed'], 0.1, ly, G, 1.8, 0.5 if not compact else 0.4, 0.1)
            veg = rng.choice(('green_c', 'red', 'orange'))
            for i in range(5):
                L.ball(M[veg], -0.6 + i * 0.35, ly, G + 0.2, 0.13)
    tx, ty, _ = L.pt(*tree_at)
    nb_tree(tx, ty, rng.uniform(0.55, 0.7) * ts, rng)


def build_gap(b, gy, rng):
    """Open green pocket between two neighbourhoods: footpath, bench, bushes, trees."""
    G = GRASS_TOP
    b.slab(M['path'], NB_X0, gy - 0.6, NB_X1, gy + 0.6, G, G + 0.04)
    bx, by = 14.2, gy + 0.95                                    # bench, back to the north lawn
    b.box(M['brown'], (bx, by, G + 0.42), (1.4, 0.42, 0.07))
    b.box(M['brown'], (bx, by + 0.2, G + 0.7), (1.4, 0.06, 0.45))
    for sx in (-0.6, 0.6):
        b.box(M['metal'], (bx + sx, by, G + 0.2), (0.07, 0.36, 0.4))
    for x, yy, r in ((10.6, gy + 0.9, 0.42), (14.8, gy - 0.95, 0.4), (12.6, gy - 0.95, 0.34)):
        b.sphere(M['hedge'], (x, yy, G + 0.3), (r, r, r * 0.85))
    for x, yy in ((10.5, gy - 0.95), (9.4, gy + 0.9)):
        nb_tree(x, yy, rng.uniform(0.75, 0.9), rng)


def build_neighborhoods():
    rng = random.Random(21)               # own RNG: never disturbs the rest of the scene
    b = Builder('Neighbourhoods')
    n = 0
    for cy in NB_CY:
        y_start = cy - NB_LEN / 2
        for j in range(NB_HOUSES):
            dx = -0.68 if j == 0 else 0.68          # mirrored pair: doors face away from each other
            build_lot(b, NB_CX, y_start + (j + 0.5) * NB_LOT_W, HOUSE_STYLES[n % len(HOUSE_STYLES)], dx, rng,
                      house_id=n + 1)
            n += 1
    for gy in NB_GAP_Y:
        build_gap(b, gy, rng)
    # bus stop + recycling bin on the east sidewalk, in front of the middle neighbourhood
    bus_shelter(b, 16.85, NB_CY[1], rz=math.pi / 2)
    b.box(M['barrel_blue'], (16.8, NB_CY[1] - 1.9, 0.45), (0.5, 0.5, 0.9))
    b.object()


def build_gap_row(b, gx, cy, rng):
    """Narrow green pocket between two neighbourhoods of the back row."""
    G = GRASS_TOP
    b.slab(M['path'], gx - 0.5, ROW_Y0, gx + 0.5, ROW_Y1, G, G + 0.04)
    bx, by = gx + 0.82, cy + 0.2                                # bench on the east lawn, facing the path
    b.box(M['brown'], (bx, by, G + 0.42), (0.42, 1.4, 0.07))
    b.box(M['brown'], (bx + 0.2, by, G + 0.7), (0.06, 1.4, 0.45))
    for sy in (-0.6, 0.6):
        b.box(M['metal'], (bx, by + sy, G + 0.2), (0.36, 0.07, 0.4))
    for x, y, r in ((gx + 0.85, ROW_Y1 - 0.55, 0.32), (gx + 0.85, ROW_Y0 + 0.5, 0.3), (gx - 0.85, ROW_Y1 - 0.6, 0.3)):
        b.sphere(M['hedge'], (x, y, G + 0.28), (r, r, r * 0.85))
    nb_tree(gx - 0.85, cy - 0.3, rng.uniform(0.7, 0.8), rng)


def build_neighborhood_row():
    """Back row behind the supermarket: 3 neighbourhoods x 2 houses facing the north road."""
    rng = random.Random(33)
    b = Builder('Neighbourhood_Row')
    cy = (ROW_Y0 + ROW_Y1) / 2
    n = 3                                                       # start mid-palette so colours differ from the west block
    for cx in ROW_CX:
        x_start = cx - ROW_LEN / 2
        for j in range(ROW_HOUSES):
            dx = 0.65 if j == 0 else -0.65                      # doors face away from each other
            build_lot(b, x_start + (j + 0.5) * ROW_LOT_W, cy, HOUSE_STYLES[n % len(HOUSE_STYLES)], dx, rng,
                      rz=math.pi, depth=ROW_Y1 - ROW_Y0, lot_w=ROW_LOT_W, compact=True, house_id=n + 4)
            n += 1
    for gx in ROW_GAP_X:
        build_gap_row(b, gx, cy, rng)
    b.object()


# ----------------------------------------------------------------------------
# 4c. BANK  (replaces the old front forest strip, X 8.3..54, Y 8.3..23.2)
#     Uses its own RNG, so no other tree / car in the scene moves.
# ----------------------------------------------------------------------------
BK_X, BK_W, BK_D, BK_H = 31.0, 20.0, 7.6, 7.4      # main block: centre x, width, depth, height
BK_YF = 14.6                                        # y of the block's front (south) face
BK_CY = BK_YF + BK_D / 2
BK_PORT_D = 3.4                                     # portico depth
BK_PZ = GRASS_TOP + 0.5                             # podium top


def make_armored():
    b = Builder('armored_proto')
    b.box(M['dark_grey'], (0, 0, 0.45), (4.8, 1.1, 0.3))
    b.box(M['hotel_navy'], (1.7, 0, 1.0), (1.3, 1.2, 1.5))
    b.box(M['glass'], (2.37, 0, 1.4), (0.06, 1.0, 0.5))
    b.box(M['door_grey'], (-0.5, 0, 1.3), (3.4, 1.35, 1.9))
    b.box(M['hotel_gold'], (-0.5, 0, 1.05), (3.42, 1.37, 0.14))
    for sy in (-0.69, 0.69):
        for sx in (-1.3, -0.3):
            b.box(M['charcoal'], (sx, sy, 1.7), (0.5, 0.04, 0.16))
    for sx in (-1.6, -0.4, 1.7):
        for sy in (-0.55, 0.55):
            b.cyl(M['tire'], (sx, sy, 0.28), 0.28, 0.28, 0.22, seg=8, rot=(math.pi / 2, 0, 0))
    return b.mesh()


def build_bank():
    rng = random.Random(SEED + 404)
    cx, cy, W, D, H, yf = BK_X, BK_CY, BK_W, BK_D, BK_H, BK_YF
    Z = GRASS_TOP

    # ---- ground: asphalt (drive-through lane + parking lot), plaza paving, markings
    g = Builder('Bank_Grounds')
    g.slab(M['asphalt'], 13.0, 8.4, 17.4, 22.6, Z, Z + 0.03)           # drive-through lane
    g.slab(M['asphalt'], 42.0, 9.0, 52.8, 22.4, Z, Z + 0.03)           # parking lot
    g.slab(M['path'], 22.0, 8.5, 40.0, 10.4, Z, Z + 0.04)              # front plaza
    g.slab(M['path'], cx - 1.6, 8.4, cx + 1.6, 10.4, Z, Z + 0.045)     # entrance walk
    zl = Z + 0.03
    for i in range(6):                                                 # parking bay lines
        x = 42.1 + 2.2 * i
        g.slab(M['line_white'], x - 0.04, 9.1, x + 0.04, 12.1, zl, zl + DECAL)
        g.slab(M['line_white'], x - 0.04, 19.3, x + 0.04, 22.3, zl, zl + DECAL)
    g.slab(M['line_white'], 13.2, 8.9, 17.2, 9.0, zl, zl + DECAL)      # lane entry line
    g.object()

    b = Builder('Bank')
    # ---- main block, cornice + parapet
    b.box(M['cream'], (cx, cy, H / 2), (W, D, H))
    b.box(M['trim'], (cx, cy, H - 0.2), (W + 0.3, D + 0.3, 0.3))
    parapet(b, cx, cy, W, D, H, M['trim'])
    for sx in (-1, 1):                                                 # corner pilasters
        for sy in (-1, 1):
            b.box(M['trim'], (cx + sx * (W / 2 - 0.05), cy + sy * (D / 2 - 0.05), H / 2), (0.7, 0.7, H))

    # ---- podium, steps, portico
    px0, px1 = cx - 8.2, cx + 8.2
    b.slab(M['concrete'], px0, yf - BK_PORT_D, px1, yf, Z, BK_PZ)
    b.slab(M['concrete'], cx - 7.0, yf - BK_PORT_D - 0.4, cx + 7.0, yf - BK_PORT_D, Z, Z + 0.33)
    b.slab(M['concrete'], cx - 6.0, yf - BK_PORT_D - 0.9, cx + 6.0, yf - BK_PORT_D - 0.4, Z, Z + 0.17)
    ch, cz = 5.4, BK_PZ
    for i in range(6):
        x = cx - 6.5 + i * 2.6
        b.box(M['trim'], (x, yf - 2.6, cz + 0.1), (1.1, 1.1, 0.2))
        b.cyl(M['white'], (x, yf - 2.6, cz + ch / 2), 0.42, 0.38, ch, seg=10)
        b.box(M['trim'], (x, yf - 2.6, cz + ch - 0.11), (1.1, 1.1, 0.22))
    ent_cy = yf - BK_PORT_D / 2
    b.box(M['trim'], (cx, ent_cy, cz + ch + 0.3), (16.4, BK_PORT_D, 0.6))
    b.prism(M['trim'], (cx, ent_cy, cz + ch + 0.6), 16.4, BK_PORT_D, 1.7)       # pediment (gable faces south)
    fy = yf - BK_PORT_D
    b.box(M['hotel_navy'], (cx, fy - 0.06, cz + ch + 0.3), (9.8, 0.10, 0.5))      # name plate
    b.cyl(M['hotel_gold'], (cx, fy - 0.04, cz + ch + 1.2), 0.55, 0.55, 0.12, seg=16, rot=(math.pi / 2, 0, 0))

    # ---- front wall behind the columns: bronze doors + tall windows
    wy = yf - 0.04
    b.box(M['hotel_gold'], (cx, wy, cz + 1.75), (2.3, 0.08, 3.5))
    b.box(M['shop_glass'], (cx, wy - 0.04, cz + 1.7), (1.9, 0.06, 3.1))
    b.box(M['charcoal'], (cx, wy - 0.08, cz + 1.7), (0.06, 0.06, 3.1))
    for x in (-5.2, -2.6, 2.6, 5.2):
        b.box(M['charcoal'], (cx + x, wy, cz + 2.0), (1.5, 0.06, 3.3))
        b.box(M['shop_glass'], (cx + x, wy - 0.03, cz + 2.0), (1.3, 0.06, 3.1))

    # ---- side + back windows
    def win_e(x, y, z, east=True):
        s = 1 if east else -1
        b.box(M['charcoal'], (x, y, z), (0.06, 1.5, 2.1))
        b.box(M['shop_glass'], (x + s * 0.03, y, z), (0.06, 1.3, 1.9))
        b.box(M['trim'], (x + s * 0.07, y, z - 1.2), (0.20, 1.8, 0.08))
    for j in range(3):
        y = cy - D / 2 + (j + 0.5) * D / 3
        for z in (2.4, 5.2):
            win_e(cx + W / 2 + 0.01, y, z, True)
            if not (j == 1 and z == 2.4):                                  # kiosk hides this one
                win_e(cx - W / 2 - 0.01, y, z, False)
    for i in range(5):
        x = cx - W / 2 + (i + 0.5) * W / 5
        for z in (2.4, 5.2):
            b.box(M['charcoal'], (x, cy + D / 2 + 0.01, z), (1.9, 0.06, 2.1))
            b.box(M['shop_glass'], (x, cy + D / 2 + 0.04, z), (1.7, 0.06, 1.9))

    # ---- rooftop gold coin sign
    sy_, sz = yf + 0.6, 10.35
    b.cyl(M['metal'], (cx, sy_, H + 0.45 + 0.6), 0.12, 0.12, 1.2, seg=6)
    b.cyl(M['hotel_navy'], (cx, sy_ + 0.12, sz), 1.5, 1.5, 0.2, seg=20, rot=(math.pi / 2, 0, 0))
    b.cyl(M['hotel_gold'], (cx, sy_, sz), 1.32, 1.32, 0.26, seg=20, rot=(math.pi / 2, 0, 0))
    ac_unit(b, cx + 5.5, cy + 1.2, H + 0.08)
    ac_unit(b, cx - 5.5, cy + 1.2, H + 0.08)

    # ---- drive-through teller kiosk + canopy over the lane
    kx0, kx1, ky0, ky1, kh = 17.8, 21.0, 16.8, 20.0, 3.9
    b.box(M['cream'], ((kx0 + kx1) / 2, (ky0 + ky1) / 2, kh / 2), (kx1 - kx0, ky1 - ky0, kh))
    b.box(M['shop_glass'], (kx0 - 0.03, (ky0 + ky1) / 2, 2.2), (0.06, 1.9, 1.2))
    b.box(M['metal'], (kx0 - 0.2, (ky0 + ky1) / 2, 1.5), (0.4, 0.9, 0.12))      # transaction drawer
    b.slab(M['trim'], 13.2, 15.6, 21.0, 21.2, kh, kh + 0.25)
    b.box(M['hotel_navy'], (17.1, 15.55, kh + 0.12), (7.9, 0.1, 0.38))
    for yy in (16.2, 20.6):
        b.cyl(M['metal'], (13.5, yy, kh / 2), 0.1, 0.1, kh, seg=6)
    b.box(M['hotel_gold'], (15.2, 15.5, kh + 0.12), (2.4, 0.06, 0.24))

    # ---- monument sign, planters, flagpole
    b.box(M['concrete'], (40.6, 9.2, Z + 0.4), (2.6, 0.7, 0.8))
    b.box(M['hotel_navy'], (40.6, 9.2, Z + 1.35), (2.4, 0.3, 1.1))
    for x in (23.6, 38.4):
        b.box(M['concrete'], (x, 9.45, Z + 0.25), (1.8, 0.9, 0.5))
        b.box(M['hedge'], (x, 9.45, Z + 0.62), (1.6, 0.7, 0.4))
    b.cyl(M['metal'], (21.2, 9.3, Z + 2.75), 0.06, 0.06, 5.5, seg=6)
    b.box(M['sign_red'], (21.7, 9.3, Z + 5.1), (0.9, 0.04, 0.55))
    b.object()

    # ---- text (gold on navy)
    text_obj('FIRST BANK', (cx, fy - 0.11 - DECAL - 0.02, cz + ch + 0.3), (math.pi / 2, 0, 0), 0.42, M['hotel_gold'])
    text_obj('$', (cx, fy - 0.10 - DECAL - 0.02, cz + ch + 1.2), (math.pi / 2, 0, 0), 0.75, M['charcoal'])
    text_obj('$', (cx, sy_ - 0.13 - DECAL - 0.02, sz), (math.pi / 2, 0, 0), 1.9, M['charcoal'])
    text_obj('BANK', (40.6, 9.2 - 0.15 - DECAL - 0.02, Z + 1.35), (math.pi / 2, 0, 0), 0.62, M['hotel_gold'])

    # ---- cars: drive-through queue, parking lot, armoured truck
    cars = [make_car(n) for n in ('car_red', 'car_blue', 'car_white', 'car_grey', 'car_green', 'car_black')]
    za = Z + 0.03
    spawn(rng.choice(cars), (15.4, 18.4, za), (0, 0, math.pi / 2), name='parked')
    spawn(rng.choice(cars), (15.4, 13.6, za), (0, 0, math.pi / 2), name='parked')
    for i in range(5):
        x = 43.2 + 2.2 * i
        if rng.random() < 0.7:
            spawn(rng.choice(cars), (x, 10.6, za), (0, 0, -math.pi / 2), name='parked')
        if rng.random() < 0.7:
            spawn(rng.choice(cars), (x, 20.8, za), (0, 0, math.pi / 2), name='parked')
    spawn(make_armored(), (47.0, 15.7, za), (0, 0, 0), name='armored_truck')

    # ---- trees: west edge, beside the plaza, around the lot
    for (x, y, s) in ((10.2, 10.4, 0.85), (10.2, 14.2, 0.8), (10.2, 18.0, 0.9), (10.2, 21.4, 0.8),
                      (19.4, 10.2, 0.7), (19.4, 13.4, 0.7), (41.4, 11.0, 0.6), (53.2, 12.5, 0.7),
                      (53.2, 17.0, 0.75), (53.2, 21.5, 0.7), (42.0, 22.8, 0.65)):
        nb_tree(x, y, s, rng)



# ----------------------------------------------------------------------------
# 5. WIND TURBINES (8 along the far-left edge)
# ----------------------------------------------------------------------------
def make_rotor():
    b = Builder('rotor_proto')
    BL = 3.7
    for k in range(3):
        ang = k * 2 * math.pi / 3
        b.box(M['white'], (0, 0, 0), (0.08, 0.4, BL), rot=(ang, 0, 0), off=(0, 0, 0.45 + BL / 2))
        b.box(M['red_tip'], (0, 0, 0), (0.09, 0.42, 0.7), rot=(ang, 0, 0), off=(0, 0, 0.45 + BL - 0.35))
    return b.mesh()


def spin(ob, phase, speed=0.07):
    d = ob.driver_add('rotation_euler', 0).driver
    d.expression = 'frame * %.4f + %.4f' % (speed, phase)


def build_turbines():
    t = Builder('Wind_Turbines')
    TH = 11.0
    rotor = make_rotor()
    for i in range(8):
        x, y = 1.5, 9.5 + i * 7.5
        t.cyl(M['white'], (x, y, TH / 2), 0.35, 0.18, TH, seg=6)
        t.box(M['white'], (x + 0.4, y, TH + 0.2), (1.8, 0.7, 0.7))              # nacelle
        hub = (x + 1.3, y, TH + 0.2)
        t.cyl(M['white'], hub, 0.4, 0.0, 0.9, seg=6, rot=(0, math.pi / 2, 0), off=(0.1, 0, 0))
        ph = random.uniform(0, 2 * math.pi)
        spin(spawn(rotor, hub, name='turbine_rotor'), ph)
    t.object()


# ----------------------------------------------------------------------------
# 6. SOLAR PANELS  (3 staggered rows, angled, metallic frames)
# ----------------------------------------------------------------------------
def add_panel(b, c, w, d, tilt, legs=True):
    r = (math.radians(tilt), 0, 0)
    b.box(M['panel'], c, (w, d, 0.12), rot=r)
    for sx in (-1, 1):
        b.box(M['metal'], c, (0.12, d + 0.12, 0.16), rot=r, off=(sx * w / 2, 0, 0))
    for sy in (-1, 1):
        b.box(M['metal'], c, (w - 0.12, 0.12, 0.16), rot=r, off=(0, sy * d / 2, 0))
    for k in (-1, 0, 1):
        b.box(M['panel_line'], c, (0.04, d - 0.12, 0.02), rot=r, off=(k * w / 4, 0, 0.06 + DECAL + 0.01))
    b.box(M['panel_line'], c, (w - 0.12, 0.04, 0.02), rot=r, off=(0, 0, 0.06 + 2 * DECAL + 0.01))
    if legs:
        for sx in (-0.3 * w, 0.3 * w):
            b.box(M['metal'], (c[0] + sx, c[1], c[2] / 2 - 0.1), (0.14, 0.14, c[2] - 0.2))


def build_solar():
    s = Builder('Solar_Field')
    for row, y in enumerate((10.8, 14.6, 18.4)):
        stagger = 2.1 if row % 2 else 0.0
        for i in range(4):          # west half only - the east half is now the police station + hotel
            add_panel(s, (58.4 + i * 4.2 + stagger, y, 1.35), 3.8, 2.5, 38)
    # parking-lot solar canopy (right-middle block)
    for sx in (86.9, 89.9):
        for sy in (33.0, 36.8):
            add_panel(s, (sx, sy, 3.6), 2.8, 3.4, 8, legs=False)
    for px in (85.5, 91.3):
        for py in (31.5, 38.5):
            s.box(M['metal'], (px, py, 1.8), (0.18, 0.18, 3.6))
    s.object()


# ----------------------------------------------------------------------------
# 6b. POLICE STATION + HOTEL  (east half of the old solar block, X 75.8..91.7, Y 8.3..23.2)
# ----------------------------------------------------------------------------
def make_police_car():
    b = Builder('police_proto')
    b.box(M['car_white'], (0, 0, 0.45), (2.1, 1.0, 0.5))
    b.box(M['blue_bld'], (-0.1, 0, 0.5), (1.1, 1.04, 0.16))                   # door stripe
    b.box(M['glass'], (-0.1, 0, 0.9), (1.2, 0.92, 0.32))
    b.box(M['car_white'], (-0.1, 0, 1.1), (1.1, 0.9, 0.1))
    b.box(M['tl_red'], (-0.1, -0.22, 1.22), (0.22, 0.3, 0.12))               # light bar
    b.box(M['beacon_blue'], (-0.1, 0.22, 1.22), (0.22, 0.3, 0.12))
    _wheels(b, (-0.65, 0.65))
    _lights(b)
    return b.mesh()


def build_police():
    G = GRASS_TOP
    p = Builder('Police_Station')
    cx, cy, w, d, h = 80.8, 11.4, 9.0, 5.0, 4.6
    fy = cy - d / 2                                                            # front wall (faces -Y)
    p.box(M['wall_light'], (cx, cy, h / 2), (w, d, h))
    p.box(M['blue_bld'], (cx, cy, 3.25), (w + 0.08, d + 0.08, 0.55))           # blue belt course
    parapet(p, cx, cy, w, d, h, M['blue_dark'])
    for sx in (-3.5, -2.1, 2.1, 3.5):                                          # front windows
        p.box(M['blue_dark'], (cx + sx, fy - 0.02, 2.0), (1.05, 0.06, 1.3))
        p.box(M['window'], (cx + sx, fy - 0.05, 2.0), (0.85, 0.06, 1.1))
    for sy in (-1.1, 1.1):                                                     # right-face windows
        p.box(M['blue_dark'], (cx + w / 2 + 0.02, cy + sy, 2.0), (0.06, 1.05, 1.3))
        p.box(M['window'], (cx + w / 2 + 0.05, cy + sy, 2.0), (0.06, 0.85, 1.1))
    # back (+Y) and west (-X) walls
    by = cy + d / 2
    for sx in (-3.5, -2.1, 2.1, 3.5):
        p.box(M['blue_dark'], (cx + sx, by + 0.02, 2.0), (1.05, 0.06, 1.3))
        p.box(M['window'], (cx + sx, by + 0.05, 2.0), (0.85, 0.06, 1.1))
    for sy in (-1.1, 1.1):
        p.box(M['blue_dark'], (cx - w / 2 - 0.02, cy + sy, 2.0), (0.06, 1.05, 1.3))
        p.box(M['window'], (cx - w / 2 - 0.05, cy + sy, 2.0), (0.06, 0.85, 1.1))
    p.box(M['charcoal'], (cx, by + 0.03, 1.1), (1.4, 0.08, 2.2))                # staff door
    p.box(M['door_grey'], (cx, by + 0.08, 1.05), (1.1, 0.07, 2.0))
    p.box(M['blue_bld'], (cx, by + 0.45, 2.45), (1.8, 0.8, 0.1))
    ac_unit(p, cx - 3.0, by + 0.7, G)
    # entrance: glass doors, blue canopy, steps
    p.box(M['charcoal'], (cx, fy - 0.03, 1.15), (1.8, 0.08, 2.3))
    p.box(M['shop_glass'], (cx, fy - 0.08, 1.2), (1.5, 0.05, 2.1))
    p.box(M['charcoal'], (cx, fy - 0.1, 1.2), (0.06, 0.06, 2.1))
    p.box(M['blue_bld'], (cx, fy - 0.65, 2.7), (3.0, 1.3, 0.14))
    for sx in (-1.4, 1.4):
        p.box(M['metal'], (cx + sx, fy - 1.2, 1.35), (0.1, 0.1, 2.7))
    p.box(M['concrete'], (cx, fy - 0.5, 0.23), (2.4, 0.9, 0.1))
    # POLICE sign board + badge
    p.box(M['blue_dark'], (cx + 0.7, fy - 0.07, 4.0), (4.4, 0.14, 0.62))
    p.cyl(M['yellow'], (cx - 2.2, fy - 0.1, 4.0), 0.36, 0.36, 0.08, seg=6, rot=(math.pi / 2, 0, 0))
    p.cyl(M['blue_dark'], (cx - 2.2, fy - 0.15, 4.0), 0.2, 0.2, 0.06, seg=6, rot=(math.pi / 2, 0, 0))
    # roof gear: AC, mast, beacons
    ac_unit(p, cx - 1.5, cy + 0.3, h + 0.08)
    p.cyl(M['metal'], (cx + 2.6, cy + 0.8, h + 1.6), 0.04, 0.04, 3.0, seg=5)
    p.box(M['metal'], (cx + 2.6, cy + 0.8, h + 2.6), (0.9, 0.05, 0.05))
    p.box(M['tl_red'], (cx + 3.2, cy - 0.6, h + 0.3), (0.25, 0.25, 0.25))
    p.box(M['beacon_blue'], (cx + 3.7, cy - 0.6, h + 0.3), (0.25, 0.25, 0.25))
    # flag pole
    p.cyl(M['metal'], (85.8, 8.65, 2.7), 0.05, 0.05, 5.4, seg=6)
    p.box(M['sign_red'], (86.25, 8.65, 5.0), (0.9, 0.04, 0.55))
    # parking bay for patrol cars
    p.slab(M['asphalt'], 86.0, 8.9, 91.4, 13.9, G, G + 0.03)
    for k in range(4):
        x = 86.0 + k * 1.8
        p.slab(M['line_white'], x - 0.05, 9.2, x + 0.05, 13.6, G + 0.03 + DECAL, G + 0.06 + DECAL)
    p.object()
    text_obj('POLICE', (cx + 0.7, fy - 0.14 - DECAL - 0.02, 4.0), (math.pi / 2, 0, 0), 0.46, M['line_white'])
    car = make_police_car()
    for x in (86.9, 88.7, 90.5):
        spawn(car, (x, 11.4, G + 0.03), (0, 0, math.pi / 2), name='police_car')


def build_hotel():
    G = GRASS_TOP
    hb = Builder('Hotel')
    cx, cy, w, d, H = 84.1, 19.8, 14.0, 6.0, 12.8
    fy = cy - d / 2                                                            # front wall (faces -Y)
    hb.box(M['white'], (cx, cy, H / 2), (w, d, H))
    parapet(hb, cx, cy, w, d, H, M['hotel_navy'])
    facade_windows(hb, cx, cy, w, d, H, M['window'], M['blue_dark'], z0=3.4)
    hb.box(M['hotel_navy'], (cx, fy - 0.07, 3.1), (w + 0.1, 0.14, 0.5))        # ground-floor band
    hb.box(M['hotel_navy'], (cx + w / 2 + 0.07, cy, 3.1), (0.14, d + 0.1, 0.5))
    # back (+Y) and west (-X) walls: upper-floor windows, ground-floor band, glazing, service door, bins
    rear_windows(hb, cx, cy, w, d, H, M['window'], M['blue_dark'], z0=3.4)
    by = cy + d / 2
    hb.box(M['hotel_navy'], (cx, by + 0.07, 3.1), (w + 0.1, 0.14, 0.5))
    hb.box(M['hotel_navy'], (cx - w / 2 - 0.07, cy, 3.1), (0.14, d + 0.1, 0.5))
    for sx in (-4.8, -2.2, 0.4):                                                # restaurant / kitchen windows
        hb.box(M['trim'], (cx + sx, by + 0.02, 1.7), (2.2, 0.06, 1.7))
        hb.box(M['shop_glass'], (cx + sx, by + 0.05, 1.7), (2.0, 0.06, 1.5))
    hb.box(M['charcoal'], (cx + 3.6, by + 0.03, 1.15), (1.8, 0.08, 2.3))        # service entrance
    hb.box(M['door_grey'], (cx + 3.6, by + 0.08, 1.1), (1.5, 0.07, 2.1))
    hb.box(M['hotel_navy'], (cx + 3.6, by + 0.55, 2.55), (2.4, 1.0, 0.12))
    for sx in (-1.1, 1.1):
        hb.box(M['metal'], (cx + 3.6 + sx, by + 1.0, 1.28), (0.08, 0.08, 2.55))
    hb.box(M['concrete'], (cx + 3.6, by + 0.5, 0.115), (2.0, 0.8, 0.23))
    hb.box(M['barrel_blue'], (cx + 5.7, by + 0.5, 0.45), (0.6, 0.6, 0.9))      # bins
    hb.box(M['grey'], (cx + 6.3, by + 0.5, 0.45), (0.6, 0.6, 0.9))
    ac_unit(hb, cx - 5.2, by + 0.7, 0.0)                                         # ground AC units
    ac_unit(hb, cx - 3.3, by + 0.7, 0.0)
    hb.box(M['shop_glass'], (cx - w / 2 - 0.02, cy, 1.55), (0.05, d - 1.2, 2.7))
    for i in range(1, 4):                                                       # back balconies, same rhythm as the front
        zr = 3.4 + (i + 0.5) * 2.2
        for k in range(int(w / 1.9)):
            if (k + i) % 2:
                continue
            x = cx - w / 2 + (k + 0.5) * w / int(w / 1.9)
            hb.box(M['trim'], (x, by + 0.45, zr - 0.925), (1.5, 0.8, 0.1))
            hb.box(M['glass'], (x, by + 0.83, zr - 0.925 + 0.3), (1.5, 0.04, 0.5))
    # lobby glazing + doors
    hb.box(M['shop_glass'], (cx, fy - 0.02, 1.55), (w - 2.4, 0.05, 2.7))
    hb.box(M['trim'], (cx, fy - 0.02, 0.18), (w - 2.2, 0.12, 0.36))
    for i in range(7):
        hb.box(M['charcoal'], (cx - 5.8 + i * 1.933, fy - 0.05, 1.55), (0.08, 0.08, 2.7))
    hb.box(M['door_grey'], (cx, fy - 0.07, 1.2), (2.4, 0.07, 2.3))
    hb.box(M['glass'], (cx, fy - 0.11, 1.3), (2.0, 0.04, 1.9))
    hb.box(M['shop_glass'], (cx + w / 2 + 0.02, cy, 1.55), (0.05, d - 1.2, 2.7))
    # porte-cochere canopy
    hb.box(M['hotel_navy'], (cx, fy - 1.25, 3.3), (6.4, 2.5, 0.2))
    hb.box(M['hotel_gold'], (cx, fy - 2.5, 3.3), (6.4, 0.08, 0.26))
    for sx in (-3.0, 3.0):
        hb.box(M['metal'], (cx + sx, fy - 2.3, 1.65), (0.14, 0.14, 3.3))
    # balconies on alternating rooms (floors 2-4)
    cf = int(w / 1.9)
    for r in range(1, 4):
        zr = 3.4 + (r + 0.5) * 2.2
        for i in range(cf):
            if (i + r) % 2:
                continue
            x = cx - w / 2 + (i + 0.5) * w / cf
            zs = zr - 0.925
            hb.box(M['trim'], (x, fy - 0.45, zs), (1.5, 0.8, 0.1))
            hb.box(M['glass'], (x, fy - 0.83, zs + 0.3), (1.5, 0.04, 0.5))
    # roof: sign on posts, penthouse, AC
    sy = fy + 0.9
    for sx in (-2.8, 2.8):
        hb.box(M['metal'], (cx + sx, sy, H + 0.7), (0.15, 0.15, 1.4))
    hb.box(M['hotel_gold'], (cx, sy, H + 1.55), (6.6, 0.14, 1.5))
    hb.box(M['hotel_navy'], (cx, sy - 0.05, H + 1.55), (6.3, 0.14, 1.2))
    hb.box(M['wall_light'], (cx - 3.5, cy + 1.0, H + 0.75), (3.4, 2.4, 1.5))
    ac_unit(hb, cx + 3.5, cy + 0.5, H + 0.08)
    ac_unit(hb, cx + 5.2, cy + 1.2, H + 0.08)
    # forecourt + planters
    hb.slab(M['concrete'], 76.8, 14.2, 91.2, 16.8, G, G + 0.03)
    for sx in (-4.6, 4.6):
        hb.sphere(M['hedge'], (cx + sx, 15.5, G + 0.45), (0.5, 0.5, 0.42))
    hb.object()
    text_obj('HOTEL', (cx, sy - 0.12 - DECAL - 0.02, H + 1.55), (math.pi / 2, 0, 0), 0.95, M['hotel_gold'])
    rng = random.Random(55)
    for x, y, s in ((76.6, 19.5, 0.6), (76.5, 15.4, 0.55), (91.3, 15.4, 0.55), (76.7, 22.2, 0.6)):
        nb_tree(x, y, s, rng)


def build_civic():
    build_police()
    build_hotel()


# ----------------------------------------------------------------------------
# 7. GENERIC BUILDING HELPERS
# ----------------------------------------------------------------------------
def windows(b, cx, cy, w, d, h, mat, floor_h=2.0, col_w=1.9, z0=0.9):
    rows = max(1, int((h - z0) / floor_h))
    cf, cr = max(1, int(w / col_w)), max(1, int(d / col_w))
    hh = (h - z0) / rows * 0.45
    for r in range(rows):
        z = z0 + (r + 0.5) * (h - z0) / rows
        for i in range(cf):                      # front face (-Y)
            x = cx - w / 2 + (i + 0.5) * w / cf
            b.box(mat, (x, cy - d / 2 - 0.02, z), (w / cf * 0.55, 0.06, hh))
        for j in range(cr):                      # right face (+X)
            y = cy - d / 2 + (j + 0.5) * d / cr
            b.box(mat, (cx + w / 2 + 0.02, y, z), (0.06, d / cr * 0.55, hh))


def building(b, cx, cy, w, d, h, wall, roof, win=None, ac=True):
    b.box(wall, (cx, cy, h / 2), (w, d, h))
    b.box(roof, (cx, cy, h + 0.1), (w + 0.25, d + 0.25, 0.2))
    if win:
        windows(b, cx, cy, w, d, h, win)
    if ac:
        b.box(M['grey'], (cx + random.uniform(-w / 4, w / 4), cy + random.uniform(-d / 4, d / 4), h + 0.5),
              (0.9, 0.9, 0.6))
    b.box(M['dark_grey'], (cx, cy - d / 2 - 0.035, 0.8), (0.9, 0.06, 1.6))      # door


def house(b, cx, cy, w, d, h, wall, roof, rot=0.0):
    b.box(wall, (cx, cy, h / 2), (w, d, h))
    b.prism(roof, (cx, cy, h), w + 0.5, d + 0.5, 1.3, rot=(0, 0, rot))
    b.box(M['brown'], (cx, cy - d / 2 - 0.02, 0.6), (0.7, 0.06, 1.2))
    b.box(M['window'], (cx - w * 0.3, cy - d / 2 - 0.02, 1.4), (0.6, 0.06, 0.6))
    b.box(M['window'], (cx + w * 0.3, cy - d / 2 - 0.02, 1.4), (0.6, 0.06, 0.6))


def text_obj(body, loc, rot, size, mat, extrude=0.02):
    cu = bpy.data.curves.new('txt_' + body, 'FONT')
    cu.body = body
    cu.size = size
    cu.align_x = 'CENTER'
    cu.align_y = 'CENTER'
    cu.extrude = extrude
    ob = bpy.data.objects.new('txt_' + body, cu)
    ob.location = loc
    ob.rotation_euler = rot
    ob.data.materials.append(mat)
    COLL.objects.link(ob)


# ----------------------------------------------------------------------------
# 8. HOSPITAL + HELIPAD
# ----------------------------------------------------------------------------
def make_ambulance():
    b = Builder('ambulance_proto')
    b.box(M['dark_grey'], (0, 0, 0.35), (2.9, 1.0, 0.3))
    b.box(M['white'], (-0.35, 0, 0.95), (1.9, 1.1, 1.3))
    b.box(M['white'], (0.95, 0, 0.75), (0.95, 1.1, 0.85))
    b.box(M['glass'], (1.35, 0, 0.98), (0.2, 0.95, 0.4))
    b.box(M['red'], (-0.35, 0, 0.62), (1.96, 1.16, 0.16))
    b.box(M['sign_red'], (-0.7, -0.3, 1.66), (0.25, 0.3, 0.12))
    b.box(M['shelter_blue'], (-0.7, 0.3, 1.66), (0.25, 0.3, 0.12))
    for sy in (-0.56, 0.56):
        b.box(M['red'], (-0.35, sy, 1.15), (0.5, 0.05, 0.14))
        b.box(M['red'], (-0.35, sy, 1.15 + 0.16), (0.14, 0.05, 0.18))
        b.box(M['red'], (-0.35, sy, 1.15 - 0.16), (0.14, 0.05, 0.18))
    for sx in (-1.0, 0.95):
        for sy in (-0.5, 0.5):
            b.cyl(M['tire'], (sx, sy, 0.25), 0.25, 0.25, 0.2, seg=8, rot=(math.pi / 2, 0, 0))
    return b.mesh()


def build_hospital():
    h = Builder('Hospital')
    TX, TY, TW, TD, TH = 26.0, 57.0, 8.0, 7.0, 9.5        # tall block with sign + red cross
    MX, MY, MW, MD, MH = 35.0, 56.5, 10.0, 7.0, 7.0       # main block with lobby + helipad
    WX, WY, WW, WD, WH = 42.2, 55.5, 6.0, 6.0, 4.4        # low wing with ambulance bay
    for (x, y, w, d, ht, trim) in ((TX, TY, TW, TD, TH, 'light_blue'),
                                   (MX, MY, MW, MD, MH, 'shelter_blue'),
                                   (WX, WY, WW, WD, WH, 'shelter_blue')):
        h.box(M['white'], (x, y, ht / 2), (w, d, ht))
        parapet(h, x, y, w, d, ht, M[trim])
        facade_windows(h, x, y, w, d, ht, M['window'], M['blue_dark'])
    ac_unit(h, 24.5, 58.5, TH + 0.08)
    ac_unit(h, 27.5, 55.5, TH + 0.08)
    ac_unit(h, 31.2, 58.5, MH + 0.08)
    ac_unit(h, 43.2, 57.0, WH + 0.08)

    # roof helipad: white ring, blue pad
    h.cyl(M['line_white'], (MX, MY, MH + 0.12), 2.5, 2.5, 0.1, seg=20)
    h.cyl(M['shelter_blue'], (MX, MY, MH + 0.17), 2.2, 2.2, 0.1, seg=20)

    # glass lobby with blue canopy on the main block
    fy = MY - MD / 2
    h.box(M['shop_glass'], (MX, fy - 0.1, 1.5), (5.4, 0.1, 2.8))
    for i in range(6):
        h.box(M['charcoal'], (MX - 2.7 + i * 1.08, fy - 0.16, 1.5), (0.08, 0.08, 2.8))
    h.box(M['door_grey'], (MX, fy - 0.2, 1.0), (1.8, 0.07, 2.0))
    h.box(M['shelter_blue'], (MX, fy - 0.9, 3.3), (6.4, 1.8, 0.15))
    for sx in (-3.0, 3.0):
        h.box(M['metal'], (MX + sx, fy - 1.6, 1.65), (0.1, 0.1, 3.3))

    # blue HOSPITAL band + red cross sign on the tall block
    ty = TY - TD / 2
    h.box(M['blue_bld'], (TX, ty - 0.09, TH - 0.8), (7.0, 0.22, 0.9))
    h.box(M['white'], (TX - 2.0, ty - 0.08, 5.6), (1.7, 0.12, 1.7))
    h.box(M['sign_red'], (TX - 2.0, ty - 0.16, 5.6), (1.3, 0.1, 0.4))
    h.box(M['sign_red'], (TX - 2.0, ty - 0.16, 5.6 + 0.425), (0.4, 0.1, 0.45))
    h.box(M['sign_red'], (TX - 2.0, ty - 0.16, 5.6 - 0.425), (0.4, 0.1, 0.45))

    # ambulance bay: blue roll-up door + white canopy
    wy = WY - WD / 2
    h.box(M['shelter_blue'], (WX, wy - 0.06, 1.3), (3.2, 0.08, 2.4))
    for i in range(6):
        h.box(M['blue_dark'], (WX, wy - 0.11, 0.3 + i * 0.4), (3.2, 0.03, 0.05))
    h.box(M['white'], (WX, 51.3, 3.2), (6.2, 2.6, 0.15))
    h.box(M['shelter_blue'], (WX, 50.0, 3.2), (6.2, 0.1, 0.3))
    for sx in (-2.9, 2.9):
        h.box(M['metal'], (WX + sx, 50.2, 1.6), (0.12, 0.12, 3.2))
    h.slab(M['asphalt'], 28.0, 49.9, 44.2, 52.0, GRASS_TOP, GRASS_TOP + 0.03)
    h.object()
    text_obj('H', (MX, MY, MH + 0.22 + DECAL + 0.02), (0, 0, 0), 2.6, M['line_white'])
    text_obj('HOSPITAL', (TX, ty - 0.2 - DECAL - 0.02, TH - 0.8), (math.pi / 2, 0, 0), 0.62, M['line_white'])
    amb = make_ambulance()
    spawn(amb, (41.0, 51.0, GRASS_TOP + 0.03), (0, 0, math.pi / 2), name='ambulance')
    spawn(amb, (43.6, 51.0, GRASS_TOP + 0.03), (0, 0, math.pi / 2), name='ambulance')


# ----------------------------------------------------------------------------
# 9. SUNKEN SPORTS COURT (red / blue)
# ----------------------------------------------------------------------------
def build_court():
    c = Builder('Sports_Court')
    X0, Y0, X1, Y1 = 27.5, 32.5, 39.5, 41.5
    CX, CY = (X0 + X1) / 2, (Y0 + Y1) / 2
    c.slab(M['court_blue'], X0, Y0, X1, Y1, 0.0, 0.05)                         # blue apron
    c.slab(M['court_red'], X0 + 0.8, Y0 + 0.8, X1 - 0.8, Y1 - 0.8, 0.05 + DECAL, 0.08 + DECAL)  # red playing surface
    w, zl0, zl1 = M['line_white'], 0.08 + 2 * DECAL, 0.10 + 2 * DECAL
    ix0, iy0, ix1, iy1 = X0 + 1.1, Y0 + 1.1, X1 - 1.1, Y1 - 1.1
    c.slab(w, ix0, iy0, ix1, iy0 + 0.14, zl0, zl1)
    c.slab(w, ix0, iy1 - 0.14, ix1, iy1, zl0, zl1)
    c.slab(w, ix0, iy0 + 0.14, ix0 + 0.14, iy1 - 0.14, zl0, zl1)
    c.slab(w, ix1 - 0.14, iy0 + 0.14, ix1, iy1 - 0.14, zl0, zl1)
    c.slab(w, CX - 0.07, iy0 + 0.14, CX + 0.07, iy1 - 0.14, zl0, zl1)                         # halfway line
    c.cyl(w, (CX, CY, zl0 + 0.01 + DECAL), 1.3, 1.3, 0.02, seg=16)                            # centre circle
    c.cyl(M['court_red'], (CX, CY, zl0 + 0.01 + 2 * DECAL), 1.15, 1.15, 0.02, seg=16)
    for sx in (-1, 1):                                                          # key / paint boxes
        gx = ix0 if sx < 0 else ix1
        c.slab(w, min(gx - sx * 0.14, gx - sx * 2.33), CY - 1.3, max(gx - sx * 0.14, gx - sx * 2.33), CY - 1.16, zl0, zl1)
        c.slab(w, min(gx - sx * 0.14, gx - sx * 2.33), CY + 1.16, max(gx - sx * 0.14, gx - sx * 2.33), CY + 1.3, zl0, zl1)
        c.slab(w, gx - sx * 2.4 - 0.07, CY - 1.3, gx - sx * 2.4 + 0.07, CY + 1.3, zl0, zl1)
    # raised light-grey curb around the sunken pit
    t = 0.3
    c.slab(M['trim'], X0 - t, Y0 - t, X1 + t, Y0 + DECAL, 0.0, 0.26)
    c.slab(M['trim'], X0 - t, Y1 - DECAL, X1 + t, Y1 + t, 0.0, 0.26)
    c.slab(M['trim'], X0 - t, Y0 + DECAL, X0 + DECAL, Y1 - DECAL, 0.0, 0.26)
    c.slab(M['trim'], X1 - DECAL, Y0 + DECAL, X1 + t, Y1 - DECAL, 0.0, 0.26)
    # basketball hoops: pole, arm, white backboard, orange rim
    for px, sx in ((X0 + 0.45, 1), (X1 - 0.45, -1)):
        c.cyl(M['dark_grey'], (px, CY, 1.6), 0.09, 0.09, 3.2, seg=6)
        c.box(M['dark_grey'], (px + sx * 0.3, CY, 3.0), (0.7, 0.1, 0.1))
        c.box(M['white'], (px + sx * 0.7, CY, 3.2), (0.06, 1.5, 1.0))
        c.box(M['sign_red'], (px + sx * 0.67, CY, 3.05), (0.06, 0.5, 0.35))
        c.cyl(M['orange'], (px + sx * 1.05, CY, 2.95), 0.26, 0.26, 0.04, seg=10)
    # low fence (rail + posts) and corner floodlights
    fx0, fy0, fx1, fy1 = X0 - 0.8, Y0 - 0.8, X1 + 0.8, Y1 + 0.8
    for z in (0.45, 1.1):
        c.box(M['metal'], ((fx0 + fx1) / 2, fy0, z), (fx1 - fx0, 0.04, 0.04))
        c.box(M['metal'], ((fx0 + fx1) / 2, fy1, z), (fx1 - fx0, 0.04, 0.04))
        c.box(M['metal'], (fx0, (fy0 + fy1) / 2, z), (0.04, fy1 - fy0, 0.04))
        c.box(M['metal'], (fx1, (fy0 + fy1) / 2, z), (0.04, fy1 - fy0, 0.04))
    n = 7
    for i in range(n + 1):
        x = fx0 + i * (fx1 - fx0) / n
        c.box(M['metal'], (x, fy0, 0.6), (0.07, 0.07, 1.2))
        c.box(M['metal'], (x, fy1, 0.6), (0.07, 0.07, 1.2))
    for j in range(1, 6):
        y = fy0 + j * (fy1 - fy0) / 6
        c.box(M['metal'], (fx0, y, 0.6), (0.07, 0.07, 1.2))
        c.box(M['metal'], (fx1, y, 0.6), (0.07, 0.07, 1.2))
    for (lx, ly) in ((fx0, fy0), (fx1, fy0), (fx0, fy1), (fx1, fy1)):
        c.cyl(M['dark_grey'], (lx, ly, 2.4), 0.07, 0.07, 4.8, seg=6)
        c.box(M['dark_grey'], (lx, ly, 4.8), (0.6, 0.35, 0.15))
        c.box(M['lamp'], (lx, ly, 4.7), (0.5, 0.28, 0.04))
    # benches on the near side
    for x in (CX - 2.0, CX + 2.0):
        c.box(M['brown'], (x, Y0 - 1.6, 0.35), (1.6, 0.4, 0.1))
        c.box(M['metal'], (x, Y0 - 1.6, 0.18), (1.4, 0.3, 0.1))
    c.object()


# ----------------------------------------------------------------------------
# 10. WAREHOUSE, CONTAINERS, CRATES, TANKS
# ----------------------------------------------------------------------------
YARD_Z = 0.21


def barn(b, cx, cy, L, W, H, rz, door_end=1, z0=0.3, side_door=False):
    """Ribbed blue arched barn. Long axis is local X, rotated by rz about Z.
    door_end = +1 / -1 picks which gable end carries the double door."""
    c, R = (cx, cy, z0), (0, 0, rz)
    b.box(M['wall_light'], (cx, cy, z0 / 2), (L, W, z0), rot=R)
    b.arch(M['blue_bld'], c, L, W, H, n=10, rot=R)
    n = max(2, int(L / 2.0))
    for i in range(n + 1):                                   # structural ribs
        b.arch(M['blue_dark'], c, 0.14, W + 0.12, H + 0.06, n=10, rot=R,
               off=(-L / 2 + 0.1 + i * (L - 0.2) / n, 0, 0))
    b.box(M['light_blue'], c, (L, 0.3, 0.1), rot=R, off=(0, 0, H + 0.02))   # ridge cap
    for e in (-1, 1):                                        # light gable end walls
        b.arch(M['wall_light'], c, 0.2, W - 0.2, H - 0.12, n=10, rot=R, off=(e * (L / 2 + 0.1), 0, 0))
    ex = door_end * (L / 2 + 0.22)
    b.box(M['door_grey'], c, (0.1, 3.0, 2.4), rot=R, off=(ex, 0, 1.2))       # double door
    b.box(M['charcoal'], c, (0.16, 0.06, 2.4), rot=R, off=(ex, 0, 1.2))      # door seam
    b.box(M['charcoal'], c, (0.16, 3.2, 0.1), rot=R, off=(ex, 0, 2.45))      # lintel
    if side_door:
        b.box(M['door_grey'], c, (0.1, 1.0, 1.9), rot=R, off=(-door_end * (L / 2 + 0.22), W / 2 - 1.3, 0.95))
    for _ in range(4):                                       # brick patches on the end wall
        yy, zz = random.uniform(-W / 2 + 1.3, W / 2 - 1.3), random.uniform(0.6, 2.2)
        b.box(M['wall_brick'], c, (0.06, 0.55, 0.28), rot=R, off=(ex - door_end * 0.02, yy, zz))


def barrel_cluster(b, x, y, nx, ny, mat):
    for i in range(nx):
        for j in range(ny):
            b.cyl(M[mat], (x + i * 0.78, y + j * 0.78, YARD_Z + 0.45), 0.35, 0.35, 0.9, seg=8)
            b.cyl(M['dark_grey'], (x + i * 0.78, y + j * 0.78, YARD_Z + 0.9), 0.36, 0.36, 0.05, seg=8)


def pallet_stack(b, x, y, cols=3, rows=2):
    for lvl in range(3):
        for i in range(cols - lvl):
            for j in range(rows):
                b.box(M['brick_orange'], (x + i * 1.1 + lvl * 0.55, y + j * 1.1, YARD_Z + 0.4 + lvl * 0.82),
                      (1.0, 1.0, 0.8))


def yard_tank(b, x, y):
    zc = YARD_Z + 1.3
    b.box(M['dark_grey'], (x, y, YARD_Z + 0.15), (2.4, 1.7, 0.3))
    b.cyl(M['yellow'], (x, y, zc), 1.0, 1.0, 3.0, seg=8, rot=(0, math.pi / 2, 0))
    for e in (-1, 1):
        b.cyl(M['tank_dark'], (x + e * 1.52, y, zc), 0.85, 0.85, 0.12, seg=8, rot=(0, math.pi / 2, 0))
    b.box(M['dark_grey'], (x, y, zc + 1.02), (0.5, 0.5, 0.15))


def box_trailer(b, x, y):
    b.box(M['dark_grey'], (x, y, YARD_Z + 0.45), (4.0, 1.4, 0.3))
    b.box(M['white'], (x, y, YARD_Z + 1.6), (4.2, 1.7, 2.3))
    b.box(M['door_grey'], (x + 2.12, y, YARD_Z + 1.5), (0.05, 1.4, 2.0))
    for sx in (-1.3, -0.6):
        for sy in (-0.7, 0.7):
            b.cyl(M['tire'], (x + sx, y + sy, YARD_Z + 0.3), 0.3, 0.3, 0.25, seg=8, rot=(math.pi / 2, 0, 0))


def barrier_gate(b, x0, x1, y):
    n = 8
    for i in range(n):
        b.box(M['red'] if i % 2 == 0 else M['white'],
              (x0 + (i + 0.5) * (x1 - x0) / n, y, 1.1), ((x1 - x0) / n, 0.1, 0.12))
    for x in (x0 - 0.1, x1 + 0.1):
        b.box(M['yellow'], (x, y, 0.55), (0.3, 0.3, 1.1))


def bus_shelter(b, x, y, rz=0.0):
    c, R = (x, y, 0.0), (0, 0, rz)
    b.box(M['shelter_blue'], c, (3.0, 1.3, 0.12), rot=R, off=(0, 0, 2.3))
    b.box(M['shelter_blue'], c, (3.0, 0.15, 0.3), rot=R, off=(0, -0.62, 2.2))
    for sx in (-1.4, 1.4):
        b.box(M['metal'], c, (0.08, 0.08, 2.3), rot=R, off=(sx, -0.55, 1.15))
        b.box(M['metal'], c, (0.08, 0.08, 2.3), rot=R, off=(sx, 0.55, 1.15))
    b.box(M['glass'], c, (2.8, 0.05, 1.9), rot=R, off=(0, 0.58, 1.2))
    b.box(M['brown'], c, (1.6, 0.4, 0.1), rot=R, off=(0, 0.25, 0.55))
    b.box(M['metal'], c, (1.5, 0.05, 0.3), rot=R, off=(0, 0.45, 0.8))


def build_warehouse():
    w = Builder('Warehouse_Yard')
    # concrete yard floor
    w.slab(M['concrete'], 64.0, 28.8, 79.2, 32.0, GRASS_TOP, YARD_Z)
    w.slab(M['concrete'], 64.0, 32.0, 70.0, 40.0, GRASS_TOP, YARD_Z)
    # two ribbed arched barns: A runs along X (door on +X gable), B runs along Y (door on its front gable)
    barn(w, 58.0, 35.5, 12.0, 7.0, 3.8, 0.0, door_end=1, side_door=True)
    barn(w, 74.2, 37.5, 11.0, 8.5, 4.2, math.pi / 2, door_end=-1)
    # yard props
    yard_tank(w, 66.6, 30.4)
    yard_tank(w, 66.6, 33.0)
    box_trailer(w, 72.8, 30.6)
    pallet_stack(w, 75.7, 29.6)
    barrel_cluster(w, 68.9, 29.4, 2, 3, 'barrel_red')
    barrel_cluster(w, 68.9, 33.4, 2, 2, 'barrel_blue')
    barrier_gate(w, 71.0, 76.5, 28.95)
    # red-cab truck parked between the barns
    w.object()
    spawn(make_truck('red', 'white'), (66.6, 37.0, YARD_Z), (0, 0, math.pi / 2), name='truck')

    # street furniture on the sidewalk in front of barn A
    p = Builder('Warehouse_Street_Props')
    bus_shelter(p, 57.5, 28.1)
    p.box(M['barrel_red'], (62.2, 28.2, 0.65), (0.7, 0.7, 1.1))            # red mailbox
    p.cyl(M['grey'], (63.4, 28.2, 0.45), 0.3, 0.3, 0.9, seg=8)              # bin
    p.object()

    # trees: loose tall trees in front of barn A, dense bright forest behind
    forest(52.6, 29.2, 61.5, 31.6, sp=2.8, jit=0.8, skip=0.1, sc=(1.0, 1.4))
    forest(52.0, 39.6, 70.0, 43.9, sp=1.9, jit=0.6, skip=0.02, sc=(1.0, 1.5))
    forest(70.0, 43.4, 79.0, 44.0, sp=2.4, skip=0.5, sc=(0.8, 1.1))


# ----------------------------------------------------------------------------
# 11. COMMERCIAL BLOCK, HOUSES, KIOSK, BUS SHELTERS
# ----------------------------------------------------------------------------
def build_town():
    t = Builder('Town_Buildings')
    # suburban houses
    house(t, 88.0, 52.2, 5.0, 3.8, 2.4, M['blue_house'], M['roof_grey'])
    house(t, 88.0, 56.4, 5.0, 3.6, 2.4, M['cream'], M['roof_red'], rot=math.pi / 2)
    house(t, 88.0, 60.3, 5.0, 3.0, 2.4, M['tan'], M['roof_grey'])
    # small kiosk in the right-middle lot
    building(t, 86.0, 43.0, 3.0, 2.0, 2.2, M['white'], M['blue_bld'], M['window'], ac=False)
    # bus shelters + utility cabinets on the front sidewalk
    for x in (30.0, 46.0, 62.0, 76.0):
        bus_shelter(t, x, 7.7)
    for x in (12.0, 54.0, 90.0):
        t.box(M['grey'], (x, 7.6, 0.6), (1.2, 0.6, 1.1))
    t.object()


# ----------------------------------------------------------------------------
# 11b. COMMERCIAL ROW  (supermarket, cafe, orange shop, burgers, office towers)
# ----------------------------------------------------------------------------
def parapet(b, cx, cy, w, d, h, mat):
    z = h + 0.22
    b.box(mat, (cx, cy - d / 2, z), (w + 0.2, 0.25, 0.45))
    b.box(mat, (cx, cy + d / 2, z), (w + 0.2, 0.25, 0.45))
    b.box(mat, (cx - w / 2, cy, z), (0.25, d - 0.25, 0.45))
    b.box(mat, (cx + w / 2, cy, z), (0.25, d - 0.25, 0.45))
    b.box(M['roof_light'], (cx, cy, h + DECAL + 0.04), (w - 0.1, d - 0.1, 0.08))


def ac_unit(b, x, y, z):
    b.box(M['grey'], (x, y, z + 0.25), (1.1, 0.9, 0.5))
    b.cyl(M['dark_grey'], (x - 0.25, y, z + 0.50), 0.24, 0.24, 0.06, seg=8)
    b.cyl(M['dark_grey'], (x + 0.25, y, z + 0.50), 0.24, 0.24, 0.06, seg=8)


def facade_windows(b, cx, cy, w, d, h, glass, frame, z0=0.9, floor_h=2.2, col_w=1.9):
    rows = max(0, int((h - z0 - 0.3) / floor_h))
    cf, cr = max(1, int(w / col_w)), max(1, int(d / col_w))
    ph = floor_h * 0.55
    gw_f, gw_r = w / cf * 0.55, d / cr * 0.55
    for r in range(rows):
        z = z0 + (r + 0.5) * floor_h
        for i in range(cf):                                          # front face (-Y)
            x, fy = cx - w / 2 + (i + 0.5) * w / cf, cy - d / 2 - 0.01
            b.box(frame, (x, fy, z), (gw_f + 0.16, 0.05, ph + 0.16))
            b.box(glass, (x, fy - 0.03, z), (gw_f, 0.05, ph))
            b.box(M['trim'], (x, fy - 0.07, z - ph / 2 - 0.12), (gw_f + 0.3, 0.20, 0.08))
        for j in range(cr):                                          # right face (+X)
            y, fx = cy - d / 2 + (j + 0.5) * d / cr, cx + w / 2 + 0.01
            b.box(frame, (fx, y, z), (0.05, gw_r + 0.16, ph + 0.16))
            b.box(glass, (fx + 0.03, y, z), (0.05, gw_r, ph))
            b.box(M['trim'], (fx + 0.07, y, z - ph / 2 - 0.12), (0.20, gw_r + 0.3, 0.08))
    for r in range(1, rows + 1):                                     # floor bands
        z = z0 + r * floor_h - 0.05
        b.box(M['trim'], (cx, cy - d / 2 - 0.04, z), (w + 0.1, 0.1, 0.14))
        b.box(M['trim'], (cx + w / 2 + 0.04, cy + 0.03, z), (0.1, d + 0.04, 0.14))


def rear_windows(b, cx, cy, w, d, h, glass, frame, z0=0.9, floor_h=2.2, col_w=1.9):
    """Windows + floor bands for the BACK (+Y) and WEST (-X) faces (facade_windows only does front / east)."""
    rows = max(0, int((h - z0 - 0.3) / floor_h))
    cf, cr = max(1, int(w / col_w)), max(1, int(d / col_w))
    ph = floor_h * 0.55
    gw_f, gw_r = w / cf * 0.55, d / cr * 0.55
    for r in range(rows):
        z = z0 + (r + 0.5) * floor_h
        for i in range(cf):                                          # back face (+Y)
            x, by = cx - w / 2 + (i + 0.5) * w / cf, cy + d / 2 + 0.01
            b.box(frame, (x, by, z), (gw_f + 0.16, 0.05, ph + 0.16))
            b.box(glass, (x, by + 0.03, z), (gw_f, 0.05, ph))
            b.box(M['trim'], (x, by + 0.07, z - ph / 2 - 0.12), (gw_f + 0.3, 0.20, 0.08))
        for j in range(cr):                                          # west face (-X)
            y, fx = cy - d / 2 + (j + 0.5) * d / cr, cx - w / 2 - 0.01
            b.box(frame, (fx, y, z), (0.05, gw_r + 0.16, ph + 0.16))
            b.box(glass, (fx - 0.03, y, z), (0.05, gw_r, ph))
            b.box(M['trim'], (fx - 0.07, y, z - ph / 2 - 0.12), (0.20, gw_r + 0.3, 0.08))
    for r in range(1, rows + 1):                                     # floor bands
        z = z0 + r * floor_h - 0.05
        b.box(M['trim'], (cx, cy + d / 2 + 0.04, z), (w + 0.1, 0.1, 0.14))
        b.box(M['trim'], (cx - w / 2 - 0.04, cy - 0.03, z), (0.1, d + 0.04, 0.14))


def shopfront(b, cx, cy, w, d, awning=('red', 'white'), door_x=0.0, right_glass=True):
    fy = cy - d / 2 - 0.02
    gw = w - 0.9
    b.box(M['shop_glass'], (cx, fy, 1.35), (gw, 0.05, 2.1))
    b.box(M['trim'], (cx, fy, 0.18), (gw + 0.2, 0.12, 0.36))
    n = max(1, int(gw / 1.6))
    for i in range(n + 1):
        b.box(M['charcoal'], (cx - gw / 2 + i * gw / n, fy - 0.03, 1.4), (0.08, 0.08, 2.3))
    b.box(M['charcoal'], (cx, fy - 0.03, 2.45), (gw + 0.1, 0.08, 0.1))
    b.box(M['door_grey'], (cx + door_x, fy - 0.05, 1.1), (1.3, 0.07, 2.1))
    b.box(M['glass'], (cx + door_x, fy - 0.09, 1.3), (1.0, 0.04, 1.4))
    if awning:
        na = max(2, int(w / 0.55))
        for i in range(na):
            x = cx - w / 2 + (i + 0.5) * w / na
            mat = M[awning[i % 2]]
            b.box(mat, (x, fy - 0.55, 2.85), (w / na, 1.1, 0.07), rot=(0.38, 0, 0))
            b.box(mat, (x, fy - 1.05, 2.62), (w / na, 0.05, 0.3))
    if right_glass:
        fx = cx + w / 2 + 0.02
        b.box(M['shop_glass'], (fx, cy, 1.35), (0.05, d - 0.9, 2.1))
        b.box(M['trim'], (fx, cy, 0.18), (0.12, d - 0.7, 0.36))
        for i in range(3):
            b.box(M['charcoal'], (fx + 0.03, cy - (d - 0.9) / 2 + i * (d - 0.9) / 2, 1.4), (0.08, 0.08, 2.3))


def commercial_building(b, cx, cy, w, d, h, wall, trim, glass, frame, shop=True,
                        awning=('red', 'white'), n_ac=2, bricks=4):
    b.box(wall, (cx, cy, h / 2), (w, d, h))
    parapet(b, cx, cy, w, d, h, trim)
    for sx in (-1, 1):                                                # corner pilasters
        b.box(M['trim'], (cx + sx * w / 2, cy - d / 2, h / 2), (0.3, 0.3, h))
    z0 = 3.0 if shop else 0.9
    facade_windows(b, cx, cy, w, d, h, glass, frame, z0=z0)
    if shop:
        shopfront(b, cx, cy, w, d, awning=awning, door_x=random.choice((-1.0, 0.0, 1.0)))
    else:
        b.box(M['door_grey'], (cx, cy - d / 2 - 0.05, 1.0), (1.4, 0.07, 2.0))
        b.box(M['trim'], (cx, cy - d / 2 - 0.2, 2.15), (2.0, 0.6, 0.12))
    for _ in range(n_ac):
        ac_unit(b, cx + random.uniform(-w / 3, w / 3), cy + random.uniform(-d / 4, d / 4), h + 0.08)
    for _ in range(bricks):
        zz = random.uniform(z0, max(z0 + 0.3, h - 0.8))
        b.box(M['wall_brick'], (cx + random.uniform(-w / 2 + 0.5, w / 2 - 0.5), cy - d / 2 - 0.03, zz),
              (0.5, 0.05, 0.26))


def build_commercial_row():
    c = Builder('Commercial_Row')
    # front sidewalk strip along the shopfronts
    c.slab(M['sidewalk'], 50.8, 49.8, 79.2, 50.5, GRASS_TOP, GRASS_TOP + 0.03)
    FY, BY = 53.0, 58.9
    # front row: cafe, SUPERMARKET, orange shop, BURGERS corner
    commercial_building(c, 54.0, FY, 6.0, 5.2, 3.4, M['cream'], M['roof_brown'], M['window'], M['dark_grey'],
                        awning=('brown', 'cream'), n_ac=1)
    commercial_building(c, 61.8, FY, 9.6, 6.0, 4.8, M['wall_light'], M['trim'], M['window'], M['dark_grey'],
                        awning=None, n_ac=3)
    commercial_building(c, 69.0, FY, 5.4, 5.0, 3.6, M['white'], M['orange'], M['window'], M['dark_grey'],
                        awning=('white_stripe', 'grey'), n_ac=2)
    commercial_building(c, 75.6, FY, 5.0, 4.6, 3.4, M['cream'], M['red'], M['window'], M['dark_grey'],
                        awning=('red', 'white_stripe'), n_ac=1)
    # back row (old office towers) is now a neighbourhood row - see build_neighborhood_row().
    # The towers are still "built" on a throw-away mesh so the random stream, and with it every
    # tree / car position elsewhere in the scene, stays exactly as before.
    junk = Builder('discard')
    commercial_building(junk, 53.5, BY, 5.5, 5.4, 8.0, M['white'], M['trim'], M['window'], M['dark_grey'],
                        shop=False, n_ac=2)
    commercial_building(junk, 60.5, BY, 6.5, 5.5, 9.5, M['charcoal'], M['dark_grey'], M['tower_glass'], M['grey'],
                        shop=False, n_ac=2, bricks=0)
    commercial_building(junk, 67.5, BY, 6.0, 5.4, 7.5, M['white'], M['trim'], M['window'], M['dark_grey'],
                        shop=False, n_ac=2)
    commercial_building(junk, 74.5, BY, 6.5, 5.4, 9.0, M['white'], M['trim'], M['window'], M['dark_grey'],
                        shop=False, n_ac=2)
    junk.bm.free()
    # SUPERMARKET sign block above the entrance
    sx, sy = 61.8 + 0.8, FY - 3.0
    c.box(M['sign_red'], (sx, sy - 0.24, 5.0), (4.8, 0.52, 1.3))
    c.box(M['trim'], (sx, sy - 0.25, 5.72), (4.9, 0.55, 0.12))
    # BURGERS board + round burger sign on a pole
    c.box(M['sign_red'], (75.6, FY - 2.55, 3.95), (3.4, 0.3, 0.9))
    c.cyl(M['dark_grey'], (73.6, FY - 3.0, 2.6), 0.07, 0.07, 5.2, seg=6)
    c.cyl(M['orange'], (73.6, FY - 3.0, 5.1), 0.85, 0.85, 0.15, seg=14, rot=(math.pi / 2, 0, 0))
    c.cyl(M['yellow'], (73.6, FY - 3.1, 5.1), 0.6, 0.6, 0.06, seg=14, rot=(math.pi / 2, 0, 0))
    # benches and bins on the front sidewalk, planters
    for x in (57.8, 65.8):
        c.box(M['brown'], (x, 50.1, 0.62), (1.5, 0.4, 0.1))
        c.box(M['metal'], (x, 50.1, 0.35), (1.3, 0.3, 0.1))
    for x in (59.4, 72.2):
        c.cyl(M['grey'], (x, 50.1, 0.62), 0.28, 0.28, 0.9, seg=8)
    c.object()
    text_obj('SUPERMARKET', (sx, sy - 0.5 - DECAL - 0.02, 5.0), (math.pi / 2, 0, 0), 0.62, M['line_white'])
    text_obj('BURGERS', (75.6, FY - 2.7 - DECAL - 0.02, 3.95), (math.pi / 2, 0, 0), 0.6, M['line_white'])
    # small street trees beside the orange shop and at the block ends
    for x, y in ((72.2, 50.9), (78.4, 51.0), (51.4, 50.8)):
        spawn(random.choice(TREE_PROTOS), (x, y, GRASS_TOP), (0, 0, random.uniform(0, 6)), (0.8, 0.8, 0.8), 'tree')


# ----------------------------------------------------------------------------
# 12. STREETLIGHTS, TRAFFIC LIGHTS
# ----------------------------------------------------------------------------
def beam(b, mat, p0, p1, t=0.1):
    """Box between two points that lie in a YZ plane (constant X)."""
    dy, dz = p1[1] - p0[1], p1[2] - p0[2]
    b.box(mat, ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2, (p0[2] + p1[2]) / 2),
          (t, math.hypot(dy, dz), t), rot=(math.atan2(dz, dy), 0, 0))


def make_streetlight():
    s = Builder('light_proto')
    s.cyl(M['dark_grey'], (0, 0, 2.6), 0.10, 0.07, 5.2, seg=6)
    beam(s, M['dark_grey'], (0, 0, 5.1), (0, -0.7, 5.6), 0.11)
    beam(s, M['dark_grey'], (0, -0.7, 5.6), (0, -2.1, 5.55), 0.10)
    s.box(M['dark_grey'], (0, -2.2, 5.5), (0.35, 0.9, 0.12))
    s.box(M['lamp'], (0, -2.2, 5.43), (0.28, 0.75, 0.04))
    return s.mesh()


def make_traffic_light():
    s = Builder('tl_proto')
    s.cyl(M['dark_grey'], (0, 0, 1.5), 0.07, 0.07, 3.0, seg=5)
    s.box(M['charcoal'], (0, 0, 3.2), (0.3, 0.25, 0.8))
    s.box(M['tl_red'], (0, -0.14, 3.45), (0.14, 0.04, 0.14))
    s.box(M['tl_green'], (0, -0.14, 2.95), (0.14, 0.04, 0.14))
    return s.mesh()


def build_lights():
    sl = make_streetlight()
    for x in range(12, 92, 9):
        spawn(sl, (x, 7.6, 0.0), (0, 0, 0), name='streetlight')                 # front (arm -> -Y)
        spawn(sl, (x + 4, 62.4, 0.0), (0, 0, math.pi), name='streetlight')      # back (arm -> +Y)
    for y in range(12, 62, 9):
        spawn(sl, (7.6, y, 0.0), (0, 0, -math.pi / 2), name='streetlight')      # left
        spawn(sl, (92.4, y + 4, 0.0), (0, 0, math.pi / 2), name='streetlight')  # right
    tl = make_traffic_light()
    for ix, iy, arms in INTERS:
        if len(arms) >= 3:
            spawn(tl, (ix + 2.4, iy - 2.4, 0.0), (0, 0, 0), name='traffic_light')
            spawn(tl, (ix - 2.4, iy + 2.4, 0.0), (0, 0, math.pi), name='traffic_light')


# ----------------------------------------------------------------------------
# 13. CARS AND TRUCKS
# ----------------------------------------------------------------------------
def _wheels(b, xs, y=0.5, r=0.22, z=0.22):
    for sx in xs:
        for sy in (-y, y):
            b.cyl(M['tire'], (sx, sy, z), r, r, 0.2, seg=8, rot=(math.pi / 2, 0, 0))


def _lights(b, hx=1.05, w=0.34, z=0.5):
    for sy in (-w, w):
        b.box(M['lamp'], (hx, sy, z), (0.06, 0.2, 0.12))
        b.box(M['sign_red'], (-hx, sy, z), (0.06, 0.2, 0.12))
    b.box(M['dark_grey'], (hx, 0, 0.3), (0.1, 0.95, 0.12))
    b.box(M['dark_grey'], (-hx, 0, 0.3), (0.1, 0.95, 0.12))


def make_car(body):
    b = Builder('car_proto')
    b.box(M[body], (0, 0, 0.45), (2.1, 1.0, 0.5))
    b.box(M['glass'], (-0.1, 0, 0.9), (1.2, 0.92, 0.32))
    b.box(M[body], (-0.1, 0, 1.1), (1.1, 0.9, 0.1))
    _wheels(b, (-0.65, 0.65))
    _lights(b)
    return b.mesh()


def make_taxi():
    b = Builder('taxi_proto')
    b.box(M['car_yellow'], (0, 0, 0.45), (2.1, 1.0, 0.5))
    b.box(M['glass'], (-0.1, 0, 0.9), (1.2, 0.92, 0.32))
    b.box(M['car_yellow'], (-0.1, 0, 1.1), (1.1, 0.9, 0.1))
    b.box(M['white'], (-0.1, 0, 1.24), (0.45, 0.3, 0.16))
    b.box(M['charcoal'], (0, 0, 0.5), (2.16, 1.06, 0.05))
    _wheels(b, (-0.65, 0.65))
    _lights(b)
    return b.mesh()


def make_pickup(body):
    b = Builder('pickup_proto')
    b.box(M[body], (0.15, 0, 0.45), (2.5, 1.0, 0.5))
    b.box(M['glass'], (0.55, 0, 0.9), (0.85, 0.92, 0.32))
    b.box(M[body], (0.55, 0, 1.1), (0.8, 0.9, 0.1))
    b.box(M['dark_grey'], (-0.65, 0, 0.74), (1.1, 0.92, 0.06))              # bed floor
    for sy in (-0.46, 0.46):
        b.box(M[body], (-0.65, sy, 0.9), (1.1, 0.08, 0.3))
    b.box(M[body], (-1.2, 0, 0.9), (0.08, 1.0, 0.3))
    _wheels(b, (-0.8, 0.8))
    _lights(b, hx=1.4)
    return b.mesh()


def make_van(body):
    b = Builder('van_proto')
    b.box(M[body], (0, 0, 0.85), (2.4, 1.1, 1.0))
    b.box(M['glass'], (1.2, 0, 1.0), (0.06, 0.95, 0.42))
    b.box(M['glass'], (0.2, 0, 1.05), (1.0, 1.16, 0.3))
    b.box(M['dark_grey'], (0, 0, 0.32), (2.42, 1.1, 0.2))
    _wheels(b, (-0.75, 0.75), y=0.55)
    _lights(b, hx=1.2, z=0.55)
    return b.mesh()


def make_truck(cab, box):
    b = Builder('truck_proto')
    b.box(M['dark_grey'], (0, 0, 0.45), (4.8, 1.1, 0.3))
    b.box(M[cab], (1.7, 0, 1.0), (1.3, 1.2, 1.5))
    b.box(M['glass'], (2.37, 0, 1.4), (0.06, 1.0, 0.5))
    b.box(M[box], (-0.5, 0, 1.3), (3.4, 1.35, 1.9))
    for sx in (-1.6, -0.4, 1.7):
        for sy in (-0.55, 0.55):
            b.cyl(M['tire'], (sx, sy, 0.28), 0.28, 0.28, 0.22, seg=8, rot=(math.pi / 2, 0, 0))
    return b.mesh()


def build_traffic():
    cars = [make_car(n) for n in ('car_red', 'car_blue', 'car_white', 'car_grey',
                                  'car_green', 'car_black', 'car_white', 'car_blue', 'car_red')]
    cars += [make_taxi(), make_taxi(), make_pickup('car_red'), make_pickup('car_blue'),
             make_van('car_white'), make_van('car_grey')]
    trucks = [make_truck('red', 'white'), make_truck('car_blue', 'white'), make_truck('yellow', 'blue_bld'),
              make_truck('white', 'white')]
    placed = []

    def free(x, y, dmin):
        return all((x - px) ** 2 + (y - py) ** 2 > dmin ** 2 for px, py in placed)

    weights = [r[3] - r[2] for r in ROADS]
    total, made, tries, n_cars = 120, 0, 0, 110
    while made < total and tries < 8000:
        tries += 1
        o, cc, a, bb, off = random.choices(ROADS, weights)[0]
        t = random.uniform(a + 2, bb - 2)
        s = random.choice((-1, 1))
        if o == 'H':
            x, y, rz = t, cc + s * off, (0.0 if s < 0 else math.pi)
        else:
            x, y, rz = cc + s * off, t, (math.pi / 2 if s > 0 else -math.pi / 2)
        truck = made >= n_cars
        if near_inter(x, y) or not free(x, y, 5.2 if truck else 3.4):
            continue
        spawn(random.choice(trucks if truck else cars), (x, y, 0.12), (0, 0, rz), name='truck' if truck else 'car')
        placed.append((x, y))
        made += 1

    # parked cars: hospital lot (perpendicular bays) and right-middle lot under the canopy
    for i in range(4):
        if random.random() < 0.85:
            spawn(random.choice(cars), (29.5 + i * 2.6, 51.0, GRASS_TOP + 0.03), (0, 0, math.pi / 2), name='parked')
    lot = Builder('Parking_Lot')
    lot.slab(M['asphalt'], 84.8, 28.8, 91.7, 44.2, GRASS_TOP, GRASS_TOP + 0.03)
    lot.object()
    for j in range(6):
        for x in (86.2, 90.0):
            if random.random() < 0.6:
                spawn(random.choice(cars), (x, 30.4 + j * 2.2, GRASS_TOP + 0.03), (0, 0, 0), name='parked')
    # delivery trucks in the warehouse yard


# ----------------------------------------------------------------------------
# 14. CAMERA, LIGHTING, WORLD, RENDER SETTINGS
# ----------------------------------------------------------------------------
def setup_scene():
    cx, cy = SX / 2, SY / 2
    az, el = math.radians(CAM_AZIMUTH_DEG), math.radians(CAM_ELEVATION_DEG)
    loc = (cx + CAM_DISTANCE * math.cos(el) * math.sin(az),
           cy - CAM_DISTANCE * math.cos(el) * math.cos(az),
           CAM_DISTANCE * math.sin(el))
    cd = bpy.data.cameras.new('Camera')
    cd.lens = 40
    cd.clip_start = 0.1
    cd.clip_end = 1000
    if USE_ORTHO:
        cd.type = 'ORTHO'
        cd.ortho_scale = 130
    cam = bpy.data.objects.new('Camera', cd)
    cam.location = loc
    COLL.objects.link(cam)
    target = bpy.data.objects.new('CamTarget', None)
    target.location = (cx, cy, 2.0)
    COLL.objects.link(target)
    con = cam.constraints.new('TRACK_TO')
    con.target = target
    con.track_axis = 'TRACK_NEGATIVE_Z'
    con.up_axis = 'UP_Y'
    scene.camera = cam

    # key sun (front-left, high) + soft cool fill
    sd = bpy.data.lights.new('Sun_Key', 'SUN')
    sd.energy, sd.angle, sd.color = 3.8, math.radians(6), (1.0, 0.96, 0.90)
    sun = bpy.data.objects.new('Sun_Key', sd)
    sun.rotation_euler = (math.radians(52), 0, math.radians(-35))
    COLL.objects.link(sun)
    fd = bpy.data.lights.new('Sun_Fill', 'SUN')
    fd.energy, fd.angle, fd.color = 1.2, math.radians(25), (0.75, 0.85, 1.0)
    fill = bpy.data.objects.new('Sun_Fill', fd)
    fill.rotation_euler = (math.radians(60), 0, math.radians(150))
    COLL.objects.link(fill)

    # world: bright ambient for lighting, dark-grey backdrop for camera rays
    world = bpy.data.worlds.new('World')
    world.use_nodes = True
    nt = world.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    amb = nt.nodes.new('ShaderNodeBackground')
    amb.inputs['Color'].default_value = (0.55, 0.60, 0.66, 1)
    amb.inputs['Strength'].default_value = 0.8
    bg = nt.nodes.new('ShaderNodeBackground')
    bg.inputs['Color'].default_value = (0.055, 0.055, 0.06, 1)
    bg.inputs['Strength'].default_value = 1.0
    lp = nt.nodes.new('ShaderNodeLightPath')
    mix = nt.nodes.new('ShaderNodeMixShader')
    out = nt.nodes.new('ShaderNodeOutputWorld')
    nt.links.new(lp.outputs['Is Camera Ray'], mix.inputs['Fac'])
    nt.links.new(amb.outputs['Background'], mix.inputs[1])
    nt.links.new(bg.outputs['Background'], mix.inputs[2])
    nt.links.new(mix.outputs['Shader'], out.inputs['Surface'])
    scene.world = world

    for eng in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE'):
        try:
            scene.render.engine = eng
            break
        except TypeError:
            continue
    try:
        scene.eevee.taa_render_samples = 64
    except Exception:
        pass
    try:
        scene.view_settings.view_transform = 'Standard'
    except Exception:
        pass
    scene.render.resolution_x, scene.render.resolution_y = RENDER_W, RENDER_H
    scene.render.film_transparent = False

    # viewport near clip = 0.1 in every 3D view of every workspace
    for scr in bpy.data.screens:
        for area in scr.areas:
            if area.type == 'VIEW_3D':
                for sp in area.spaces:
                    if sp.type == 'VIEW_3D':
                        sp.clip_start = 0.1


# ----------------------------------------------------------------------------
# 15. BACKDROP  (suburbs, countryside, far skyline, hills, gradient sky + haze)
#     Everything lives OUTSIDE the 100 x 70 town, in its own collection, and uses
#     its own random generator, so the town itself never changes.
# ----------------------------------------------------------------------------
BACKDROP = True                      # False = the old floating-model look
HAZE_START, HAZE_END = 90.0, 650.0   # camera distance where haze begins / hides everything
SKY_HORIZON = (0.62, 0.78, 0.92)     # linear RGB, haze uses this colour too
SKY_ZENITH = (0.22, 0.50, 0.90)
GZ = -0.04                           # ground level outside the town


def _sky_group():
    old = bpy.data.node_groups.get('RK_Sky')
    if old:
        bpy.data.node_groups.remove(old)
    g = bpy.data.node_groups.new('RK_Sky', 'ShaderNodeTree')
    out = g.nodes.new('NodeGroupOutput')
    for name, col in (('Horizon', SKY_HORIZON), ('Zenith', SKY_ZENITH)):
        g.interface.new_socket(name, in_out='OUTPUT', socket_type='NodeSocketColor')
        n = g.nodes.new('ShaderNodeRGB')
        n.name = name
        n.outputs[0].default_value = (col[0], col[1], col[2], 1.0)
        g.links.new(n.outputs[0], out.inputs[name])
    return g


def build_backdrop():
    rng = random.Random(99)
    sky = _sky_group()
    coll = bpy.data.collections.new('Backdrop')
    scene.collection.children.link(coll)

    def group_node(nt):
        n = nt.nodes.new('ShaderNodeGroup')
        n.node_tree = sky
        return n

    # --- gradient sky (camera rays only; the ambient light is unchanged) ------------
    nt = scene.world.node_tree
    bg = max((n for n in nt.nodes if n.type == 'BACKGROUND'),
             key=lambda n: n.inputs['Strength'].default_value)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    rng_node = nt.nodes.new('ShaderNodeMapRange')
    rng_node.inputs['From Min'].default_value = 0.0
    rng_node.inputs['From Max'].default_value = 0.45
    col = group_node(nt)
    sub, mul, add = (nt.nodes.new('ShaderNodeVectorMath') for _ in range(3))
    sub.operation, mul.operation, add.operation = 'SUBTRACT', 'SCALE', 'ADD'
    nt.links.new(tc.outputs['Generated'], sep.inputs[0])
    nt.links.new(sep.outputs['Z'], rng_node.inputs['Value'])
    nt.links.new(col.outputs['Zenith'], sub.inputs[0])
    nt.links.new(col.outputs['Horizon'], sub.inputs[1])
    nt.links.new(sub.outputs[0], mul.inputs[0])
    nt.links.new(rng_node.outputs['Result'], mul.inputs['Scale'])
    nt.links.new(col.outputs['Horizon'], add.inputs[0])
    nt.links.new(mul.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], bg.inputs['Color'])

    # --- hazed copies of materials ---------------------------------------------------
    cache = {}

    def hz(mat):
        if mat.name in cache:
            return cache[mat.name]
        m = mat.copy()
        m.name = 'BD_' + mat.name
        t = m.node_tree
        out = next(n for n in t.nodes if n.type == 'OUTPUT_MATERIAL')
        surf = out.inputs['Surface'].links[0].from_socket
        cam = t.nodes.new('ShaderNodeCameraData')
        fac = t.nodes.new('ShaderNodeMapRange')
        fac.inputs['From Min'].default_value = HAZE_START
        fac.inputs['From Max'].default_value = HAZE_END
        em = t.nodes.new('ShaderNodeEmission')
        mix = t.nodes.new('ShaderNodeMixShader')
        t.links.new(cam.outputs['View Distance'], fac.inputs['Value'])
        t.links.new(group_node(t).outputs['Horizon'], em.inputs['Color'])
        t.links.new(fac.outputs['Result'], mix.inputs['Fac'])
        t.links.new(surf, mix.inputs[1])
        t.links.new(em.outputs[0], mix.inputs[2])
        t.links.new(mix.outputs[0], out.inputs['Surface'])
        cache[mat.name] = m
        return m

    def flat(name, rgb):
        return hz(M[name] if name in M else mk(name, rgb, 0.95))

    def hazed_mesh(me):
        for i, m in enumerate(me.materials):
            me.materials[i] = hz(m)
        return me

    def put(me, loc, rz=0.0, s=(1, 1, 1), name='bd'):
        ob = bpy.data.objects.new('bd_' + name, me)
        ob.location, ob.rotation_euler, ob.scale = loc, (0, 0, rz), s
        coll.objects.link(ob)
        return ob

    def slab(b, mat, x0, y0, x1, y1, z0, z1):
        b.slab(hz(M[mat]), x0, y0, x1, y1, z0, z1)

    # --- ground: a frame around the town (never covers the sunken court) -------------
    g = Builder('bd_ground')
    FAR = 1500
    for r in ((-FAR, -FAR, FAR, 0), (-FAR, SY, FAR, FAR), (-FAR, 0, 0, SY), (SX, 0, FAR, SY)):
        slab(g, 'grass', *r, GZ - 0.5, GZ)
    # soften the town's white outer rim with a grass verge, leaving gaps for the roads
    road_x, road_y = (5, 19, 48, 82, 95), (5, 26, 47, 65)
    for y0, y1 in ((0.0, 2.6), (SY - 2.6, SY)):
        edges = [0.0] + [v for x in road_x for v in (x - 2.2, x + 2.2)] + [SX]
        for a, b_ in zip(edges[::2], edges[1::2]):
            if b_ - a > 0.3:
                slab(g, 'grass', a, y0, b_, y1, 0.0, 0.08)
    slab(g, 'grass', 0.0, 7.2, 2.6, SY - 7.2, 0.0, 0.08)
    edges = [2.6] + [v for y in road_y for v in (y - 2.2, y + 2.2)] + [SY - 2.6]
    for a, b_ in zip(edges[::2], edges[1::2]):
        if b_ - a > 0.3:
            slab(g, 'grass', SX - 2.6, a, SX, b_, 0.0, 0.08)
    put(g.mesh(), (0, 0, 0), name='ground')

    # --- roads that continue out of town ---------------------------------------------
    rd = Builder('bd_roads')
    cross_y, cross_x = (-95, -45, 106, 160), (135, 185)
    strips = []                                   # (axis, centre, start, end)
    for x in road_x:
        strips += [(1, x, 67, 230), (1, x, -150, 3)]
    for y in road_y:
        strips += [(0, y, 97, 230)] + ([(0, y, -110, 3)] if y in (5, 65) else [])
    strips += [(0, y, 3.5, 230) for y in cross_y] + [(1, x, -150, 230) for x in cross_x]
    placed = []

    def rect(axis, c, a, b_):
        return (a, c - 1.5, b_, c + 1.5) if axis == 0 else (c - 1.5, a, c + 1.5, b_)

    for st in strips:
        pieces = [rect(*st)]
        for px0, py0, px1, py1 in placed:         # cut away what is already paved
            left = []
            for a0, b0, a1, b1 in pieces:
                if a0 >= px1 or a1 <= px0 or b0 >= py1 or b1 <= py0:
                    left.append((a0, b0, a1, b1))
                    continue
                if a0 < px0:
                    left.append((a0, b0, px0, b1))
                if a1 > px1:
                    left.append((px1, b0, a1, b1))
                lo, hi = max(a0, px0), min(a1, px1)
                if b0 < py0:
                    left.append((lo, b0, hi, py0))
                if b1 > py1:
                    left.append((lo, py1, hi, b1))
            pieces = left
        for q in pieces:
            slab(rd, 'asphalt', *q, GZ - 0.1, 0.12)
        placed.append(rect(*st))
    for axis, c, a, b_ in strips:                 # dashed centre lines
        t = a + 2.0
        while t < b_ - 2.0:
            mid = t + 0.6
            x, y = (mid, c) if axis == 0 else (c, mid)
            crossing = any(q[0] - 0.8 < x < q[2] + 0.8 and q[1] - 0.8 < y < q[3] + 0.8
                           for q, o in zip(placed, strips) if o[0] != axis)
            if not crossing:
                q = rect(axis, c, t, t + 1.2)
                q = (q[0], c - 0.08, q[2], c + 0.08) if axis == 0 else (c - 0.08, q[1], c + 0.08, q[3])
                slab(rd, 'line_white', *q, 0.12, 0.17)
            t += 2.4
    put(rd.mesh(), (0, 0, 0), name='roads')

    def near_road(x, y, d):
        if any(abs(x - r) < d for r in road_x) and not -3 < y < 73:
            return True
        if any(abs(y - r) < d for r in road_y) and x > 97:
            return True
        return any(abs(y - r) < d for r in cross_y) or any(abs(x - r) < d for r in cross_x)

    # --- prototypes ------------------------------------------------------------------
    houses = []
    for st in HOUSE_STYLES:
        b = Builder('bd_house')
        b.box(M[st['wall']], (0, 0, 1.15), (3.1, 2.8, 2.3))
        b.prism(M[st['roof']], (0, 0, 2.3), 3.5, 3.2, 1.1)
        b.box(M['brown'], (-0.7, -1.43, 0.65), (0.65, 0.08, 1.25))
        for x, y, sx, sy in ((0.7, -1.43, 0.75, 0.08), (1.57, 0, 0.08, 0.75), (-1.57, 0, 0.08, 0.75),
                             (0, 1.43, 0.75, 0.08)):
            b.box(M['window'], (x, y, 1.3), (sx, sy, 0.7))
        W, F = M['fence_white'], 2.7
        for z in (0.25, 0.55):
            for x, y, sx, sy in ((0, F, 2 * F, 0.06), (-F, 0, 0.06, 2 * F), (F, 0, 0.06, 2 * F),
                                 (-1.98, -F, 1.44, 0.06), (1.28, -F, 2.84, 0.06)):      # gate gap
                b.box(W, (x, y, z), (sx, sy, 0.07))
        for i in range(13):
            v = -F + i * 0.45
            for x, y in ((v, F), (-F, v), (F, v), (v, -F)):
                if not (y == -F and -1.3 < x < -0.1):
                    b.box(W, (x, y, 0.36), (0.1, 0.1, 0.72))
        b.box(M['path'], (-0.7, -2.05, 0.05), (0.8, 1.3, 0.1))
        b.box(M['metal'], (0.15, -2.45, 0.35), (0.08, 0.08, 0.7))                     # mailbox
        b.box(M['shelter_blue'], (0.15, -2.45, 0.78), (0.3, 0.4, 0.26))
        for i in range(5):
            b.sphere(M[('pink', 'red', 'yellow')[i % 3]], (0.35 + i * 0.3, -1.75, 0.18), (0.14, 0.14, 0.14))
        houses.append(hazed_mesh(b.mesh()))
    trees = [hazed_mesh(p.copy()) for p in TREE_PROTOS]
    blocks = []
    for wall, h in (('cream', 5.0), ('wall_light', 8.0), ('brick_orange', 6.5), ('light_blue', 11.0),
                    ('tan', 4.0)):
        b = Builder('bd_block')
        b.box(M[wall], (0, 0, h / 2), (7.0, 6.0, h))
        b.box(M['roof_grey'], (0, 0, h + 0.15), (7.5, 6.5, 0.3))
        z = 1.3
        while z < h - 0.6:
            b.box(M['dark_window'], (0, 0, z), (7.3, 6.3, 0.7))
            z += 1.7
        blocks.append(hazed_mesh(b.mesh()))

    def animal(body, head, L, H, W, leg, spots=None):
        b = Builder('bd_animal')
        b.box(M[body], (0, 0, leg + H / 2), (L, W, H))
        b.box(M[head], (L / 2 + H * 0.2, 0, leg + H * 0.95), (H * 0.7, W * 0.7, H * 0.65))
        for sy in (-1, 1):
            b.box(M[head], (L / 2 + H * 0.15, sy * W * 0.27, leg + H * 1.37), (H * 0.15, H * 0.15, H * 0.25))
            for sx in (-1, 1):
                b.box(M[head], (sx * L * 0.37, sy * W * 0.32, leg / 2), (W * 0.2, W * 0.2, leg))
        b.box(M[head], (-L / 2 - 0.06, 0, leg + H * 0.8), (0.16, 0.07, 0.07))
        if spots:
            b.box(M[spots], (-L * 0.15, 0, leg + H / 2 + 0.02), (L * 0.3, W + 0.12, H * 0.75))
        return hazed_mesh(b.mesh())

    cow = animal('white', 'charcoal', 1.7, 0.85, 0.75, 0.6, 'charcoal')
    cow2 = animal('brown', 'tan', 1.7, 0.85, 0.75, 0.6, 'white')
    sheep = animal('bedding_white', 'charcoal', 1.0, 0.65, 0.65, 0.35)
    horse = animal('wood_dark', 'charcoal', 1.5, 0.7, 0.5, 0.9)
    pets = [animal('tan', 'brown', 0.6, 0.3, 0.28, 0.22), animal('white', 'brown', 0.55, 0.28, 0.26, 0.2),
            animal('orange', 'orange', 0.42, 0.22, 0.2, 0.14), animal('charcoal', 'charcoal', 0.42, 0.22, 0.2, 0.14)]
    for _ in range(46):                                      # herds on the western fields
        cx, cy = rng.uniform(-110, -10), rng.uniform(-100, 170)
        kind = rng.choice((cow, cow2, sheep, sheep, horse))
        for _ in range(rng.randint(4, 8)):
            x, y = cx + rng.uniform(-6, 6), cy + rng.uniform(-6, 6)
            if x < -6 and abs(y - 5) > 4 and abs(y - 65) > 4:
                put(kind, (x, y, GZ + 0.1), rng.uniform(0, 6.28), (1.15,) * 3, 'animal')
    for x, y in [(12.0, gy + d) for gy in NB_GAP_Y for d in (-0.2, 0.25)] + [(23.5, 30.5), (43.0, 43.0),
                                                                             (24.0, 51.0), (1.4, 28.0)]:
        put(rng.choice(pets), (x, y, GRASS_TOP + 0.04), rng.uniform(0, 6.28), name='pet')

    bird = Builder('bd_bird')
    for sy in (-1, 1):
        bird.box(M['charcoal'], (0, 0, 0), (0.16, 0.6, 0.04), rot=(sy * 0.35, 0, 0), off=(0, sy * 0.28, 0))
    bird = bird.mesh()
    for fx, fy, fz, rad in ((20, 50, 22, 14), (-30, 20, 16, 18), (70, 90, 26, 22), (110, 10, 20, 16)):
        for _ in range(9):
            ob = put(bird, (fx, fy, fz + rng.uniform(-1.5, 1.5)), name='bird')
            ph, rr = rng.uniform(0, 1.3), rad + rng.uniform(-3, 3)
            for i, e in ((0, '%.2f + %.2f * cos(frame * 0.012 + %.2f)' % (fx, rr, ph)),
                         (1, '%.2f + %.2f * sin(frame * 0.012 + %.2f)' % (fy, rr, ph))):
                ob.driver_add('location', i).driver.expression = e
            ob.driver_add('rotation_euler', 2).driver.expression = 'frame * 0.012 + %.3f' % (ph + math.pi / 2)

    def tree(x, y, lo=0.7, hi=1.3):
        s = rng.uniform(lo, hi)
        put(rng.choice(trees), (x, y, GZ), rng.uniform(0, 6.28), (s, s, s * rng.uniform(0.9, 1.2)), 'tree')

    def in_town(x, y, m):
        return -m < x < SX + m and -m < y < SY + m

    # --- near ring: suburbs on the north, south and east ------------------------------
    y = -118.0
    while y < 150:
        x = 1.0
        while x < 176:
            px, py = x + rng.uniform(-0.2, 0.2), y + rng.uniform(-0.2, 0.2)
            x += 6.4
            if in_town(px, py, 4.0) or near_road(px, py, 4.5):
                continue
            k = rng.random()
            if k < 0.62:
                put(rng.choice(houses), (px, py, GZ), rng.choice((0, 1, 2, 3)) * math.pi / 2, name='house')
                if rng.random() < 0.55:
                    tree(px + rng.choice((-2.0, 2.0)), py + 2.0, 0.4, 0.6)
                if rng.random() < 0.16:                                  # pet in the yard
                    put(rng.choice(pets), (px + rng.uniform(-0.2, 1.8), py - 2.15, GZ), rng.uniform(0, 6.28),
                        name='pet')
            elif k < 0.92:
                for _ in range(3):
                    tx, ty = px + rng.uniform(-2, 2), py + rng.uniform(-2, 2)
                    if not near_road(tx, ty, 2.8) and not in_town(tx, ty, 2.0):
                        tree(tx, ty)
        y += 7.2

    # --- middle ring: plain blocks and parks ------------------------------------------
    for i in range(-1, 30):
        for j in range(-22, 27):
            x, y = i * 15.0 + rng.uniform(-3, 3), j * 15.0 + rng.uniform(-3, 3)
            if x < 6 or (x < 182 and -124 < y < 155) or math.hypot(x - 50, y - 35) > 360:
                continue
            if near_road(x, y, 6.0):
                continue
            if rng.random() < 0.45:
                put(rng.choice(blocks), (x, y, GZ), rng.choice((0, 1)) * math.pi / 2,
                    (1, 1, rng.uniform(0.8, 1.25)), 'block')
            else:
                for _ in range(4):
                    tree(x + rng.uniform(-5, 5), y + rng.uniform(-5, 5), 1.1, 2.0)

    # --- countryside to the west (behind the turbines) ---------------------------------
    fields = [flat('bd_f%d' % i, c) for i, c in enumerate((
        (0.30, 0.55, 0.08), (0.55, 0.50, 0.10), (0.16, 0.42, 0.07), (0.42, 0.62, 0.16), (0.38, 0.26, 0.10)))]
    f = Builder('bd_fields')
    for i in range(14):
        for j in range(-15, 17):
            x1, y0 = -6.0 - i * 28, j * 30.0
            x0, y1 = x1 - 26.0, y0 + 27.5
            if not any(y0 - 2 < r < y1 + 2 for r in (5, 65)) or x1 < -112:
                f.slab(rng.choice(fields), x0, y0, x1, y1, GZ - 0.1, GZ + 0.1)
            if rng.random() < 0.4:                                   # hedgerow
                for k in range(8):
                    ty = y0 + k * 3.6
                    if abs(ty - 5) > 4 and abs(ty - 65) > 4:
                        tree(x1 + 1.0, ty, 0.6, 1.1)
            if rng.random() < 0.16:                                  # wood
                cx, cy = x0 + 13, y0 + 14
                for _ in range(22):
                    tx, ty = cx + rng.gauss(0, 5), cy + rng.gauss(0, 5)
                    if abs(ty - 5) > 4 and abs(ty - 65) > 4 and tx < -6:
                        tree(tx, ty, 1.0, 1.9)
            elif i < 3 and rng.random() < 0.08:                      # farmhouse
                if abs(y0 + 14 - 5) > 6 and abs(y0 + 14 - 65) > 6:
                    put(rng.choice(houses), (x0 + 13, y0 + 14, GZ + 0.1), rng.uniform(0, 6.28), name='farm')
    put(f.mesh(), (0, 0, 0), name='fields')

    # --- cars on the new roads ---------------------------------------------------------
    cars = [hazed_mesh(make_car(n)) for n in ('car_red', 'car_blue', 'car_white', 'car_grey')]
    lanes = []                                  # (axis, lane coordinate, start, length, direction)
    for x in road_x:
        for a, n in ((69.0, 150.0), (-145.0, 145.0)):
            lanes += [(1, x + 0.8, a, n, 1), (1, x - 0.8, a, n, -1)]
    for y in road_y:
        lanes += [(0, y - 0.8, 99.0, 128.0, 1), (0, y + 0.8, 99.0, 128.0, -1)]
    for y in cross_y:
        lanes += [(0, y - 0.8, 6.0, 220.0, 1), (0, y + 0.8, 6.0, 220.0, -1)]
    for axis, c, a, n, d in lanes:
        count = max(1, int(n / 45))
        speed = rng.uniform(0.09, 0.17)
        off = rng.uniform(0, n)
        for k in range(count):
            loc = [c, c, 0.12]
            rz = (0.0 if d > 0 else math.pi) if axis == 0 else d * math.pi / 2
            ob = put(rng.choice(cars), tuple(loc), rz, name='car')
            start = a if d > 0 else a + n
            ob.driver_add('location', axis).driver.expression = '%.2f + %d * fmod(frame * %.3f + %.2f, %.2f)' % (
                start, d, speed, off + k * n / count, n)

    # --- street lights along every new road --------------------------------------------
    lamp = hazed_mesh(make_streetlight())
    for x in road_x[1:]:
        for y in range(-142, 226, 14):
            if (y < -3 or y > 73) and all(abs(y - c) > 3 for c in cross_y):
                put(lamp, (x + 2.1, y, GZ), -math.pi / 2, name='lamp')
    for y in road_y + cross_y:
        for x in range(104 if y in road_y else 10, 226, 14):
            if all(abs(x - v) > 3 for v in road_x + cross_x):
                put(lamp, (x, y + 2.1, GZ), name='lamp')

    # --- wind farm: the town's turbine line continues, plus two rows in the fields ------
    t = Builder('bd_turbine')
    t.cyl(M['white'], (0, 0, 5.5), 0.35, 0.18, 11.0, seg=6)
    t.box(M['white'], (0.4, 0, 11.2), (1.8, 0.7, 0.7))
    tower = hazed_mesh(t.mesh())
    rotor = hazed_mesh(make_rotor())
    spots = [(1.5, y) for y in list(range(74, 180, 8)) + list(range(-100, 0, 8))]
    spots += [(x, y + (x % 7)) for x in (-48, -92) for y in range(-60, 150, 17)]
    for x, y in spots:
        if all(abs(y - c) > 5 for c in (5, 65)):
            put(tower, (x, y, GZ), name='turbine')
            spin(put(rotor, (x + 1.3, y, 11.2 + GZ), name='rotor'), rng.uniform(0, 6.28))

    # --- far skyline (north-east) -------------------------------------------------------
    towers = []
    for wall in ('tower_glass', 'wall_light', 'light_blue', 'blue_dark'):
        b = Builder('bd_tower')
        b.box(M[wall], (0, 0, 0.5), (1.0, 1.0, 1.0))
        for k in range(1, 10):
            b.box(M['dark_window' if wall != 'tower_glass' else 'light_blue'],
                  (0, 0, k / 10), (1.06, 1.06, 0.025))
        b.box(M['grey'], (0, 0, 1.02), (0.5, 0.5, 0.05))
        towers.append(hazed_mesh(b.mesh()))
    for _ in range(80):
        a, r = math.radians(rng.gauss(27, 13)), rng.uniform(250, 340)
        peak = max(0.25, 1.0 - abs(math.degrees(a) - 27) / 35)
        w = rng.uniform(8, 17)
        put(rng.choice(towers), (50 + r * math.cos(a), 35 + r * math.sin(a), GZ), rng.uniform(-0.3, 0.3),
            (w, w * rng.uniform(0.7, 1.1), rng.uniform(18, 75) * peak), 'tower')

    # --- hills all around the horizon --------------------------------------------------
    hill_protos = []
    for name, c in (('bd_hill_a', (0.12, 0.34, 0.08)), ('bd_hill_b', (0.20, 0.45, 0.10)),
                    ('bd_hill_c', (0.10, 0.26, 0.14))):
        b = Builder(name)
        r = bmesh.ops.create_icosphere(b.bm, subdivisions=3, radius=1.0)
        for v in r['verts']:
            k = 1.0 + rng.uniform(-0.09, 0.09)
            v.co.x, v.co.y, v.co.z = v.co.x * k, v.co.y * k, v.co.z * k
        b.slots.append(flat(name, c))
        hill_protos.append(b.mesh())
    for ring, n, hmin, hmax in ((400, 46, 12, 28), (540, 52, 28, 55)):
        for i in range(n):
            a = 2 * math.pi * (i + rng.uniform(-0.3, 0.3)) / n
            deg = math.degrees(a) % 360
            if ring == 400 and 0 < deg < 56:               # keep the skyline visible
                continue
            r = ring + rng.uniform(-30, 30)
            w = rng.uniform(45, 85)
            put(rng.choice(hill_protos), (50 + r * math.cos(a), 35 + r * math.sin(a), GZ - 3),
                a, (w * 0.7, w, rng.uniform(hmin, hmax)), 'hill')

    for cam in bpy.data.cameras:
        cam.clip_start, cam.clip_end = 1.0, 1500.0
    for scr in bpy.data.screens:
        for area in scr.areas:
            if area.type == 'VIEW_3D':
                for sp in area.spaces:
                    if sp.type == 'VIEW_3D':
                        sp.clip_start, sp.clip_end = 1.0, 1500.0
    print('Backdrop built: %d objects.' % len(coll.objects))


# ----------------------------------------------------------------------------
# BUILD EVERYTHING
# ----------------------------------------------------------------------------
build_base()
build_roads()
build_grass()
build_trees()
build_neighborhoods()
build_neighborhood_row()
build_bank()
build_turbines()
build_solar()
build_civic()
build_hospital()
build_court()
build_warehouse()
build_town()
build_commercial_row()
build_lights()
build_traffic()
setup_scene()
if BACKDROP:
    build_backdrop()

print("Eco-city diorama built: %d objects. Press F12 to render." % len(COLL.objects))
# bpy.ops.render.render(write_still=True)   # uncomment to render automatically
