"""Vraj Platinum sample flat (type A) -> realistic walkthrough scene.

Run inside Blender (MCP bridge or blender -b) with tour_scene.blend open:
    exec(open(r'<work>/walk/upgrade.py').read())
Adds the details of the real sample flat (photos in public/img/sample-*.jpg): bevelled furniture, draped sheer +
grey curtains, linear LED cove ceiling, black arched shelf partition, orange lit niche with figurines, zebra-print
armchairs, white nesting coffee tables, tripod lamp, wall clock, shaggy rug, ceiling fan, door leaves and real
CC0 textures (Poly Haven). Saves <work>/walk/walk_scene.blend.
"""
import bpy, bmesh, os, sys, math, random
from mathutils import Vector, Matrix

W = os.path.join(os.path.expanduser('~'), 'VrajPlatinum_render')
REPO = os.path.join(W, 'Vraj-Platinum-main')
for p in (os.path.join(REPO, 'blender', 'photoreal'), os.path.join(REPO, 'blender'), os.path.join(W, 'tour')):
    if p not in sys.path:
        sys.path.insert(0, p)
random.seed(11)
bpy.ops.wm.open_mainfile(filepath=os.path.join(W, 'tour', 'tour_scene.blend'))
H = 2.95
LOG = []
col = bpy.context.scene.collection


# ------------------------------------------------------------------ helpers
def mat(name, color, rough=0.6, metal=0.0, emit=None, strength=0.0, alpha=1.0, trans=0.0, sheen=0.0):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    c = tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    b.inputs['Base Color'].default_value = (*[x ** 2.2 for x in c], 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    if emit:
        e = tuple(int(emit[i:i + 2], 16) / 255 for i in (1, 3, 5))
        b.inputs['Emission Color'].default_value = (*[x ** 2.2 for x in e], 1)
        b.inputs['Emission Strength'].default_value = strength
    if alpha < 1:
        b.inputs['Alpha'].default_value = alpha
    if trans:
        b.inputs['Transmission Weight'].default_value = trans
    if sheen:
        b.inputs['Sheen Weight'].default_value = sheen
    return m


def bsdf(m):
    return next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')


def link(o, m=None, name=None):
    if name:
        o.name = name
    if m is not None:
        o.data.materials.clear()
        o.data.materials.append(m)
    if o.name not in col.objects:
        col.objects.link(o)
    return o


def box(name, x0, x1, y0, y1, z0, z1, m, bevel=0.0):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    for v in bm.verts:
        v.co = Vector(((x0 + x1) / 2 + v.co.x * (x1 - x0), (y0 + y1) / 2 + v.co.y * (y1 - y0), (z0 + z1) / 2 + v.co.z * (z1 - z0)))
    bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me)
    link(o, m)
    if bevel:
        bev(o, bevel)
    return o


def cyl(name, x, y, z0, z1, r, m, seg=48, bevel=0.0):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r, radius2=r, depth=z1 - z0)
    bmesh.ops.translate(bm, verts=bm.verts, vec=Vector((x, y, (z0 + z1) / 2)))
    bm.to_mesh(me); bm.free()
    for p in me.polygons:
        p.use_smooth = len(p.vertices) == 4
    o = bpy.data.objects.new(name, me)
    link(o, m)
    if bevel:
        bev(o, bevel)
    return o


def tube(name, pts, r, m, closed=False, res=10):
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = r
    cu.bevel_resolution = 3
    sp = cu.splines.new('POLY')
    sp.points.add(len(pts) - 1)
    for i, p in enumerate(pts):
        sp.points[i].co = (*p, 1)
    sp.use_cyclic_u = closed
    o = bpy.data.objects.new(name, cu)
    link(o)
    o.data.materials.append(m)
    return o



def mesh_obj(name, build, m, mtx=None, smooth=True):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    build(bm)
    bm.to_mesh(me); bm.free()
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    o = bpy.data.objects.new(name, me)
    link(o, m)
    if mtx is not None:
        o.matrix_world = mtx
    return o


def sphere(name, loc, r, m):
    return mesh_obj(name, lambda bm: bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=r), m, Matrix.Translation(loc))


def cone(name, r1, r2, depth, mtx, m, seg=40):
    return mesh_obj(name, lambda bm: bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r1, radius2=r2, depth=depth), m, mtx)

def bev(o, w, seg=3):
    if o.type != 'MESH' or any(md.type == 'BEVEL' for md in o.modifiers):
        return
    md = o.modifiers.new('bevel', 'BEVEL')
    md.width = w
    md.segments = seg
    md.limit_method = 'ANGLE'
    md.harden_normals = False


