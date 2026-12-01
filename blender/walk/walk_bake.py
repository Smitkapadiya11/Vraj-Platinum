"""Bake the walkthrough flat into lightmap atlases (Cycles, GPU) and export a web-ready GLB.

    blender -b <work>/walk/walk_scene.blend -P walk_bake.py -- <res> <samples> [quick]

Writes to <work>/walk/out/:
    walk.glb            meshes joined per atlas; TEXCOORD_0 = lightmap UV; materials lm_<i>, glass, sheer_<i>
    lm_<i>.exr          combined light (direct + indirect + emission, no glossy), float
    lm_<i>_alb.exr      albedo (diffuse colour) for the denoiser
    colliders.json      2D obstacle boxes at body height (Blender metres, z-up)
    rooms.json          room rectangles, names, spawn point, balcony point
    progress.json       live status
"""
import bpy, bmesh, os, sys, json, math, time, traceback
from mathutils import Vector, Matrix

W = os.path.join(os.path.expanduser('~'), 'VrajPlatinum_render')
REPO = os.path.join(W, 'Vraj-Platinum-main')
OUT = os.path.join(W, 'walk', 'out')
os.makedirs(OUT, exist_ok=True)
a = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
RES = int(a[0]) if a else 4096
SPP = int(a[1]) if len(a) > 1 else 512
QUICK = len(a) > 2 and a[2] == 'quick'
PROG = os.path.join(OUT, 'progress.json')
state = {'stage': 'start', 'atlases': [], 'errors': [], 'started': time.time(), 'res': RES, 'spp': SPP}


def save():
    state['t'] = time.time()
    state['elapsed_min'] = round((time.time() - state['started']) / 60, 1)
    json.dump(state, open(PROG, 'w'), indent=1)


def stage(s):
    state['stage'] = s
    save()
    print('STAGE', s, flush=True)


sc = bpy.context.scene
vl = bpy.context.view_layer


def gpu():
    prefs = bpy.context.preferences.addons['cycles'].preferences
    for t in ('OPTIX', 'CUDA'):
        try:
            prefs.compute_device_type = t
            prefs.get_devices()
            if any(d.type == t for d in prefs.devices):
                for d in prefs.devices:
                    d.use = d.type == t
                sc.cycles.device = 'GPU'
                return t
        except Exception:
            continue
    sc.cycles.device = 'CPU'
    return 'CPU'


def select_only(objs, active=None):
    vl.update()
    for o in list(sc.objects):
        if o is not None:
            o.select_set(False)
    for o in objs:
        o.select_set(True)
    vl.objects.active = active or (objs[0] if objs else None)


def bbox(o):
    vs = [o.matrix_world @ Vector(c) for c in o.bound_box]
    return [min(v.x for v in vs), max(v.x for v in vs), min(v.y for v in vs), max(v.y for v in vs), min(v.z for v in vs), max(v.z for v in vs)]


