# Builds "The Ramp" as CodeWalker XML, with Blender + Sollumz.
#   "C:\Program Files\Blender Foundation\Blender 4.5\blender.exe" -b --python build_ramp.py
# Output goes to source/ramp/xml: two drawables (.ydr.xml with embedded textures, collision and lights) and the .ytyp.xml. Convert them
# to binaries for the stream folder (see README.md).
#
# Shape (about 21 m high, curling to about 170 degrees):
#   - a 3.6 m wide concrete track (a car and a bit) with a white centre line and red LED strips along both edges, starting on a wider
#     concrete base plate
#   - a 10.5 m radius curve up to vertical, 2 m of vertical wall, a 7.5 m radius curl to 170 degrees, then 8.5 m of track upside
#     down (rising 10 degrees) back over the approach, which the car drives across before it drops off the end at 21.4 m
#   - a box truss tower right behind the wall and a box truss along the top that holds the upside-down part (it stops short of the
#     end, so nothing is in the way when the car drops off)
#   - lights: four floodlights on stands either side of the landing area, close to the ramp, each on a different part of the track
#     (bottom curve, low wall, high wall, curl); red glow along the LED strips. Night only (19:00 - 07:00)
#   - on the ground: a red LED outline around the base, a large white X where the car lands and a red LED line along the approach
# Local axes: the car drives along +Y, X is across the track, Z is up, the origin is the start of the curve on the ground.

import bpy
import math
import os
import random
import struct
import sys
from mathutils import Vector

from bl_ext.user_default.sollumz.sollumz_properties import SollumType
from bl_ext.user_default.sollumz.tools.drawablehelper import convert_objs_to_single_drawable
from bl_ext.user_default.sollumz.tools.boundhelper import convert_objs_to_single_composite
from bl_ext.user_default.sollumz.ydr.shader_materials import create_shader
from bl_ext.user_default.sollumz.ybn.collision_materials import collisionmats, create_collision_material_from_index
from bl_ext.user_default.sollumz.ydr.ydrexport import export_ydr
from bl_ext.user_default.sollumz.tools.ytyphelper import base_archetype_from_object
from bl_ext.user_default.sollumz.cwxml.ytyp import CMapTypes

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "xml")
TEX_DIR = os.path.join(HERE, "textures")

RAMP_NAME = "lc_thrusters_ramp"
MARKS_NAME = "lc_thrusters_ramp_marks"
YTYP_NAME = "lc_thrusters_ramp"

# Track
WIDTH = 3.6                 # m
THICKNESS = 0.45            # m of concrete under the driving surface
R_BOTTOM = 10.5             # m, radius from flat to vertical
WALL = 2.0                  # m of vertical wall
R_TOP = 7.5                 # m, radius of the curl over the top
END_ANGLE = 170.0           # degrees, angle of the upside-down part (0 = flat, 90 = vertical, 180 = upside down)
CEILING = 8.5               # m of upside-down track after the curl
STEP_ANGLE = 1.5            # degrees between profile points on the curves

# Base plate under the start of the track
PLATE_WIDTH = 6.0           # m
PLATE_FROM = -7.0           # m
PLATE_TO = 1.0              # m, ends under the track
PLATE_TOP = 0.04            # m above the ground, the track starts at this height
PLATE_BEVEL = 0.4           # m, sloped edges down to the ground

# Details
LINE_WIDTH = 0.15           # m, white centre line
LED_SIZE = 0.12             # m, red LED strip on each edge (height)
LED_OUT = 0.06              # m, how far it stands out of the side

# Truss
TRUSS_WIDTH = WIDTH + 0.8   # m, across the track, for the tower and the top truss
TOWER_DEPTH = 1.6           # m
TOP_TRUSS_HEIGHT = 1.2      # m
TOP_TRUSS_OVERHANG = -1.0   # m past the end of the upside-down part (negative: stops before it)
CHORD = 0.12                # m, main tubes
LACE = 0.05                 # m, diagonals and rungs
BAY = 1.5                   # m between rungs

# Lights. Intensity and falloff in game units (falloff = range in m). The game dims a light by (1 - d) / (1 + d^2 * exponent), with
# d = distance / falloff, and multiplies by the intensity. A street light gives about 1.3 on the pavement under it (intensity 32,
# falloff 18, exponent 96); the floodlights give FLOOD_BRIGHTNESS where they land. LIGHT_SCALE scales all of them
LIGHT_SCALE = 1.0
LIGHT_EXPONENT = 32.0
FLOOD_BRIGHTNESS = 0.2      # where each floodlight lands
FLOOD_COLOR = (1.0, 0.96, 0.9)
NIGHT_HOURS = list(range(0, 7)) + list(range(19, 24))
LED_COLOR = (1.0, 0.06, 0.04)
LED_GLOW_SPACING = 6.0      # m between red glow lights along each strip

