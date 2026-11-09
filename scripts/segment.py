"""Fast projection-based line segmenter for clean single-column letterpress scans.

usage: python -P scripts/segment.py BOOK   (reads data/BOOK/pages/*.png, writes data/BOOK/lines.json
and line crops to data/BOOK/lines/pXXXX_LL.png)
"""
import sys, os, json, glob
import numpy as np
from PIL import Image
from scipy import ndimage
from multiprocessing import Pool

def load_ink(fn):
    im = np.array(Image.open(fn).convert('L'))
    return im < 128  # True = ink

def deskew(ink):
    small = ink[::4, ::4].astype(np.float32)
    best, ba = -1, 0.0
    for a in np.arange(-1.5, 1.51, 0.1):
        r = ndimage.rotate(small, a, reshape=False, order=0)
        s = np.var(r.sum(1))
        if s > best:
            best, ba = s, a
    return ba

def runs(mask):
    """start/end (exclusive) of True runs in a 1d bool array"""
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0]))

def clean(ink):
    # drop tiny specks (noise) and huge components (borders/blotches) for profiling
    lab, n = ndimage.label(ink)
    if n == 0:
        return ink
    sizes = ndimage.sum(ink, lab, range(1, n + 1))
    keep = np.zeros(n + 1, bool)
    keep[1:] = sizes >= 12
    return keep[lab]

def segment_page(fn):
    ink0 = load_ink(fn)
    ang = deskew(ink0)
    if abs(ang) > 0.05:
        ink0 = ndimage.rotate(ink0.astype(np.uint8), ang, reshape=False, order=0) > 0
    ink = clean(ink0)
    H, W = ink.shape
    rowsum = ink.sum(1)
    rows = runs(rowsum > 2)
    if not rows:
        return fn, ang, []
    heights = np.array([b - a for a, b in rows])
    med = np.median(heights[heights > 10]) if (heights > 10).any() else 30
    # merge small rows (dots, nikud, quote marks, broken pieces) into nearest neighbour line
    merged = []
    for a, b in rows:
        merged.append([a, b])
    changed = True
    while changed:
        changed = False
        for i, (a, b) in enumerate(merged):
            if b - a < 0.45 * med and len(merged) > 1:
                gaps = []
                if i > 0: gaps.append((a - merged[i - 1][1], i - 1))
                if i < len(merged) - 1: gaps.append((merged[i + 1][0] - b, i + 1))
                g, j = min(gaps)
                if g < 0.6 * med:
                    lo, hi = sorted([i, j])
                    merged[lo] = [min(merged[lo][0], merged[hi][0]), max(merged[lo][1], merged[hi][1])]
                    del merged[hi]
                    changed = True
                    break
    # split bands that are really 2+ touching lines (tight leading: ascenders/descenders touch, so the
    # projection profile never reaches zero between them). Cut at the lowest-ink row near the middle.
    hs = np.array([b - a for a, b in merged])
    ref = np.percentile(hs[hs > 0.45 * med], 30) if (hs > 0.45 * med).any() else med
    prof = np.convolve(rowsum, np.ones(5) / 5, mode='same')
    split, queue = [], list(merged)
    while queue:
        a, b = queue.pop(0)
        if b - a > 1.6 * ref:
            lo, hi = int(a + 0.35 * ref), int(b - 0.35 * ref)
            if hi > lo:
                cut = lo + int(np.argmin(prof[lo:hi]))
                queue[:0] = [[a, cut], [cut, b]]
                continue
        split.append([a, b])
    merged = split
    lines = []
    for a, b in merged:
        h = b - a
        if h < 0.3 * med:
            continue
        band = ink[a:b]
        colsum = band.sum(0)
        segs = runs(colsum > 0)
        if not segs:
            continue
        # split on wide horizontal gaps (column gutters)
        groups = [[segs[0][0], segs[0][1]]]
        for s, e in segs[1:]:
            if s - groups[-1][1] > max(110, 2.2 * med):
                groups.append([s, e])
            else:
                groups[-1][1] = e
        # Hebrew: right-to-left reading order of column pieces
        for x0, x1 in sorted(groups, key=lambda g: -g[1]):
            if x1 - x0 < 0.6 * med:
                continue
            lines.append(dict(x0=int(x0), x1=int(x1), y0=int(a), y1=int(b), h=int(h)))
    return fn, ang, lines

def crop_and_save(args):
    fn, ang, lines, outdir = args
    im = Image.open(fn).convert('L')
    if abs(ang) > 0.05:
        im = im.rotate(ang, resample=Image.NEAREST, fillcolor=255)
    stem = os.path.splitext(os.path.basename(fn))[0]
    for i, l in enumerate(lines):
        pad = max(6, int(0.18 * l['h']))
        box = (max(0, l['x0'] - 2 * pad), max(0, l['y0'] - pad), min(im.width, l['x1'] + 2 * pad), min(im.height, l['y1'] + pad))
        im.crop(box).save(f'{outdir}/{stem}_{i:02d}.png')
        l['id'] = f'{stem}_{i:02d}'

def work(fn):
    fn, ang, lines = segment_page(fn)
    return fn, ang, lines

if __name__ == '__main__':
    book = sys.argv[1]
    files = sorted(glob.glob(f'data/{book}/pages/p*.png'))
    if len(sys.argv) > 2:
        files = [f for f in files if any(f.endswith(f'p{int(p):04d}.png') for p in sys.argv[2:])]
    outdir = f'data/{book}/lines'
    os.makedirs(outdir, exist_ok=True)
    with Pool(12) as pool:
        res = pool.map(work, files, chunksize=4)
        args = [(fn, ang, lines, outdir) for fn, ang, lines in res]
        # crop in main process to keep ids stable
        for a in args:
            crop_and_save(a)
    out = {os.path.basename(fn)[1:5]: dict(angle=float(ang), lines=lines) for fn, ang, lines, _ in args}
    if len(sys.argv) <= 2:
        json.dump(out, open(f'data/{book}/lines.json', 'w'))
    print(book, len(files), 'pages', sum(len(v['lines']) for v in out.values()), 'lines')
