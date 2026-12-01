"""Denoise each baked lightmap with OIDN (albedo-guided) and save it as a compact half-float EXR (DWAB),
so it can be moved off the laptop quickly.  Usage: python3 shrink.py <out_dir>"""
import sys, os, glob, ctypes
import numpy as np
import OpenEXR
import oidn

src = sys.argv[1]
dst = os.path.join(src, 'dn')
os.makedirs(dst, exist_ok=True)
lib = [v for v in vars(oidn).values() if isinstance(v, ctypes.CDLL)][0]
lib.oidnSetFilter1b.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_bool]


def read(p):
    with OpenEXR.File(p) as f:
        ch = f.channels()
        if 'RGB' in ch:
            a = ch['RGB'].pixels
        elif 'RGBA' in ch:
            a = ch['RGBA'].pixels[:, :, :3]
        else:
            a = np.stack([ch[k].pixels for k in ('R', 'G', 'B')], axis=-1)
    return np.ascontiguousarray(a.astype(np.float32))


for p in sorted(glob.glob(os.path.join(src, 'lm_*.exr'))):
    if p.endswith('_alb.exr'):
        continue
    name = os.path.basename(p)[:-4]
    out_p = os.path.join(dst, name + '.exr')
    if os.path.exists(out_p):
        print('skip', name); continue
    col = read(p)
    alb = np.clip(read(p[:-4] + '_alb.exr'), 0, 1)
    h, w, _ = col.shape
    out = np.zeros_like(col)
    d = oidn.NewDevice(); oidn.CommitDevice(d)
    f = oidn.NewFilter(d, 'RT')
    oidn.SetSharedFilterImage(f, 'color', col, oidn.FORMAT_FLOAT3, w, h)
    oidn.SetSharedFilterImage(f, 'albedo', np.ascontiguousarray(alb), oidn.FORMAT_FLOAT3, w, h)
    oidn.SetSharedFilterImage(f, 'output', out, oidn.FORMAT_FLOAT3, w, h)
    lib.oidnSetFilter1b(f, b'hdr', True)
    oidn.CommitFilter(f); oidn.ExecuteFilter(f)
    oidn.ReleaseFilter(f); oidn.ReleaseDevice(d)
    del alb, col
    hdr = {'compression': OpenEXR.DWAB_COMPRESSION, 'type': OpenEXR.scanlineimage}
    with OpenEXR.File(hdr, {'RGB': out.astype(np.float16)}) as f:
        f.write(out_p)
    print(name, w, h, os.path.getsize(out_p) // 1024, 'KB', flush=True)