try:
    state['device'] = gpu()
    sc.render.engine = 'CYCLES'
    stage('prepare')

    # ---------------------------------------------------------------- open the balcony slider (walk out onto the balcony)
    g = bpy.data.objects.get('gl4_0')
    if g:
        b = bbox(g)
        mid = (b[0] + b[1]) / 2
        for o in list(bpy.data.objects):
            if o.name.startswith('fr4') and o.type == 'MESH':
                bb = bbox(o)
                if (bb[1] - bb[0]) < 0.12 and bb[0] > b[0] + 0.2 and bb[1] < b[1] - 0.2:   # centre mullion
                    bpy.data.objects.remove(o)
        # glass panel slides behind the east half
        for v in g.data.vertices:
            w = g.matrix_world @ v.co
            if w.x < mid:
                w.x = mid + 0.02
            w.y -= 0.06
            v.co = g.matrix_world.inverted() @ w
        state['balcony_door'] = 'opened'

    # ---------------------------------------------------------------- realise everything (modifiers, curves, instances) into plain meshes
    stage('realise')
    dg = bpy.context.evaluated_depsgraph_get()
    src = [o for o in sc.objects if o.type in ('MESH', 'CURVE') and not o.hide_render and o.visible_get()]
    real = []
    for o in src:
        try:
            me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
        except Exception as e:
            state['errors'].append(f'realise {o.name}: {e}')
            continue
        me.transform(o.matrix_world)
        n = bpy.data.objects.new(o.name + '_r', me)
        sc.collection.objects.link(n)
        if len(me.uv_layers) == 0:
            me.uv_layers.new(name='UVMap')
        else:
            me.uv_layers[0].name = 'UVMap'
            while len(me.uv_layers) > 1:
                me.uv_layers.remove(me.uv_layers[-1])
        real.append((o.name, n))
    for o in src:
        bpy.data.objects.remove(o)
    objs = [n for _, n in real if len(n.data.polygons)]
    state['n_objects'] = len(objs)

    # ---------------------------------------------------------------- colliders + rooms (before joining)
    stage('colliders')
    def is_glass(o):
        return o.name.startswith('gl') or o.name.startswith('rail_glass') or any(m and 'glass' in m.name.lower() for m in o.data.materials)
    def is_sheer(o):
        return any(m and m.name.startswith('w_sheer') for m in o.data.materials)
    nowalk = ('floor', 'bal_floor', 'ceiling', 'rug', 'w_shag', 'dl', 'w_led', 'w_cove', 'w_fan', 'bal_slab', 'w_track', 'split', 'w_clock', 'w_niche', 'w_fig')
    col = []
    for o in objs:
        nm = o.name[:-2]
        if any(nm.startswith(p) for p in nowalk):
            continue
        b = bbox(o)
        if b[5] < 0.18 or b[4] > 1.4:      # below ankle (thresholds, rugs) or above head (shelves, cabinets on wall)
            continue
        if (b[1] - b[0]) * (b[3] - b[2]) > 30:   # huge slabs
            continue
        col.append([round(b[0], 3), round(b[1], 3), round(b[2], 3), round(b[3], 3), nm])
    json.dump(col, open(os.path.join(OUT, 'colliders.json'), 'w'))
    P = json.load(open(os.path.join(REPO, 'src', 'data', 'plans.json')))['A']
    MPP = P['mpp']
    xs = [r['r'][0] for r in P['rooms']] + [r['r'][2] for r in P['rooms']]
    ys = [r['r'][1] for r in P['rooms']] + [r['r'][3] for r in P['rooms']]
    CX, CY = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    rooms = []
    for r in P['rooms']:
        if r['kind'] == 'fb':
            continue
        x0, x1 = sorted(((r['r'][0] - CX) * MPP, (r['r'][2] - CX) * MPP))
        y0, y1 = sorted((-(r['r'][1] - CY) * MPP, -(r['r'][3] - CY) * MPP))
        rooms.append(dict(id=r['id'], name=r['name'], dim=r.get('dim'), rect=[round(x0, 3), round(x1, 3), round(y0, 3), round(y1, 3)]))
    rooms.append(dict(id='roadbalcony', name='Balcony', rect=[1.81, 7.01, -4.12, -2.87]))
    json.dump(dict(rooms=rooms, spawn=[5.55, 2.0, 1.6], spawnLook=[4.0, -1.5, 1.2], balcony=[4.4, -3.75, 1.6], balconyLook=[4.4, -9.0, 1.2]),
              open(os.path.join(OUT, 'rooms.json'), 'w'), indent=1)

    # ---------------------------------------------------------------- groups
    stage('group')
    glass = [o for o in objs if is_glass(o)]
    sheer = [o for o in objs if is_sheer(o) and o not in glass]
    rest = [o for o in objs if o not in glass and o not in sheer]

    def area(o):
        return sum(p.area for p in o.data.polygons)

    def density(o):
        n = o.name
        if n.startswith(('floor', 'bal_floor')):
            return 160
        if n.startswith(('ceiling', 'bal_slab')) or (n[:1] in 'wp' and n[1:2].isdigit()) or n.startswith(('ws', 'wh', 'bal_wall', 'base')):
            return 90
        return 230

    BUDGET = (RES * RES) * 0.5   # usable texels after packing waste + margins
    # dense decorative plants get their own small atlas so they don't eat the living-room texels
    plants = [o for o in rest if 'plant' in o.name.lower() or 'archplant' in o.name.lower()]
    rest = [o for o in rest if o not in plants]
    groups, cur, used = [], [], 0.0
    rest.sort(key=lambda o: (density(o) < 150, bbox(o)[0], bbox(o)[2]))   # shell last, spatially ordered
    for o in rest:
        need = area(o) * density(o) ** 2
        if cur and used + need > BUDGET:
            groups.append(cur); cur, used = [], 0.0
        cur.append(o); used += need
    if cur:
        groups.append(cur)
    if plants:
        groups.append(plants)
    gres = [RES] * len(groups)
    if plants:
        gres[-1] = max(1024, RES // 2)
    if QUICK:
        groups = groups[:1]
    state['groups'] = [len(gp) for gp in groups]
    save()

    # ---------------------------------------------------------------- per atlas: join, UV, bake combined + albedo, rename material
    sc.cycles.samples = SPP
    sc.cycles.use_denoising = False
    sc.render.bake.margin = 6
    sc.render.bake.margin_type = 'EXTEND'
    sc.render.bake.use_clear = True
    sc.render.bake.target = 'IMAGE_TEXTURES'
    joined = []
    for gi, gp in enumerate(groups):
        stage(f'atlas {gi + 1}/{len(groups)}: uv')
        select_only(gp, gp[0])
        if len(gp) > 1:
            bpy.ops.object.join()
        ob = vl.objects.active
        ob.name = f'lm_{gi}'
        me = ob.data
        lm = me.uv_layers.new(name='LM')
        me.uv_layers.active = lm          # bake target
        me.uv_layers['UVMap'].active_render = True   # textures still read their own UVs
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.002, area_weight=1.0, correct_aspect=True, scale_to_bounds=False)
        bpy.ops.uv.average_islands_scale()
        bpy.ops.uv.pack_islands(rotate=True, margin=0.0015)
        bpy.ops.object.mode_set(mode='OBJECT')

        R_ = gres[gi]
        img = bpy.data.images.new(f'lm_{gi}', R_, R_, float_buffer=True, alpha=False)
        nodes = []
        for m in me.materials:
            if not m:
                continue
            m.use_nodes = True
            t = m.node_tree.nodes.new('ShaderNodeTexImage')
            t.image = img
            m.node_tree.nodes.active = t
            nodes.append((m, t))
        t0 = time.time()
        stage(f'atlas {gi + 1}/{len(groups)}: bake light')
        bpy.ops.object.bake(type='COMBINED', pass_filter={'EMIT', 'DIRECT', 'INDIRECT', 'DIFFUSE', 'TRANSMISSION'})
        img.filepath_raw = os.path.join(OUT, f'lm_{gi}.exr')
        img.file_format = 'OPEN_EXR'
        img.save()
        # albedo for the denoiser (fast)
        alb = bpy.data.images.new(f'lm_{gi}_alb', R_, R_, float_buffer=True, alpha=False)
        for m, t in nodes:
            t.image = alb
        sc.cycles.samples = 8
        stage(f'atlas {gi + 1}/{len(groups)}: bake albedo')
        bpy.ops.object.bake(type='DIFFUSE', pass_filter={'COLOR'})
        alb.filepath_raw = os.path.join(OUT, f'lm_{gi}_alb.exr')
        alb.file_format = 'OPEN_EXR'
        alb.save()
        sc.cycles.samples = SPP
        state['atlases'].append(dict(i=gi, objects=len(gp), tris=sum(len(p.vertices) - 2 for p in me.polygons), minutes=round((time.time() - t0) / 60, 1)))
        # web material: one per atlas, lightmap UV only
        wm = bpy.data.materials.new(f'lm_{gi}')
        me.materials.clear()
        me.materials.append(wm)
        while len(me.uv_layers) > 1:
            me.uv_layers.remove(me.uv_layers['UVMap'])
        joined.append(ob)
        save()

    # ---------------------------------------------------------------- glass + sheer (not baked: drawn transparent on the web)
    stage('glass')
    gm = bpy.data.materials.new('glass')
    for o in glass:
        o.data.materials.clear(); o.data.materials.append(gm)
    shm = bpy.data.materials.new('sheer')
    for o in sheer:
        o.data.materials.clear(); o.data.materials.append(shm)
    if glass:
        select_only(glass, glass[0]); bpy.ops.object.join() if len(glass) > 1 else None
        vl.objects.active.name = 'glass'
        joined.append(vl.objects.active)
    if sheer:
        select_only(sheer, sheer[0]); bpy.ops.object.join() if len(sheer) > 1 else None
        vl.objects.active.name = 'sheer'
        joined.append(vl.objects.active)

    # ---------------------------------------------------------------- export
    stage('export')
    select_only(joined, joined[0])
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, 'walk.glb'), export_format='GLB', use_selection=True,
                              export_texcoords=True, export_normals=True, export_materials='EXPORT', export_apply=False,
                              export_yup=True, export_lights=False, export_cameras=False)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, 'walk_baked.blend'), copy=True)
    stage('done')
except Exception:
    state['errors'].append(traceback.format_exc()[-3000:])
    stage('failed')