def remove(prefixes):
    n = 0
    for o in list(bpy.data.objects):
        if any(o.name.startswith(p) for p in prefixes):
            bpy.data.objects.remove(o)
            n += 1
    return n


def ph_tex(asset, kind='Diffuse', res='2k'):
    import assets
    f = assets._files(asset)
    d = f.get(kind)
    if not d:
        return None
    r = d.get(res) or d[sorted(d)[0]]
    url = r['jpg']['url'] if 'jpg' in r else r['png']['url']
    return assets._get(url, os.path.join(W, 'assets', 'tex', f'{asset}_{kind}_{res}.' + url.rsplit('.', 1)[-1]))


def tex_mat(m, asset, scale, rough=None, nor=0.0, tint=None):
    """Box-projected Poly Haven texture (diffuse + optional normal) on an existing material."""
    try:
        dif = ph_tex(asset, 'Diffuse')
    except Exception as e:
        LOG.append(f'{asset} diffuse failed {e}')
        return False
    if not dif:
        LOG.append(f'{asset} no diffuse')
        return False
    m.use_nodes = True
    nt = m.node_tree
    b = bsdf(m)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (1 / scale,) * 3
    nt.links.new(tc.outputs['Object'], mp.inputs['Vector'])
    t = nt.nodes.new('ShaderNodeTexImage')
    t.image = bpy.data.images.load(dif, check_existing=True)
    t.projection = 'BOX'
    t.projection_blend = 0.25
    nt.links.new(mp.outputs[0], t.inputs['Vector'])
    out = t.outputs['Color']
    if tint:
        mix = nt.nodes.new('ShaderNodeMix')
        mix.data_type = 'RGBA'
        mix.blend_type = 'MULTIPLY'
        mix.inputs['Factor'].default_value = 1.0
        c = tuple(int(tint[i:i + 2], 16) / 255 for i in (1, 3, 5))
        mix.inputs['B'].default_value = (*[x ** 2.2 for x in c], 1)
        nt.links.new(out, mix.inputs['A'])
        out = mix.outputs['Result']
    for l in list(b.inputs['Base Color'].links):
        nt.links.remove(l)
    nt.links.new(out, b.inputs['Base Color'])
    if rough is not None:
        for l in list(b.inputs['Roughness'].links):
            nt.links.remove(l)
        b.inputs['Roughness'].default_value = rough
    if nor:
        try:
            npth = ph_tex(asset, 'nor_gl')
            if npth:
                tn = nt.nodes.new('ShaderNodeTexImage')
                tn.image = bpy.data.images.load(npth, check_existing=True)
                tn.image.colorspace_settings.name = 'Non-Color'
                tn.projection = 'BOX'; tn.projection_blend = 0.25
                nt.links.new(mp.outputs[0], tn.inputs['Vector'])
                nm = nt.nodes.new('ShaderNodeNormalMap')
                nm.inputs['Strength'].default_value = nor
                nt.links.new(tn.outputs['Color'], nm.inputs['Color'])
                nt.links.new(nm.outputs['Normal'], b.inputs['Normal'])
        except Exception as e:
            LOG.append(f'{asset} normal failed {e}')
    LOG.append(f'{m.name} <- {asset}')
    return True


def zebra_mat():
    m = bpy.data.materials.new('zebra')
    m.use_nodes = True
    nt = m.node_tree
    b = bsdf(m)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    wv = nt.nodes.new('ShaderNodeTexWave')
    wv.wave_type = 'BANDS'; wv.bands_direction = 'DIAGONAL'
    wv.inputs['Scale'].default_value = 9
    wv.inputs['Distortion'].default_value = 9
    wv.inputs['Detail'].default_value = 3
    nt.links.new(tc.outputs['Object'], wv.inputs['Vector'])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position = 0.45
    ramp.color_ramp.elements[0].color = (0.02, 0.02, 0.02, 1)
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = (0.8, 0.8, 0.78, 1)
    nt.links.new(wv.outputs['Fac'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], b.inputs['Base Color'])
    b.inputs['Roughness'].default_value = 0.9
    b.inputs['Sheen Weight'].default_value = 0.4
    return m


# ------------------------------------------------------------------ materials
M = {k: bpy.data.materials.get(k) for k in ('wall', 'wallcap', 'tile', 'oak', 'walnut', 'frame', 'black', 'dgrey', 'lgrey', 'sofa',
                                           'greyfab', 'beigefab', 'linen', 'duvet', 'rug', 'orange', 'granite', 'ceramic', 'steel')}
