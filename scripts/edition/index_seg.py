"""Column-aware segmentation + OCR of the index pages (מפתחות) of מבוא לנוסח המשנה.

The general segmenter reads table rows straight across the page, so the three index columns came out
interleaved. Here each page is split into full-width bands (headings, prose, footnotes: anything with
ink in a gutter) and table regions; a table region is cut into its columns, each column into lines, and
each line into fields (text at the right, page numbers at the left edge). Every field is OCR'd alone.

usage: python -P scripts/edition/index_seg.py [first last]   (scan numbers; default 801 818)
writes out/edition-data/index/lines.json and crops under out/edition-data/index/crops/
"""
import sys, os, json, subprocess
import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from segment import deskew, runs, clean

OUT = os.path.join(ROOT, 'out', 'edition-data', 'index')
CROPS = os.path.join(OUT, 'crops')
MODEL = os.path.join(ROOT, 'models', 'ctc_lstm_v1_final.pt')


def lines_in(ink, y0, y1, x0, x1, med=None):
    """horizontal-projection lines inside a box -> [(a, b)] absolute y, merging specks into neighbours"""
    rs = ink[y0:y1, x0:x1].sum(1)
    rows = [(a + y0, b + y0) for a, b in runs(rs > 1)]
    if not rows:
        return []
    hs = np.array([b - a for a, b in rows])
    med = med or (np.median(hs[hs > 12]) if (hs > 12).any() else 30)
    out = []
    for a, b in rows:
        if out and (b - a < 0.45 * med or out[-1][1] - out[-1][0] < 0.45 * med) and a - out[-1][1] < 0.5 * med:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return [(a, b) for a, b in out if b - a >= 0.35 * med]


def fields(ink, a, b, x0, x1, gap):
    """split a line into pieces separated by horizontal gaps wider than `gap` (right-to-left order)"""
    cs = ink[a:b, x0:x1].sum(0)
    segs = [(s + x0, e + x0) for s, e in runs(cs > 0)]
    if not segs:
        return []
    groups = [list(segs[0])]
    for s, e in segs[1:]:
        if s - groups[-1][1] > gap:
            groups.append([s, e])
        else:
            groups[-1][1] = e
    return sorted(groups, key=lambda g: -g[1])


def gutters(ink):
    """x-centres of the two column gutters: least-ink strips near 1/3 and 2/3 of the text width"""
    cols = np.where(ink.sum(0) > 3)[0]
    L, R = cols[0], cols[-1]
    prof = ndimage.uniform_filter1d(ink.sum(0).astype(float), 25)
    out = []
    for f in (1 / 3, 2 / 3):
        c = int(L + f * (R - L)); w = int(0.08 * (R - L))
        out.append(c - w + int(np.argmin(prof[c - w:c + w])))
    return L, R, sorted(out)


def segment(n):
    fn = os.path.join(ROOT, 'data', '33110', 'pages', f'p{n:04d}.png')
    im = Image.open(fn).convert('L')
    ink0 = np.array(im) < 128
    ang = deskew(ink0)
    if abs(ang) > 0.05:
        im = im.rotate(ang, resample=Image.NEAREST, fillcolor=255)
        ink0 = np.array(im) < 128
    ink = clean(ink0)
    H, W = ink.shape
    L, R, (g1, g2) = gutters(ink)
    # rows that put ink into a gutter strip belong to full-width bands
    strip = 6
    span = (ink[:, g1 - strip:g1 + strip].sum(1) > 0) | (ink[:, g2 - strip:g2 + strip].sum(1) > 0)
    span = ndimage.binary_dilation(span, iterations=12)
    allrows = lines_in(ink, 0, H, L, R + 1)
    med = float(np.median([b - a for a, b in allrows if b - a > 12]))
    items = []
    # walk the page: maximal y-ranges of span / non-span
    edges = np.flatnonzero(np.diff(np.concatenate([[0], span.astype(np.int8), [0]])))
    cuts = sorted(set([0, H] + list(edges)))
    for y0, y1 in zip(cuts, cuts[1:]):
        if y1 - y0 < 3:
            continue
        if span[(y0 + y1) // 2]:
            for a, b in lines_in(ink, y0, y1, L, R + 1, med):
                pcs = fields(ink, a, b, L, R + 1, max(110, 2.2 * med))
                items.append(dict(kind='span', y0=a, y1=b, x0=int(min(p[0] for p in pcs)),
                                  x1=int(max(p[1] for p in pcs)), pieces=[list(map(int, p)) for p in pcs]))
        else:
            for col, (x0, x1) in enumerate([(g2, R + 1), (g1, g2), (L, g1)]):   # right column first
                for a, b in lines_in(ink, y0, y1, x0, x1, med):
                    pcs = fields(ink, a, b, x0, x1, 0.9 * med)
                    if not pcs:
                        continue
                    items.append(dict(kind='col', col=col, y0=a, y1=b, x0=int(pcs[-1][0]), x1=int(pcs[0][1]),
                                      pieces=[list(map(int, p)) for p in pcs]))
    # crops: one per piece, plus one for the whole line
    stem = f'p{n:04d}'
    k = 0
    for it in items:
        it['crops'] = []
        h = it['y1'] - it['y0']; pad = max(6, int(0.18 * h))
        for p in [[it['x0'], it['x1']]] + it['pieces']:
            box = (max(0, p[0] - 2 * pad), max(0, it['y0'] - pad), min(W, p[1] + 2 * pad), min(H, it['y1'] + pad))
            cid = f'{stem}_{k:03d}'; k += 1
            im.crop(box).save(os.path.join(CROPS, cid + '.png'))
            it['crops'].append(cid)
    return dict(scan=n, angle=float(ang), size=[W, H], gutters=[int(g1), int(g2)], text=[int(L), int(R)], med=med,
                items=items)


def main():
    first, last = (int(a) for a in sys.argv[1:3]) if len(sys.argv) > 2 else (801, 818)
    os.makedirs(CROPS, exist_ok=True)
    pages = {n: segment(n) for n in range(first, last + 1)}
    man = os.path.join(OUT, 'crops.txt')
    with open(man, 'w') as f:
        for pg in pages.values():
            for it in pg['items']:
                for c in it['crops']:
                    f.write(os.path.join(CROPS, c + '.png') + '\n')
    hyp = os.path.join(OUT, 'hyp.json')
    subprocess.run([sys.executable, '-P', os.path.join(ROOT, 'scripts', 'ctc_infer.py'), MODEL, hyp, man], check=True)
    h = json.load(open(hyp, encoding='utf8'))
    for pg in pages.values():
        for it in pg['items']:
            it['line'] = h[it['crops'][0]]
            it['fields'] = [h[c] for c in it['crops'][1:]]
    json.dump(pages, open(os.path.join(OUT, 'lines.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=0, default=int)
    print(sum(len(p['items']) for p in pages.values()), 'lines')


if __name__ == '__main__':
    main()
