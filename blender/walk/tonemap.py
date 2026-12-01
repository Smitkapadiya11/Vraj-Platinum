"""Denoised lightmap EXRs -> Blender AgX view transform (same look as the Cycles renders) -> WebP (desktop 4096, mobile 2048).
    python3 blender/walk/tonemap.py <dn_dir> <public/walk> [exposure] [look]"""
import sys, os, glob
import bpy
from PIL import Image
import numpy as np
from scipy import ndimage
src, dst = sys.argv[1], sys.argv[2]
exp = float(sys.argv[3]) if len(sys.argv) > 3 else 0.75
look = sys.argv[4] if len(sys.argv) > 4 else 'None'
os.makedirs(dst, exist_ok=True)
sc = bpy.context.scene
sc.view_settings.view_transform = 'AgX'
sc.view_settings.look = look
sc.view_settings.exposure = exp
s = sc.render.image_settings
s.file_format = 'PNG'; s.color_mode = 'RGB'; s.color_depth = '8'
for p in sorted(glob.glob(os.path.join(src, 'lm_*.exr'))):
    n = os.path.basename(p)[:-4]
    im = bpy.data.images.load(p)
    png = f'/tmp/{n}_tm.png'
    im.save_render(png, scene=sc)
    pil = Image.open(png).convert('RGB')
    # fill the unbaked gutter around every UV island with its nearest baked texel, so mipmaps and
    # filtering never pull black into the seams (no dark dashed lines along wall edges)
    arr = np.asarray(pil)
    empty = arr.max(axis=2) < 4
    if empty.any() and not empty.all():
        idx = ndimage.distance_transform_edt(empty, return_distances=False, return_indices=True)
        arr = arr[idx[0], idx[1]]
        pil = Image.fromarray(arr)
    pil.save(os.path.join(dst, n + '.webp'), quality=88, method=5)
    pil.resize((pil.width // 2, pil.height // 2), Image.LANCZOS).save(os.path.join(dst, n + '_m.webp'), quality=85, method=5)
    print(n, pil.size, os.path.getsize(os.path.join(dst, n + '.webp')) // 1024, 'KB')