SHEER = mat('w_sheer', '#F4F2EE', 0.9, alpha=0.55, trans=0.3, sheen=0.3)
DRAPE = mat('w_drape', '#5E5D5B', 0.95, sheen=0.5)
LEDSTRIP = mat('w_ledstrip', '#FFFFFF', 0.5, emit='#FFF4E6', strength=18)
WARMLED = mat('w_warmled', '#FFD7A0', 0.5, emit='#FFB86B', strength=14)
BLACKMETAL = mat('w_blackmetal', '#141414', 0.35, 0.8)
WHITETOP = mat('w_whitetop', '#F3F2EF', 0.25)
ORANGE = mat('w_orange', '#C4572C', 0.55)
FIGURE = mat('w_figure', '#1A1A1A', 0.4, 0.3)
CLOCK = mat('w_clock', '#F6F6F4', 0.3)
SHAG = mat('w_shag', '#BEBCB8', 1.0, sheen=1.0)
DOORLEAF = mat('w_doorleaf', '#D9C7AE', 0.45)
HANDLE = mat('w_handle', '#B8B8B8', 0.2, 1.0)
GYPSUM = mat('w_gypsum', '#F2F0EC', 0.85)
ZEBRA = zebra_mat()
for k, v in (('sheer', SHEER), ('drape', DRAPE)):
    M[k] = v

# real textures
if M['tile']:   # keep the 600x1200 procedural tile layout (correct grout); polished
    bsdf(M['tile']).inputs['Roughness'].default_value = 0.07
if M['oak']:
    tex_mat(M['oak'], 'oak_veneer_01', 0.9, rough=0.45)
if M['wall']:   # clean emulsion paint, like the real flat
    bw = bsdf(M['wall'])
    for l in list(bw.inputs['Base Color'].links):
        M['wall'].node_tree.links.remove(l)
    bw.inputs['Base Color'].default_value = (0.88, 0.87, 0.85, 1)
    bw.inputs['Roughness'].default_value = 0.85
for key, asset, sc, tint in (('greyfab', 'quatrefoil_jacquard_fabric', 0.4, '#B8B8B6'), ('beigefab', 'rough_linen', 0.5, '#E6DED2'),
                             ('linen', 'rough_linen', 0.6, '#FAF8F4'), ('duvet', 'rough_linen', 0.6, '#B9B3A8')):
    if M.get(key):
        tex_mat(M[key], asset, sc, rough=0.95, nor=0.4, tint=tint)
if M['sofa']:
    tex_mat(M['sofa'], 'velour_velvet', 0.45, rough=0.9, nor=0.5, tint='#D2652F')
    bsdf(M['sofa']).inputs['Sheen Weight'].default_value = 0.7
tex_mat(DRAPE, 'rough_linen', 0.5, rough=0.95, nor=0.3, tint='#6E6D6A')
pass  # shag rug: plain warm grey with sheen (no tinted photo texture)

# ------------------------------------------------------------------ 1. bevel every hard-edged prop (no CG-sharp corners)
skip = ('w', 'p', 'ws', 'wh', 'gl', 'floor', 'ceiling', 'bal_', 'rail_glass', 'dl')
nb = 0
for o in list(bpy.data.objects):
    if o.type != 'MESH' or o.hide_render or o.name.endswith('_ph') or o.name.startswith('hanging') or o.name.startswith('plant'):
        continue
    if any(o.name.startswith(s) for s in skip) and not o.name.startswith(('wardrobe', 'washer', 'wc', 'kitchen', 'dining')):
        # walls / caps: hairline bevel so corners catch light
        if o.name[:1] in ('w', 'p') and o.name[1:2].isdigit():
            bev(o, 0.004, 2); nb += 1
        continue
    dims = o.dimensions
    w = min(0.02, max(0.003, min(dims) * 0.12))
    bev(o, w, 3); nb += 1
    if o.data.polygons:
        for p in o.data.polygons:
            p.use_smooth = True
LOG.append(f'bevelled {nb}')

# ------------------------------------------------------------------ 2. curtains on the balcony door (sheer + grey drapes) and track
remove(('curtain',))
LX0, LX1, LY0, LY1 = 2.59, 5.98, -2.83, 2.44     # living room
DOOR_X0, DOOR_X1 = 3.37, 5.47


