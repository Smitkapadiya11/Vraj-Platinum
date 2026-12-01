"""Layout check for the walkthrough: colliders exactly as walk_bake.py computes them, then the
same nav grid as Walkthrough.ts (R = 0.22 body radius), flood fill from the spawn, a report of
which rooms are reachable and how wide the tightest passage into each one is, and a top-down PNG.

    python3 navcheck.py [walk_scene.blend] [out.png]
"""
import bpy, os, sys, json, math
from mathutils import Vector
import numpy as np
from PIL import Image, ImageDraw

W = os.path.join(os.path.expanduser('~'), 'VrajPlatinum_render')
REPO = os.path.join(W, 'Vraj-Platinum-main')
a = [x for x in sys.argv[1:] if not x.startswith('-')]
BLEND = a[0] if a else os.path.join(W, 'walk', 'walk_scene.blend')
PNG = a[1] if len(a) > 1 else '/tmp/navmap.png'
bpy.ops.wm.open_mainfile(filepath=BLEND)
sc = bpy.context.scene
dg = bpy.context.evaluated_depsgraph_get()


def bbox(o):
    e = o.evaluated_get(dg)
    me = e.to_mesh()
    vs = [e.matrix_world @ v.co for v in me.vertices] or [o.matrix_world.translation]
    e.to_mesh_clear()
    return [min(v.x for v in vs), max(v.x for v in vs), min(v.y for v in vs), max(v.y for v in vs), min(v.z for v in vs), max(v.z for v in vs)]


# balcony slider opened as in walk_bake.py
g = bpy.data.objects.get('gl4_0')
skip = set()
if g:
    b = bbox(g)
    mid = (b[0] + b[1]) / 2
    for o in bpy.data.objects:
        if o.name.startswith('fr4') and o.type == 'MESH':
            bb = bbox(o)
            if (bb[1] - bb[0]) < 0.12 and bb[0] > b[0] + 0.2 and bb[1] < b[1] - 0.2:
                skip.add(o.name)
nowalk = ('floor', 'bal_floor', 'ceiling', 'rug', 'w_shag', 'dl', 'w_led', 'w_cove', 'w_fan', 'bal_slab', 'w_track', 'split', 'w_clock', 'w_niche', 'w_fig')
col = []
for o in sc.objects:
    if o.type not in ('MESH', 'CURVE') or o.hide_render or not o.visible_get() or o.name in skip:
        continue
    if any(o.name.startswith(p) for p in nowalk):
        continue
    b = bbox(o)
    if o.name == 'gl4_0':
        b[0] = mid + 0.02
        b[2] -= 0.06; b[3] -= 0.06
    if b[5] < 0.18 or b[4] > 1.4 or (b[1] - b[0]) * (b[3] - b[2]) > 30:
        continue
    col.append([round(b[0], 3), round(b[1], 3), round(b[2], 3), round(b[3], 3), o.name])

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
    rooms.append(dict(id=r['id'], name=r['name'], rect=[x0, x1, y0, y1]))
rooms.append(dict(id='roadbalcony', name='Balcony', rect=[1.81, 7.01, -4.12, -2.87]))

# ---- nav grid (Blender x, y)
R, CELL = 0.22, 0.1
X0 = min(r['rect'][0] for r in rooms) - 0.3; Y0 = min(r['rect'][2] for r in rooms) - 0.3
GW = int(math.ceil((max(r['rect'][1] for r in rooms) + 0.3 - X0) / CELL))
GH = int(math.ceil((max(r['rect'][3] for r in rooms) + 0.3 - Y0) / CELL))
cx = X0 + (np.arange(GW) + 0.5) * CELL
cy = Y0 + (np.arange(GH) + 0.5) * CELL
XX, YY = np.meshgrid(cx, cy)
inroom = np.zeros_like(XX, bool)
for r in rooms:
    x0, x1, y0, y1 = r['rect']
    inroom |= (XX >= x0 - 0.06) & (XX <= x1 + 0.06) & (YY >= y0 - 0.06) & (YY <= y1 + 0.06)
# distance from every cell centre to the nearest collider (free-space clearance, metres)
dist = np.full(XX.shape, 9.0)
for x0, x1, y0, y1, _ in col:
    dx = np.maximum(np.maximum(x0 - XX, XX - x1), 0); dy = np.maximum(np.maximum(y0 - YY, YY - y1), 0)
    dist = np.minimum(dist, np.hypot(dx, dy))
blocked = (~inroom) | (dist < R + 0.02)

spawn = (5.55, 2.0)
def cell(x, y):
    return int((y - Y0) / CELL), int((x - X0) / CELL)
from collections import deque
sj, si = cell(*spawn)
# start from the most open spot within 1.5 m of the spawn (the squeeze report is about routes, not the doorway mat)
near = (~blocked) & (np.hypot(XX - spawn[0], YY - spawn[1]) < 1.5)
sj, si = np.unravel_index(np.argmax(np.where(near, dist, -1)), dist.shape)
# widest-path (maximin clearance) from spawn to every cell: how wide is the tightest squeeze on the best route
best = np.full(XX.shape, -1.0)
best[sj, si] = dist[sj, si]
import heapq
h = [(-best[sj, si], sj, si)]
while h:
    v, j, i = heapq.heappop(h); v = -v
    if v < best[j, i]:
        continue
    for dj, di in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nj, ni = j + dj, i + di
        if 0 <= nj < GH and 0 <= ni < GW and not blocked[nj, ni]:
            w = min(v, dist[nj, ni])
            if w > best[nj, ni]:
                best[nj, ni] = w; heapq.heappush(h, (-w, nj, ni))

report = []
for r in rooms:
    x0, x1, y0, y1 = r['rect']
    m = (XX >= x0) & (XX <= x1) & (YY >= y0) & (YY <= y1) & ~blocked
    tot = int(m.sum()); reach = int((m & (best > 0)).sum())
    squeeze = float(best[m & (best > 0)].max()) * 2 if reach else 0
    report.append(f"{r['id']:<14}{r['name']:<16}free {tot:4d}  reachable {reach:4d}  best-route squeeze width {squeeze:4.2f} m")
print('\n'.join(report))
json.dump(col, open('/tmp/colliders_check.json', 'w'))
np.savez('/tmp/nav.npz', blocked=blocked, best=best, dist=dist, inroom=inroom, X0=X0, Y0=Y0)

# ---- map
S = 60
img = Image.new('RGB', (GW * 6, GH * 6), (30, 30, 34))
px = img.load()
for j in range(GH):
    for i in range(GW):
        if not inroom[j, i]:
            c = (30, 30, 34)
        elif blocked[j, i]:
            c = (90, 60, 60)
        elif best[j, i] > 0:
            w = min(best[j, i] * 2, 1.4) / 1.4
            c = (int(220 * (1 - w)), int(120 + 120 * w), 90)
        else:
            c = (200, 60, 200)
        for y in range(6):
            for x in range(6):
                px[i * 6 + x, (GH - 1 - j) * 6 + y] = c
d = ImageDraw.Draw(img)
T = lambda x, y: ((x - X0) / CELL * 6, (GH - (y - Y0) / CELL) * 6)
for x0, x1, y0, y1, n in col:
    (a0, b0), (a1, b1) = T(x0, y1), T(x1, y0)
    d.rectangle([a0, b0, a1, b1], outline=(240, 240, 240))
for r in rooms:
    x0, x1, y0, y1 = r['rect']
    d.text(T(x0 + 0.1, y1 - 0.1), r['id'], fill=(255, 255, 0))
img.save(PNG)
print('map', PNG)