# Ground markings
X_CENTER_Y = -30.0          # m, where the car lands (the X crosses there)
X_ARM = 22.0                # m, length of each arm of the X from the centre (stops short of the plate)
X_ANGLE = 32.0              # degrees between each line of the X and the approach
X_LINE_WIDTH = 0.35         # m
LED_LINE_X = -22.0          # m, red LED line along the approach, on the left
LED_LINE_FROM = -95.0       # m
LED_LINE_TO = -8.0          # m
OUTLINE_X = TRUSS_WIDTH / 2 + 1.5   # m, red LED outline around the base
OUTLINE_FROM = 1.3          # m
OUTLINE_MARGIN = 1.5        # m behind the tower
MARK_HEIGHT = 0.03          # m above the ground


# -------------------------------------------------------------------------------------------------------------------------------------
# Textures (uncompressed A8R8G8B8 DDS with mipmaps, CodeWalker reads them on import)
# -------------------------------------------------------------------------------------------------------------------------------------

def write_dds(path, size, pixel):
    """pixel(x, y) -> (r, g, b) in 0..255. Writes the full mip chain."""
    levels = []
    base = [[pixel(x, y) for x in range(size)] for y in range(size)]
    levels.append(base)
    while len(levels[-1]) > 1:
        prev = levels[-1]
        half = len(prev) // 2
        level = []
        for y in range(half):
            row = []
            for x in range(half):
                quad = (prev[2 * y][2 * x], prev[2 * y][2 * x + 1], prev[2 * y + 1][2 * x], prev[2 * y + 1][2 * x + 1])
                row.append(tuple(sum(c[i] for c in quad) // 4 for i in range(3)))
            level.append(row)
        levels.append(level)

    DDSD_CAPS, DDSD_HEIGHT, DDSD_WIDTH, DDSD_PITCH, DDSD_PIXELFORMAT, DDSD_MIPMAPCOUNT = 0x1, 0x2, 0x4, 0x8, 0x1000, 0x20000
    DDPF_ALPHAPIXELS, DDPF_RGB = 0x1, 0x40
    DDSCAPS_COMPLEX, DDSCAPS_TEXTURE, DDSCAPS_MIPMAP = 0x8, 0x1000, 0x400000
    header = struct.pack(
        "<4sIIIIIII44sIIIIIIIIIIIII",
        b"DDS ", 124,
        DDSD_CAPS | DDSD_HEIGHT | DDSD_WIDTH | DDSD_PITCH | DDSD_PIXELFORMAT | DDSD_MIPMAPCOUNT,
        size, size, size * 4, 0, len(levels), b"\0" * 44,
        32, DDPF_RGB | DDPF_ALPHAPIXELS, 0, 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000,
        DDSCAPS_COMPLEX | DDSCAPS_TEXTURE | DDSCAPS_MIPMAP, 0, 0, 0, 0,
    )
    data = bytearray()
    for level in levels:
        for row in level:
            for r, g, b in row:
                data += bytes((b, g, r, 255))
    with open(path, "wb") as f:
        f.write(header)
        f.write(data)


def build_textures():
    os.makedirs(TEX_DIR, exist_ok=True)
    rng = random.Random(7)

    # Concrete: light grey cast concrete, soft blotches in a few octaves of value noise, fine grain and a faint joint every 2 m along
    # the track (the texture covers 4 x 4 m, so the joints fall at v = 0 and 0.5)
    size = 256
    octaves = []
    for cells in (4, 8, 16, 32):
        grid = [[rng.random() for _ in range(cells)] for _ in range(cells)]
        octaves.append((cells, grid))

    def noise(x, y):
        value, weight_sum = 0.0, 0.0
        for i, (cells, grid) in enumerate(octaves):
            fx, fy = x / size * cells, y / size * cells
            x0, y0 = int(fx), int(fy)
            tx, ty = fx - x0, fy - y0
            tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
            a = grid[y0 % cells][x0 % cells]
            b = grid[y0 % cells][(x0 + 1) % cells]
            c = grid[(y0 + 1) % cells][x0 % cells]
            d = grid[(y0 + 1) % cells][(x0 + 1) % cells]
            weight = 0.5 ** i
            value += ((a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty) * weight
            weight_sum += weight
        return value / weight_sum

    def concrete(x, y):
        v = 178 + (noise(x, y) - 0.5) * 30 + rng.uniform(-5, 5)
        if y % (size // 2) < 2:
            v -= 18
        v = max(0, min(255, int(v)))
        return (v, v, int(v * 0.985))

    write_dds(os.path.join(TEX_DIR, "lcr_concrete.dds"), size, concrete)

    # Galvanised steel of the truss
    def steel(x, y):
        v = max(0, min(255, int(150 + (noise(x, y) - 0.5) * 24 + rng.uniform(-6, 6))))
        return (v, v + 2, v + 5)

    write_dds(os.path.join(TEX_DIR, "lcr_steel.dds"), 64, steel)
    write_dds(os.path.join(TEX_DIR, "lcr_paint_white.dds"), 16, lambda x, y: (235, 235, 230))
    write_dds(os.path.join(TEX_DIR, "lcr_led_red.dds"), 16, lambda x, y: (255, 18, 12))
    write_dds(os.path.join(TEX_DIR, "lcr_fixture.dds"), 16, lambda x, y: (28, 28, 30))
    write_dds(os.path.join(TEX_DIR, "lcr_lamp.dds"), 16, lambda x, y: (255, 248, 235))


# -------------------------------------------------------------------------------------------------------------------------------------
# Ramp profile
# -------------------------------------------------------------------------------------------------------------------------------------

def ramp_profile():
    """Points along the driving surface in the YZ plane: list of (y, z, angle in radians, arc length)."""
    points = []

    def add(y, z, angle):
        z += PLATE_TOP
        if points:
            py, pz, _, ps = points[-1]
            length = math.hypot(y - py, z - pz)
            if length < 1e-4:
                return
            points.append((y, z, angle, ps + length))
        else:
            points.append((y, z, angle, 0.0))

    steps = int(round(90.0 / STEP_ANGLE))
    for i in range(steps + 1):
        a = math.radians(90.0 * i / steps)
        add(R_BOTTOM * math.sin(a), R_BOTTOM * (1 - math.cos(a)), a)

    for i in range(1, 6):
        add(R_BOTTOM, R_BOTTOM + WALL * i / 5, math.radians(90.0))

    cy, cz = R_BOTTOM - R_TOP, R_BOTTOM + WALL
    steps = int(round((END_ANGLE - 90.0) / STEP_ANGLE))
    for i in range(steps + 1):
        a = math.radians(90.0 + (END_ANGLE - 90.0) * i / steps)
        add(cy + R_TOP * math.sin(a), cz - R_TOP * math.cos(a), a)

    a = math.radians(END_ANGLE)
    y0, z0 = cy + R_TOP * math.sin(a), cz - R_TOP * math.cos(a)
    steps = int(round(CEILING / 0.5))
    for i in range(1, steps + 1):
        t = CEILING * i / steps
        add(y0 + math.cos(a) * t, z0 + math.sin(a) * t, a)

    return points


def surface_normal(angle):
    """Unit normal of the driving surface (points to where the car is), as (y, z)."""
    return (-math.sin(angle), math.cos(angle))


def offset(point, along_normal):
    y, z, angle, _ = point
    ny, nz = surface_normal(angle)
    return (y + ny * along_normal, z + nz * along_normal)


def deck_back_at_y(profile, y, upper):
    """Height of the back of the track at 'y' (the track passes over itself, so 'upper' picks the highest or the lowest part)."""
    hits = []
    backs = [offset(p, -THICKNESS) for p in profile]
    for (y0, z0), (y1, z1) in zip(backs, backs[1:]):
        if (y0 - y) * (y1 - y) <= 0 and abs(y1 - y0) > 1e-6:
            t = (y - y0) / (y1 - y0)
            hits.append(z0 + (z1 - z0) * t)
    if not hits:
        return None
    return max(hits) if upper else min(hits)


# -------------------------------------------------------------------------------------------------------------------------------------
# Mesh helpers
# -------------------------------------------------------------------------------------------------------------------------------------

def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def normalize(v):
    length = math.sqrt(sum(c * c for c in v))
    return tuple(c / length for c in v)


def add(a, b, scale=1.0):
    return tuple(a[i] + b[i] * scale for i in range(3))


def face_normal(corners):
    a = [corners[1][i] - corners[0][i] for i in range(3)]
    b = [corners[2][i] - corners[1][i] for i in range(3)]
    return cross(a, b)


class MeshBuilder:
    """Collects polygons with their UVs and material slot. Every polygon gets its own vertices, weld() merges them afterwards."""

    def __init__(self):
        self.verts = []
        self.faces = []
        self.uvs = []
        self.mats = []

    def quad(self, corners, uvs, mat=0):
        base = len(self.verts)
        self.verts.extend(corners)
        self.faces.append(tuple(range(base, base + len(corners))))
        self.uvs.append(uvs)
        self.mats.append(mat)

    def facing(self, corners, uvs, direction, mat=0):
        """Adds the polygon wound so its normal points along 'direction'."""
        n = face_normal(corners)
        if sum(n[i] * direction[i] for i in range(3)) < 0:
            corners, uvs = list(reversed(corners)), list(reversed(uvs))
        self.quad(corners, uvs, mat)

    def box(self, p0, p1, size, mat=0, up=(0.0, 0.0, 1.0)):
        """Square beam of side 'size' from p0 to p1."""
        ax = [p1[i] - p0[i] for i in range(3)]
        length = math.sqrt(sum(c * c for c in ax))
        if length < 1e-4:
            return
        ax = [c / length for c in ax]
        if abs(sum(ax[i] * up[i] for i in range(3))) > 0.95:
            up = (1.0, 0.0, 0.0)
        side = normalize(cross(ax, up))
        top = cross(side, ax)
        h = size / 2
        corners = []
        for p in (p0, p1):
            for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                corners.append(tuple(p[i] + side[i] * sx * h + top[i] * sz * h for i in range(3)))
        # corners 0-3 at p0, 4-7 at p1; every face wound so its normal points out of the beam
        faces = [(4, 5, 1, 0), (5, 6, 2, 1), (6, 7, 3, 2), (7, 4, 0, 3), (0, 1, 2, 3), (7, 6, 5, 4)]
        for i, face in enumerate(faces):
            uvs = [(0, length), (size, length), (size, 0), (0, 0)] if i < 4 else [(0, 0), (size, 0), (size, size), (0, size)]
            self.quad([corners[c] for c in face], uvs, mat)

    def to_object(self, name, materials, uv_scale=1.0):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.verts, [], self.faces)
        uv_layer = mesh.uv_layers.new(name="UVMap 0")
        for poly in mesh.polygons:
            poly.material_index = self.mats[poly.index]
            for corner, loop_index in enumerate(poly.loop_indices):
                u, v = self.uvs[poly.index][corner]
                uv_layer.data[loop_index].uv = (u * uv_scale, v * uv_scale)
        # Vertex colour 0: the shaders take natural ambient light (sky) from red and artificial ambient light from green. Green stays
        # at 0, artificial ambient is the city light that brightens interiors at night and made the outdoor concrete glow
        colours = mesh.color_attributes.new(name="Color 1", type="BYTE_COLOR", domain="CORNER")
        for item in colours.data:
            item.color_srgb = (1.0, 0.0, 0.0, 1.0)
        mesh.validate()
        mesh.update()
        for material in materials:
            mesh.materials.append(material)
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        return obj


def weld(obj, smooth=False):
    """Merge coincident vertices (UVs stay per corner). With 'smooth', the curves shade smoothly (1.5 degrees between segments) and
    every edge sharper than 30 degrees stays sharp."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.001)
    bm.to_mesh(obj.data)
    bm.free()
    if smooth:
        for poly in obj.data.polygons:
            poly.use_smooth = True
        obj.data.set_sharp_from_angle(angle=math.radians(30.0))
    obj.data.update()


# -------------------------------------------------------------------------------------------------------------------------------------
# Materials
# -------------------------------------------------------------------------------------------------------------------------------------

def shader_material(shader, texture_file):
    material = create_shader(shader)
    material.name = os.path.splitext(texture_file)[0]
    node = material.node_tree.nodes["DiffuseSampler"]
    node.image = bpy.data.images.load(os.path.join(TEX_DIR, texture_file))
    node.texture_properties.embedded = True
    return material


def collision_material(name):
    index = next(i for i, m in enumerate(collisionmats) if m.name == name)
    return create_collision_material_from_index(index)


# -------------------------------------------------------------------------------------------------------------------------------------
# Track
# -------------------------------------------------------------------------------------------------------------------------------------

def build_deck(profile, b):
    """The concrete track: driving surface, back, both sides and the two ends. UVs in metres."""
    half = WIDTH / 2
    for p0, p1 in zip(profile, profile[1:]):
        s0, s1 = p0[3], p1[3]
        t0, t1 = (p0[0], p0[1]), (p1[0], p1[1])
        b0, b1 = offset(p0, -THICKNESS), offset(p1, -THICKNESS)
        b.quad([(-half, *t0), (half, *t0), (half, *t1), (-half, *t1)],
               [(0, s0), (WIDTH, s0), (WIDTH, s1), (0, s1)])
        b.quad([(-half, *b1), (half, *b1), (half, *b0), (-half, *b0)],
               [(0, s1), (WIDTH, s1), (WIDTH, s0), (0, s0)])
        b.quad([(half, *t0), (half, *b0), (half, *b1), (half, *t1)],
               [(s0, 0), (s0, THICKNESS), (s1, THICKNESS), (s1, 0)])
        b.quad([(-half, *t0), (-half, *t1), (-half, *b1), (-half, *b0)],
               [(s0, 0), (s1, 0), (s1, THICKNESS), (s0, THICKNESS)])
    for p, flip in ((profile[0], True), (profile[-1], False)):
        t, bt = (p[0], p[1]), offset(p, -THICKNESS)
        corners = [(-half, *t), (-half, *bt), (half, *bt), (half, *t)]
        if not flip:
            corners.reverse()
        b.quad(corners, [(0, 0), (0, THICKNESS), (WIDTH, THICKNESS), (WIDTH, 0)])


def build_plate(b):
    """Concrete base plate under the start of the track, with its front and sides sloped down to the ground."""
    outer, inner = PLATE_WIDTH / 2, PLATE_WIDTH / 2 - PLATE_BEVEL
    front, front_in, back = PLATE_FROM, PLATE_FROM + PLATE_BEVEL, PLATE_TO
    top, up = PLATE_TOP, (0, 0, 1)

    def uv(corners):
        return [(c[0], c[1]) for c in corners]

    pieces = [
        [(-inner, front_in, top), (inner, front_in, top), (inner, back, top), (-inner, back, top)],            # top
        [(-inner, front, 0.0), (inner, front, 0.0), (inner, front_in, top), (-inner, front_in, top)],          # front slope
        [(inner, front_in, top), (outer, front_in, 0.0), (outer, back, 0.0), (inner, back, top)],              # right slope
        [(-outer, front_in, 0.0), (-inner, front_in, top), (-inner, back, top), (-outer, back, 0.0)],          # left slope
        [(inner, front, 0.0), (outer, front_in, 0.0), (inner, front_in, top)],                                 # right corner
        [(-outer, front_in, 0.0), (-inner, front, 0.0), (-inner, front_in, top)],                              # left corner
    ]
    for corners in pieces:
        b.facing(corners, uv(corners), up)
    corners = [(-outer, back, 0.0), (outer, back, 0.0), (inner, back, top), (-inner, back, top)]
    b.facing(corners, uv(corners), (0, 1, 0))


def build_centre_line(profile):
    b = MeshBuilder()
    half = LINE_WIDTH / 2
    for p0, p1 in zip(profile, profile[1:]):
        t0, t1 = offset(p0, 0.008), offset(p1, 0.008)
        b.quad([(-half, *t0), (half, *t0), (half, *t1), (-half, *t1)], [(0, 0), (1, 0), (1, 1), (0, 1)])
    return b


def build_leds(profile):
    """A red LED bar along the top of each side of the track, flush with the driving surface, and one across the end."""
    b = MeshBuilder()
    half = WIDTH / 2
    for side in (-1, 1):
        inner, outer = half * side, (half + LED_OUT) * side
        for p0, p1 in zip(profile, profile[1:]):
            t0, t1 = offset(p0, 0.0), offset(p1, 0.0)
            d0, d1 = offset(p0, -LED_SIZE), offset(p1, -LED_SIZE)
            quads = [
                [(outer, *t0), (outer, *d0), (outer, *d1), (outer, *t1)],     # outer face
                [(inner, *t0), (outer, *t0), (outer, *t1), (inner, *t1)],     # top, flush with the track
                [(outer, *d0), (inner, *d0), (inner, *d1), (outer, *d1)],     # bottom
            ]
            for q in quads:
                # Mirrored on the left side, so the winding flips to keep the faces pointing out
                if side < 0:
                    q.reverse()
                b.quad(q, [(0, 0), (1, 0), (1, 1), (0, 1)])
    # Across the end of the track
    p = profile[-1]
    t, d = offset(p, 0.0), offset(p, -LED_SIZE)
    tangent = (math.cos(p[2]), math.sin(p[2]))
    e = LED_OUT
    t2 = (t[0] + tangent[0] * e, t[1] + tangent[1] * e)
    d2 = (d[0] + tangent[0] * e, d[1] + tangent[1] * e)
    w = half + LED_OUT
    b.quad([(w, *t2), (w, *d2), (-w, *d2), (-w, *t2)], [(0, 0), (1, 0), (1, 1), (0, 1)])
    b.quad([(-w, *t), (w, *t), (w, *t2), (-w, *t2)], [(0, 0), (1, 0), (1, 1), (0, 1)])
    return b


# -------------------------------------------------------------------------------------------------------------------------------------
# Truss
# -------------------------------------------------------------------------------------------------------------------------------------

def box_truss(b, start, end, u, v, width, depth):
    """Stage-style box truss from 'start' to 'end' (centre line): four chords, rungs every BAY and zig-zag diagonals on every face.
    'u' and 'v' are the directions of the cross-section's width and depth."""
    axis = [end[i] - start[i] for i in range(3)]
    length = math.sqrt(sum(c * c for c in axis))
    bays = max(1, int(round(length / BAY)))
    corners = [add(add((0, 0, 0), u, su * width / 2), v, sv * depth / 2) for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))]

    def node(k, c):
        return add(add(start, axis, k / bays), corners[c])

    for c in range(4):
        b.box(node(0, c), node(bays, c), CHORD)
    for k in range(bays + 1):
        for c in range(4):
            b.box(node(k, c), node(k, (c + 1) % 4), LACE)
    for k in range(bays):
        for c in range(4):
            a, n = c, (c + 1) % 4
            if (k + c) % 2 == 0:
                b.box(node(k, a), node(k + 1, n), LACE)
            else:
                b.box(node(k, n), node(k + 1, a), LACE)


def truss_layout(profile):
    wall_back = R_BOTTOM + THICKNESS
    tower_y = wall_back + 0.15 + TOWER_DEPTH / 2
    deck_top = max(offset(p, -THICKNESS)[1] for p in profile)
    top_bottom = deck_top + 0.45
    top_z = top_bottom + TOP_TRUSS_HEIGHT / 2
    front_y = profile[-1][0] - TOP_TRUSS_OVERHANG
    return {
        "tower_y": tower_y,
        "tower_back": tower_y + TOWER_DEPTH / 2,
        "top_bottom": top_bottom,
        "top_z": top_z,
        "top_top": top_bottom + TOP_TRUSS_HEIGHT,
        "front_y": front_y,
    }


def build_structure(profile, layout, b):
    """Tower behind the wall, truss along the top, hangers down to the upside-down part and posts under the first curve."""
    x, y, z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
    box_truss(b, (0, layout["tower_y"], 0.0), (0, layout["tower_y"], layout["top_top"]), x, y, TRUSS_WIDTH, TOWER_DEPTH)
    box_truss(b, (0, layout["tower_back"], layout["top_z"]), (0, layout["front_y"], layout["top_z"]), x, z, TRUSS_WIDTH,
              TOP_TRUSS_HEIGHT)

    # Hangers from the bottom of the top truss to the back of the track, with a spreader beam on the track
    y_hang = layout["front_y"] + 0.6
    while y_hang < R_BOTTOM - 1.0:
        deck = deck_back_at_y(profile, y_hang, upper=True)
        if deck is not None and deck < layout["top_bottom"] - 0.1:
            for hx in (-1.3, 1.3):
                b.box((hx, y_hang, layout["top_bottom"]), (hx, y_hang, deck + 0.1), 0.08)
            b.box((-1.6, y_hang, deck + 0.06), (1.6, y_hang, deck + 0.06), 0.12)
        y_hang += 2.5

    # Posts under the first curve, on beams back to the tower
    for py in (4.0, 6.5, 9.0):
        deck = deck_back_at_y(profile, py, upper=False)
        if deck is None or deck < 0.8:
            continue
        for px in (-1.3, 1.3):
            b.box((px, py, 0.0), (px, py, deck), 0.15)
        b.box((-1.3, py, deck * 0.5), (1.3, py, deck * 0.5), 0.08)
    for px in (-1.3, 1.3):
        b.box((px, 3.0, 0.1), (px, layout["tower_y"] - TOWER_DEPTH / 2, 0.1), 0.18)


# -------------------------------------------------------------------------------------------------------------------------------------
# Lights
# -------------------------------------------------------------------------------------------------------------------------------------

def night_flags():
    total = 0
    for hour in NIGHT_HOURS:
        total |= 1 << hour
    return total


def add_light(name, kind, position, color, intensity, falloff, exponent=LIGHT_EXPONENT, target=None, outer=20.0, inner=6.0, corona=0.0):
    """Light object for Sollumz. A spot light points along the object's -Z axis, so it is turned to face 'target'.
    Sollumz writes intensity = energy / 500, falloff = cutoff distance, exponent = soft size * 5, outer cone = spot size / 2 and
    inner cone = 180 * (1 - blend)."""
    data = bpy.data.lights.new(name, "SPOT" if kind == "spot" else "POINT")
    data.color = color
    data.energy = intensity * LIGHT_SCALE * 500
    data.use_custom_distance = True
    data.cutoff_distance = falloff
    data.shadow_soft_size = exponent / 5
    data.volume_factor = 1.0
    if kind == "spot":
        data.spot_size = math.radians(outer * 2)
        data.spot_blend = 1 - inner / 180
    data.time_flags.total = str(night_flags())
    data.light_flags.total = "0"
    data.light_properties.corona_size = corona
    data.light_properties.corona_intensity = 0.3 if corona > 0 else 0.0

    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.sollum_type = SollumType.LIGHT
    obj.location = position
    if target is not None:
        obj.rotation_mode = "QUATERNION"
        obj.rotation_quaternion = (Vector(target) - Vector(position)).to_track_quat("-Z", "Y")
    return obj


def intensity_for(position, target, falloff, brightness, exponent=LIGHT_EXPONENT):
    """Intensity that gives 'brightness' at 'target' with the game's attenuation."""
    d = math.dist(position, target) / falloff
    return brightness * (1 + d * d * exponent) / (1 - d)


def lamp_head(fixtures, lenses, position, target, size, depth):
    """Box housing behind 'position' facing 'target', with a glowing lens on the front."""
    direction = normalize(tuple(target[i] - position[i] for i in range(3)))
    fixtures.box(add(position, direction, -depth), position, size)
    up = (0.0, 0.0, 1.0) if abs(direction[2]) < 0.95 else (1.0, 0.0, 0.0)
    side = normalize(cross(direction, up))
    top = cross(side, direction)
    h = size * 0.42
    centre = add(position, direction, 0.005)
    corners = [add(add(centre, side, sx * h), top, sz * h) for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    lenses.facing(corners, [(0, 0), (1, 0), (1, 1), (0, 1)], direction)
    return direction


def build_lights(profile, fixtures, lenses):
    lights = []

    # Floodlights on stands either side of the landing area and close to the ramp (clear of the base plate, the path of the car and
    # the ends of the X), each on a different part of the track so their wide soft-edged beams cover it evenly
    curl_y, curl_z = R_BOTTOM - R_TOP + R_TOP * math.sin(math.radians(120)), R_BOTTOM + WALL - R_TOP * math.cos(math.radians(120))
    bottom_curve = (0.0, R_BOTTOM * math.sin(math.radians(35)), R_BOTTOM * (1 - math.cos(math.radians(35))))
    stands = [
        ((-9.0, -6.0, 1.2), bottom_curve, 30.0),
        ((-12.5, -8.0, 1.2), (-0.6, R_BOTTOM - 0.3, 5.0), 35.0),
        ((12.5, -8.0, 1.2), (0.6, R_BOTTOM - 0.3, 11.5), 35.0),
        ((9.0, -6.0, 1.2), (0.0, curl_y - 0.3, curl_z), 35.0),
    ]
    for i, (position, target, falloff) in enumerate(stands):
        fixtures.box((position[0], position[1], 0.0), (position[0], position[1], position[2] - 0.2), 0.1)
        fixtures.box((position[0] - 0.4, position[1], 0.04), (position[0] + 0.4, position[1], 0.04), 0.08)
        fixtures.box((position[0], position[1] - 0.4, 0.04), (position[0], position[1] + 0.4, 0.04), 0.08)
        direction = lamp_head(fixtures, lenses, position, target, 0.6, 0.45)
        intensity = intensity_for(position, target, falloff, FLOOD_BRIGHTNESS)
        lights.append(add_light(f"flood_stand_{i}", "spot", add(position, direction, 0.1), FLOOD_COLOR, intensity, falloff,
                                target=target, outer=32.0, inner=11.0, corona=0.7))

    # Red glow along the LED strips
    length = profile[-1][3]
    count = int(length // LED_GLOW_SPACING)
    for side in (-1, 1):
        for i in range(count + 1):
            s = LED_GLOW_SPACING / 2 + i * LED_GLOW_SPACING
            p = next((q for q in profile if q[3] >= s), profile[-1])
            y, z = offset(p, 0.25)
            lights.append(add_light(f"led_glow_{'l' if side < 0 else 'r'}{i}", "point", (side * (WIDTH / 2 + 0.3), y, z),
                                    LED_COLOR, 0.75, 2.5))
    return lights


# -------------------------------------------------------------------------------------------------------------------------------------
# Ground markings
# -------------------------------------------------------------------------------------------------------------------------------------

def strip(b, x0, y0, x1, y1, width, segments):
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    nx, ny = -dy / length * width / 2, dx / length * width / 2
    for i in range(segments):
        a, c = i / segments, (i + 1) / segments
        ax, ay = x0 + dx * a, y0 + dy * a
        cx, cy = x0 + dx * c, y0 + dy * c
        corners = [(ax - nx, ay - ny, MARK_HEIGHT), (ax + nx, ay + ny, MARK_HEIGHT), (cx + nx, cy + ny, MARK_HEIGHT),
                   (cx - nx, cy - ny, MARK_HEIGHT)]
        b.facing(corners, [(0, 0), (1, 0), (1, 1), (0, 1)], (0, 0, 1))


def build_marks(layout):
    """White X where the car lands, red LED line along the approach and red LED outline around the base. No collision."""
    white, red = MeshBuilder(), MeshBuilder()
    for sign in (-1, 1):
        a = math.radians(X_ANGLE) * sign
        dx, dy = math.sin(a) * X_ARM, math.cos(a) * X_ARM
        strip(white, -dx, X_CENTER_Y - dy, dx, X_CENTER_Y + dy, X_LINE_WIDTH, 16)
    strip(red, LED_LINE_X, LED_LINE_FROM, LED_LINE_X, LED_LINE_TO, 0.12, 30)

    back = layout["tower_back"] + OUTLINE_MARGIN
    corners = [(-OUTLINE_X, OUTLINE_FROM), (OUTLINE_X, OUTLINE_FROM), (OUTLINE_X, back), (-OUTLINE_X, back)]
    for (x0, y0), (x1, y1) in zip(corners, corners[1:] + corners[:1]):
        strip(red, x0, y0, x1, y1, 0.1, 4)
    return white, red


# -------------------------------------------------------------------------------------------------------------------------------------
# Build and export
# -------------------------------------------------------------------------------------------------------------------------------------

def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for collection in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.lights):
        for item in list(collection):
            collection.remove(item)


def main():
    clear_scene()
    build_textures()
    os.makedirs(OUT_DIR, exist_ok=True)

    concrete = shader_material("default.sps", "lcr_concrete.dds")
    steel = shader_material("default.sps", "lcr_steel.dds")
    paint = shader_material("default.sps", "lcr_paint_white.dds")
    led = shader_material("emissivestrong.sps", "lcr_led_red.dds")
    fixture = shader_material("default.sps", "lcr_fixture.dds")
    lamp = shader_material("emissivestrong.sps", "lcr_lamp.dds")

    profile = ramp_profile()
    layout = truss_layout(profile)
    end = profile[-1]
    print(f"[ramp] {len(profile)} profile points, track length {end[3]:.1f} m, end of the track at y = {end[0]:.2f} m "
          f"z = {end[1]:.2f} m, top truss {layout['top_bottom']:.2f}-{layout['top_top']:.2f} m from y = {layout['front_y']:.2f} m")

    # Visible models
    concrete_b = MeshBuilder()
    build_deck(profile, concrete_b)
    build_plate(concrete_b)
    deck = concrete_b.to_object("deck", [concrete], uv_scale=0.25)
    line = build_centre_line(profile).to_object("centre_line", [paint])
    leds = build_leds(profile).to_object("leds", [led])
    structure_b = MeshBuilder()
    build_structure(profile, layout, structure_b)
    structure = structure_b.to_object("truss", [steel], uv_scale=0.5)
    fixtures_b, lenses_b = MeshBuilder(), MeshBuilder()
    lights = build_lights(profile, fixtures_b, lenses_b)
    fixtures = fixtures_b.to_object("fixtures", [fixture])
    lenses = lenses_b.to_object("lenses", [lamp])
    for obj in (deck, line, leds, structure, fixtures, lenses):
        weld(obj, smooth=True)

    # Collision: track and base plate (concrete), truss (steel)
    deck_col_b = MeshBuilder()
    build_deck(profile, deck_col_b)
    build_plate(deck_col_b)
    deck_col = deck_col_b.to_object("deck_col", [collision_material("CONCRETE")])
    truss_col_b = MeshBuilder()
    build_structure(profile, layout, truss_col_b)
    truss_col = truss_col_b.to_object("truss_col", [collision_material("METAL_SOLID_LARGE")])
    for obj in (deck_col, truss_col):
        weld(obj)
    composite = convert_objs_to_single_composite([deck_col, truss_col], SollumType.BOUND_GEOMETRYBVH, True)
    composite.name = f"{RAMP_NAME}.col"

    ramp = convert_objs_to_single_drawable([deck, line, leds, structure, fixtures, lenses])
    ramp.name = RAMP_NAME
    composite.parent = ramp
    for light in lights:
        light.parent = ramp

    white, red = build_marks(layout)
    marks_white = white.to_object("marks_white", [paint])
    marks_red = red.to_object("marks_red", [led])
    marks = convert_objs_to_single_drawable([marks_white, marks_red])
    marks.name = MARKS_NAME

    bpy.context.view_layer.update()
    for obj in (ramp, marks):
        obj.drawable_properties.lod_dist_high = 1200.0
        export_ydr(obj, os.path.join(OUT_DIR, f"{obj.name}.ydr.xml"))
        print(f"[ramp] exported {obj.name}.ydr.xml")

    ytyp = CMapTypes()
    ytyp.name = YTYP_NAME
    for obj in (ramp, marks):
        archetype = base_archetype_from_object(obj)
        archetype.lod_dist = 1000.0
        archetype.hd_texture_dist = 150.0
        ytyp.archetypes.append(archetype)
    ytyp.write_xml(os.path.join(OUT_DIR, f"{YTYP_NAME}.ytyp.xml"))
    print(f"[ramp] exported {YTYP_NAME}.ytyp.xml, {len(lights)} lights")


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