def curtain(name, x0, x1, y, z0, z1, m, folds, depth, thick=0.006):
    nx = max(24, int((x1 - x0) * 60))
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    rows = []
    for j, z in enumerate((z0, z1)):
        row = []
        for i in range(nx + 1):
            t = i / nx
            x = x0 + t * (x1 - x0)
            yy = y + depth * 0.5 * math.sin(t * folds * 2 * math.pi) + (0.004 * math.sin(t * 37) if j == 0 else 0)
            row.append(bm.verts.new((x, yy, z)))
        rows.append(row)
    for i in range(nx):
        bm.faces.new((rows[0][i], rows[0][i + 1], rows[1][i + 1], rows[1][i]))
    bm.to_mesh(me); bm.free()
    for p in me.polygons:
        p.use_smooth = True
    o = bpy.data.objects.new(name, me)
    link(o, m)
    s = o.modifiers.new('solid', 'SOLIDIFY'); s.thickness = thick
    return o


cy = LY0 + 0.16
# sheers gathered to both sides so the balcony door (and the real 14th-floor view) stays open
curtain('w_sheerL', LX0 + 0.05, DOOR_X0 + 0.15, cy, 0.02, H - 0.06, SHEER, folds=10, depth=0.07, thick=0.002)
curtain('w_sheerR', DOOR_X1 - 0.15, LX1 - 0.05, cy, 0.02, H - 0.06, SHEER, folds=10, depth=0.07, thick=0.002)
curtain('w_drapeL', LX0 + 0.03, LX0 + 0.75, cy + 0.08, 0.02, H - 0.06, DRAPE, folds=6, depth=0.11)
curtain('w_drapeR', LX1 - 0.75, LX1 - 0.03, cy + 0.08, 0.02, H - 0.06, DRAPE, folds=6, depth=0.11)
box('w_track', LX0, LX1, cy - 0.04, cy + 0.14, H - 0.06, H - 0.02, BLACKMETAL)
# master bedroom + bedroom windows: drapes on both sides
for nm, x0, x1, y, sgn in (('bed2win', -3.1, -1.5, -2.85, 1), ('bed1win', -4.3, -2.8, 3.55, -1)):
    yy = y + sgn * 0.14
    curtain(f'w_sheer_{nm}', x0 - 0.35, x1 + 0.35, yy, 0.6, H - 0.06, SHEER, folds=12, depth=0.05, thick=0.002)
    curtain(f'w_drapeL_{nm}', x0 - 0.6, x0 - 0.05, yy + sgn * 0.07, 0.6, H - 0.06, DRAPE, folds=4, depth=0.09)
    curtain(f'w_drapeR_{nm}', x1 + 0.05, x1 + 0.6, yy + sgn * 0.07, 0.6, H - 0.06, DRAPE, folds=4, depth=0.09)
    box(f'w_track_{nm}', x0 - 0.65, x1 + 0.65, yy - sgn * 0.04 - 0.02, yy + sgn * 0.12 + 0.02, H - 0.06, H - 0.02, BLACKMETAL)
LOG.append('curtains')

# ------------------------------------------------------------------ 3. false ceiling with linear LED strips (living + kitchen), cove LED
ZC = H - 0.005
for i, fy in enumerate((-1.6, -0.2, 1.2)):
    box(f'w_ledline{i}', LX0 + 0.5, LX1 - 0.5, fy - 0.012, fy + 0.012, ZC - 0.012, ZC, LEDSTRIP)
for i, fy in enumerate((-0.6, 0.9)):
    box(f'w_ledk{i}', -0.05, 2.3, fy - 0.012, fy + 0.012, ZC - 0.012, ZC, LEDSTRIP)
# perimeter gypsum drop + hidden warm cove along the TV wall
box('w_cove', LX0, LX1, 2.25, 2.44, H - 0.28, H - 0.2, GYPSUM, bevel=0.01)
box('w_covelight', LX0 + 0.05, LX1 - 0.05, 2.25, 2.27, H - 0.2, H - 0.18, WARMLED)
LOG.append('ceiling LEDs')

# ------------------------------------------------------------------ 4. black arched shelf partition (living / kitchen opening)
AX, AY0, AW = 2.58, -0.9, 0.9    # on the boundary, west side of living
for side in (-1, 1):
    pass
