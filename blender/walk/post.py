"""Lightmap post-process for the walkthrough: denoise (Intel OIDN, albedo-guided) -> Blender's AgX view
transform + exposure (same look as the Cycles renders) -> WebP for desktop (4096) and mobile (2048).

    python3 blender/walk/post.py <bake_out_dir> <public_walk_dir> [exposure]
Needs: pip install bpy==5.3.0 oidn pillow  (+ libtbb)
"""
import sys, os, glob, ctypes, json
import numpy as np
import bpy
import oidn
from PIL import Image

SRC, DST = sys.argv[1], sys.argv[2]
EXPOSURE = float(sys.argv[3]) if len(sys.argv) > 3 else 0.75
os.makedirs(DST, exist_ok=True)
_lib = [v for v in vars(oidn).values() if isinstance(v, ctypes.CDLL)][0]
_lib.oidnSetFilter1b.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_bool]


def load(path):
    im = bpy.data.images.load(path)
    w, h = im.size
    a = np.empty(w * h * 4, dtype=np.float32)
    im.pixels.foreach_get(a)
    bpy.data.images.remove(im)
    return a.reshape(h, w, 4), w, h


def denoise(col, alb):
    h, w, _ = col.shape
    c = np.ascontiguousarray(col[:, :, :3])
    al = np.ascontiguousarray(np.clip(alb[:, :, :3], 0, 1))
    out = np.zeros_like(c)
    d = oidn.NewDevice(); oidn.CommitDevice(d)
    f = oidn.NewFilter(d, 'RT')
    oidn.SetSharedFilterImage(f, 'color', c, oidn.FORMAT_FLOAT3, w, h)
    oidn.SetSharedFilterImage(f, 'albedo', al, oidn.FORMAT_FLOAT3, w, h)
    oidn.SetSharedFilterImage(f, 'output', out, oidn.FORMAT_FLOAT3, w, h)
    _lib.oidnSetFilter1b(f, b'hdr', True)
    oidn.CommitFilter(f); oidn.ExecuteFilter(f)
    oidn.ReleaseFilter(f); oidn.ReleaseDevice(d)
    return out


sc = bpy.context.scene
sc.view_settings.view_transform = 'AgX'
try:
    sc.view_settings.look = 'AgX - Base Contrast'
except Exception:
    pass
sc.view_settings.exposure = EXPOSURE
sc.render.image_settings.file_format = 'PNG'
sc.render.image_settings.color_mode = 'RGB'
sc.render.image_settings.color_depth = '8'

report = []
for p in sorted(glob.glob(os.path.join(SRC, 'lm_*.exr'))):
    if p.endswith('_alb.exr'):
        continue
    name = os.path.basename(p)[:-4]
    col, w, h = load(p)
    alb, _, _ = load(p.replace('.exr', '_alb.exr'))
    dn = denoise(col, alb)
    im = bpy.data.images.new(name, w, h, float_buffer=True, alpha=False)
    rgba = np.concatenate([dn, np.ones((h, w, 1), np.float32)], axis=2)
    im.pixels.foreach_set(rgba.ravel())
    png = os.path.join(SRC, name + '_tm.png')
    im.save_render(png, scene=sc)
    bpy.data.images.remove(im)
    pil = Image.open(png).convert('RGB')   # saved top-up; glTF flips V on export, so this matches flipY=false
    pil.save(os.path.join(DST, name + '.webp'), quality=86, method=6)
    pil.resize((w // 2, h // 2), Image.LANCZOS).save(os.path.join(DST, name + '_m.webp'), quality=84, method=6)
    report.append((name, w, round(float(col[:, :, :3].mean()), 3)))
print(json.dumps(report))