r = AW / 2
pts = [(AX, AY0, 0.0), (AX, AY0, 1.75)]
arch = [(AX, AY0 + r - r * math.cos(a), 1.75 + r * math.sin(a)) for a in [k * math.pi / 16 for k in range(17)]]
pts = [(AX, AY0, 0.0)] + arch + [(AX, AY0 + AW, 0.0)]
tube('w_arch_o', pts, 0.012, BLACKMETAL)
ri = r - 0.06
arch_i = [(AX, AY0 + r - ri * math.cos(a), 1.75 + ri * math.sin(a)) for a in [k * math.pi / 16 for k in range(17)]]
tube('w_arch_i', [(AX, AY0 + 0.06, 0.1)] + arch_i + [(AX, AY0 + AW - 0.06, 0.1)], 0.008, BLACKMETAL)
for k, z in enumerate((0.1, 0.55, 1.0, 1.45)):
    box(f'w_archshelf{k}', AX - 0.14, AX + 0.14, AY0 + 0.02, AY0 + AW - 0.02, z, z + 0.018, WHITETOP, bevel=0.004)
pot = bpy.data.objects.get('plant15_ph')
if pot:
    for k, z in enumerate((0.57, 1.47)):
        c = bpy.data.objects.new(f'w_archplant{k}', pot.data)
        c.matrix_world = Matrix.Translation((AX, AY0 + 0.3 + 0.3 * k, z + 0.02)) @ Matrix.Scale(0.28, 4)
        col.objects.link(c)
LOG.append('arched shelf')

# ------------------------------------------------------------------ 5. orange lit niche with figurines (wall above armchairs, east wall)
NX = LX1 - 0.02
NY0, NY1 = -2.5, -0.68
box('w_niche', NX - 0.16, NX, NY0, NY1, 1.55, 1.95, ORANGE, bevel=0.006)
box('w_nicheframe_t', NX - 0.2, NX, NY0 - 0.05, NY1 + 0.05, 1.95, 1.99, GYPSUM, bevel=0.004)
box('w_nicheframe_b', NX - 0.2, NX, NY0 - 0.05, NY1 + 0.05, 1.51, 1.55, GYPSUM, bevel=0.004)
box('w_nicheled', NX - 0.18, NX - 0.16, NY0 + 0.02, NY1 - 0.02, 1.93, 1.945, WARMLED)
for k in range(5):
    y = NY0 + 0.3 + k * 0.3
    s = 0.85 + 0.15 * (k % 2)
    cyl(f'w_fig{k}_body', NX - 0.08, y, 1.56, 1.56 + 0.22 * s, 0.018, FIGURE, seg=16)
    sphere(f'w_fig{k}_head', (NX - 0.08, y, 1.56 + 0.25 * s), 0.028 * s, FIGURE)
# wall clock
ck = cone('w_clock', 0.17, 0.17, 0.03, Matrix.Translation((NX - 0.015, 1.65, 2.25)) @ Matrix.Rotation(math.pi / 2, 4, 'Y'), CLOCK, seg=48)
bev(ck, 0.006)
tube('w_clockrim', [(NX - 0.03, 1.65 + 0.17 * math.cos(a), 2.25 + 0.17 * math.sin(a)) for a in [i * math.pi / 24 for i in range(48)]], 0.012, FIGURE, closed=True)
box('w_clockh1', NX - 0.036, NX - 0.032, 1.645, 1.655, 2.25, 2.36, FIGURE)
box('w_clockh2', NX - 0.04, NX - 0.036, 1.65, 1.76, 2.245, 2.255, FIGURE)
LOG.append('niche + clock')

# ------------------------------------------------------------------ 6. zebra armchairs (two, facing the sofa) + nesting tables + tripod lamp + shag rug
for o in bpy.data.objects:
    if o.name.startswith('armchair10_ph'):
        o.data.materials.clear(); o.data.materials.append(ZEBRA)
        a2 = bpy.data.objects.new('w_armchair2', o.data)
        a2.matrix_world = Matrix.Translation((0, 0.95, 0)) @ o.matrix_world
        col.objects.link(a2)
        break
remove(('coffee11',))
for k, (x, y, r, h) in enumerate(((4.25, -0.11, 0.3, 0.42), (4.8, 0.13, 0.24, 0.36))):   # slimmer nesting pair, 36 cm off the sofa
    cyl(f'w_ctable{k}_top', x, y, h - 0.03, h, r, WHITETOP, bevel=0.008)
    tube(f'w_ctable{k}_ring', [(x + 0.82 * r * math.cos(a), y + 0.82 * r * math.sin(a), 0.1) for a in [i * math.pi / 16 for i in range(32)]], 0.008, BLACKMETAL, closed=True)
    for j in range(3):
        a = j * 2 * math.pi / 3 + 0.3
        tube(f'w_ctable{k}_leg{j}', [(x + 0.82 * r * math.cos(a), y + 0.82 * r * math.sin(a), 0.0), (x + 0.82 * r * math.cos(a), y + 0.82 * r * math.sin(a), h - 0.03)], 0.01, BLACKMETAL)
# decor on table
cyl('w_bowl', 4.25, -0.11, 0.42, 0.5, 0.08, ORANGE, bevel=0.01)
remove(('lamp14',))
lx, ly = 5.7, -2.27     # south-east corner, reading light over the sofa (entrance and balcony route stay free)
for j in range(3):
    a = j * 2 * math.pi / 3
    tube(f'w_tripod{j}', [(lx + 0.22 * math.cos(a), ly + 0.22 * math.sin(a), 0), (lx, ly, 1.25)], 0.01, BLACKMETAL)
sh = cone('w_spotlamp', 0.15, 0.11, 0.22, Matrix.Translation((lx - 0.05, ly + 0.05, 1.42)) @ Matrix.Rotation(math.radians(135), 4, 'Z') @ Matrix.Rotation(math.radians(70), 4, 'X'), BLACKMETAL)
sol = sh.modifiers.new('s', 'SOLIDIFY'); sol.thickness = 0.008
remove(('rug12',))
box('w_shag', 3.5, 5.32, -1.37, 0.47, 0.0, 0.018, SHAG, bevel=0.008)
LOG.append('armchairs, tables, lamp, rug')

# ------------------------------------------------------------------ 7. ceiling fan in living + master bedroom
for nm, fx, fy in (('liv', 4.25, 0.2), ('mbr', -2.25, -1.2), ('br', -3.5, 2.0)):
    cyl(f'w_fan_{nm}_rod', fx, fy, H - 0.45, H, 0.012, HANDLE)
    cyl(f'w_fan_{nm}_hub', fx, fy, H - 0.5, H - 0.42, 0.09, WHITETOP, bevel=0.015)
    for j in range(3):
        a = j * 2 * math.pi / 3
        o = box(f'w_fan_{nm}_b{j}', 0.08, 0.68, -0.055, 0.055, -0.006, 0.006, WHITETOP, bevel=0.004)
        o.matrix_world = Matrix.Translation((fx, fy, H - 0.46)) @ Matrix.Rotation(a, 4, 'Z') @ Matrix.Rotation(math.radians(8), 4, 'X')
LOG.append('fans')

# ------------------------------------------------------------------ 8. door leaves: flush oak doors standing fully open against the wall
import json
P = json.load(open(os.path.join(REPO, 'src', 'data', 'plans.json')))['A']
MPP = P['mpp']
xs = [r['r'][0] for r in P['rooms']] + [r['r'][2] for r in P['rooms']]
ys = [r['r'][1] for r in P['rooms']] + [r['r'][3] for r in P['rooms']]
CX, CY = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
Xf = lambda p: (p - CX) * MPP
Yf = lambda p: -(p - CY) * MPP
RECTS = []
for r in P['rooms']:
    x0, x1 = sorted((Xf(r['r'][0]), Xf(r['r'][2]))); y0, y1 = sorted((Yf(r['r'][1]), Yf(r['r'][3])))
    RECTS.append((r['id'], x0, x1, y0, y1, (x1 - x0) * (y1 - y0)))
def room_at(x, y):
    hit = [r for r in RECTS if r[1] <= x <= r[2] and r[3] <= y <= r[4]]
    return max(hit, key=lambda r: r[5]) if hit else None
nd = 0
for d in P['doors']:
    if d.get('open') or d.get('main') or d['w'] > 1.2:
        continue
    x, y, w = Xf(d['c'][0]), Yf(d['c'][1]), d['w']
    if d['o'] == 'v':   # wall runs along y; leaf swings to +x or -x (into the larger room)
        a_, b_ = room_at(x + 0.4, y), room_at(x - 0.4, y)
        sgn = 1 if (a_ and (not b_ or a_[5] >= b_[5])) else -1
        hx, hy = x, y - w / 2 + 0.02
        rot = 0.0 if sgn > 0 else math.pi
        hx += 0.0
        hy_off = 0.03
        mtx = Matrix.Translation((hx, hy + hy_off, 0)) @ Matrix.Rotation(rot, 4, 'Z')
    else:               # wall runs along x; leaf swings to +y or -y
        a_, b_ = room_at(x, y + 0.4), room_at(x, y - 0.4)
        sgn = 1 if (a_ and (not b_ or a_[5] >= b_[5])) else -1
        hx, hy = x - w / 2 + 0.02, y
        mtx = Matrix.Translation((hx + 0.03, hy, 0)) @ Matrix.Rotation(math.pi / 2 * sgn, 4, 'Z')
    o = box(f'w_door{nd}', 0, w - 0.06, -0.02, 0.02, 0.0, 2.1, DOORLEAF, bevel=0.004)
    o.matrix_world = mtx
    hdl = box(f'w_doorh{nd}', w - 0.16, w - 0.13, -0.035, 0.035, 0.95, 1.15, HANDLE, bevel=0.004)
    hdl.matrix_world = mtx.copy()
    nd += 1
LOG.append(f'{nd} doors')

# ------------------------------------------------------------------ 8b. keep the kitchen -> passage opening clear (counter stopped short of it)
OPEN_Y0 = 0.30
for o in list(bpy.data.objects):
    if not o.name.startswith('kitchen_run16') or o.type != 'MESH':
        continue
    vs = [o.matrix_world @ v.co for v in o.data.vertices]
    if min(v.y for v in vs) >= OPEN_Y0 - 0.01:
        bpy.data.objects.remove(o)
        continue
    if max(v.y for v in vs) > OPEN_Y0:
        inv = o.matrix_world.inverted()
        for v in o.data.vertices:
            wv = o.matrix_world @ v.co
            if wv.y > OPEN_Y0:
                wv.y = OPEN_Y0
                v.co = inv @ wv
LOG.append('kitchen opening cleared')


# ------------------------------------------------------------------ 8d. roomier layout: real room sizes, slimmer furniture, 0.8 m+ walkways
# The flat keeps its true dimensions. Furniture footprints come down to compact Indian-apartment sizes
# (heights unchanged), and pieces move so every room is reachable on foot.
def xform(prefixes, M):
    objs = [o for o in bpy.data.objects if o.type in ('MESH', 'CURVE') and any(o.name.startswith(p) for p in prefixes)]
    sel = set(objs)
    n = 0
    for o in objs:
        if o.parent in sel:
            continue
        if o.data.users > 1:
            o.data = o.data.copy()
        o.data.transform(o.matrix_world.inverted() @ M @ o.matrix_world)
        n += 1
    return n

def fit(prefixes, sx, sy, ax, ay, dx=0.0, dy=0.0):
    """scale footprint (x, y) about the anchor (ax, ay), then move by (dx, dy); heights stay real"""
    M = Matrix.Translation((ax + dx, ay + dy, 0)) @ Matrix.Diagonal((sx, sy, 1.0, 1.0)) @ Matrix.Translation((-ax, -ay, 0))
    return xform(prefixes, M)

def move(prefixes, dx, dy):
    return xform(prefixes, Matrix.Translation((dx, dy, 0)))

# living: 1.9 m sofa (was 2.2); the seating group moves 25-30 cm toward the TV -> 0.9 m walkway behind it to the balcony door
fit(('sofa3n', 'pillows_ph'), 0.86, 0.9, 4.41, -1.89, dy=0.30)
# accent chairs: smaller, still against the east wall
fit(('armchair10_ph',), 0.85, 0.85, 5.98, -0.72, dy=0.25)
fit(('w_armchair2',), 0.85, 0.85, 5.98, 0.23, dy=0.25)
# TV unit 2.1 m (was 2.4), clear of the main-door swing
fit(('tvunit13',), 0.88, 1.0, 4.03, 2.39)
# planter from the entrance to the south-east corner
fit(('plant15_ph',), 0.85, 0.85, 5.755, 2.065, dx=5.70 - 5.755, dy=-1.42 - 2.065)
# kitchen: tall store unit out, compact 4-seat dining tucked against the north wall
remove(('store20',))
fit(('dining419',), 0.85, 0.85, 1.15, 1.20, dx=1.23 - 1.15, dy=1.68 - 1.20)
# master bedroom: queen bed (1.6 x 1.9), head on the south wall -> 0.65 m in front of the wardrobe
fit(('bed4',), 0.78, 0.88, -2.30, -2.87)
fit(('wardrobe7',), 1.0, 0.92, -2.68, 0.30)     # 55 cm deep shutters (was 60)
fit(('nightstand5', 'nightstand6'), 0.85, 0.85, -2.30, -2.59)
move(('nightstand5',), 0.33, 0.0)
move(('nightstand6',), -0.30, 0.0)
fit(('rug8',), 0.85, 0.9, -2.30, -0.72)
# bedroom 1: queen bed, shifted west -> 0.6 m in front of the wardrobe
fit(('bed0',), 0.78, 0.9, -3.55, 3.54, dx=-0.15)
fit(('nightstand1', 'nightstand2'), 0.85, 0.85, -3.55, 3.26)
move(('nightstand1',), 0.18, 0.0)
move(('nightstand2',), -0.48, 0.0)
LOG.append('roomier layout')

# ------------------------------------------------------------------ 8c. metals read as brushed metal in a baked (diffuse-only) lightmap
for m in bpy.data.materials:
    if not m.use_nodes:
        continue
    b = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if not b or b.inputs['Metallic'].is_linked or b.inputs['Metallic'].default_value < 0.5:
        continue
    c = b.inputs['Base Color'].default_value
    lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    b.inputs['Metallic'].default_value = 0.0
    if lum > 0.05:       # chrome / steel / brass: lighter diffuse stand-in
        b.inputs['Base Color'].default_value = (min(1, c[0] * 0.9 + 0.08), min(1, c[1] * 0.9 + 0.08), min(1, c[2] * 0.9 + 0.08), 1)
    else:                # black powder-coat
        b.inputs['Base Color'].default_value = (0.035, 0.035, 0.035, 1)
LOG.append('metals adjusted for bake')

remove(('hanging_picture_frame',))
MAINDOOR = mat('w_maindoor', '#6B4A33', 0.4)
tex_mat(MAINDOOR, 'american_walnut_veneer', 0.8, rough=0.35)
md = box('w_maindoor', 5.07, 6.05, 2.45, 2.51, 0.0, 2.15, MAINDOOR, bevel=0.004)
box('w_maindoor_frame', 5.0, 6.12, 2.43, 2.53, 2.15, 2.22, MAINDOOR, bevel=0.004)
box('w_maindoor_h', 5.18, 5.21, 2.4, 2.45, 0.85, 1.45, HANDLE, bevel=0.006)
sc = bpy.context.scene
sc.view_settings.exposure = 0.75
for o in bpy.data.objects:
    if o.type == 'LIGHT' and o.data.type == 'SPOT':
        o.data.energy *= 1.25
LOG.append('main door, exposure')


# ------------------------------------------------------------------ 8e. lighting: late-afternoon sun through the balcony, soft warm interior
# Real flats are lit by the window, not by flat ceiling panels: a low warm sun rakes across the living floor,
# the view-sky fills the rooms cool, and warm 2900 K downlights/LEDs pool on the furniture.
sun = bpy.data.objects.get('sun')
if sun:
    sun.data.energy = 20.0                               # strong late-afternoon sun: visible warm patches on the floor
    sun.data.color = (1.0, 0.85, 0.66)
    sun.data.angle = math.radians(1.4)                    # soft-edged sun patches
    sun.rotation_euler = (math.radians(62), 0.0, math.radians(26))    # 28 deg above the horizon, raking in from the south-east
for o in bpy.data.objects:
    if o.type != 'LIGHT':
        continue
    if o.name.startswith('roomlight'):                   # flat ceiling fill -> gentle bounce only
        o.data.energy *= 0.38
        o.data.color = (1.0, 0.8, 0.6)
    elif o.data.type == 'SPOT':                          # warmer downlights with soft edges
        o.data.color = (1.0, 0.8, 0.58)
        o.data.spot_blend = max(o.data.spot_blend, 0.6)
        o.data.shadow_soft_size = max(o.data.shadow_soft_size, 0.05)
        o.data.energy *= 0.75                            # daytime: downlights are warm accents, the sun leads
wb = next((n for n in bpy.context.scene.world.node_tree.nodes if n.type == 'BACKGROUND'), None)
if wb:
    wb.inputs['Strength'].default_value = 2.6           # brighter daylight from the real view
# window glass lets the sun through cleanly (no caustic noise); on the web the glass is drawn separately
for m in bpy.data.materials:
    if m.name in ('glass', 'glass_b'):
        m.use_nodes = True
        nt = m.node_tree; nt.nodes.clear()
        tr = nt.nodes.new('ShaderNodeBsdfTransparent'); tr.inputs['Color'].default_value = (0.93, 0.96, 0.97, 1)
        out = nt.nodes.new('ShaderNodeOutputMaterial'); nt.links.new(tr.outputs[0], out.inputs['Surface'])
LOG.append('lighting')

# ------------------------------------------------------------------ 9. dense meshes -> lighter (web friendly): decimate the big plant
p = bpy.data.objects.get('plant15_ph')
if p and len(p.data.polygons) > 40000:
    d = p.modifiers.new('dec', 'DECIMATE'); d.ratio = 0.18
    LOG.append('plant decimated')

out = os.path.join(W, 'walk')
os.makedirs(out, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, 'walk_scene.blend'))
LOG.append('saved walk_scene.blend')
result = {'log': LOG}
