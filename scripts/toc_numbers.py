"""Re-read the page numbers of a table of contents with Tesseract (digits only).

usage: python -P scripts/toc_numbers.py BOOK HYP.json PAGED.json OUT.json [--list]
Contents pages = unnumbered, sparse pages (docx_ocr.sparse) whose printed lines end in a separate piece
holding digits (the segmenter splits "entry ....... 165-1" at the dot leaders). Each such piece is read by
Tesseract (eng, digits and dashes only) and written in reading order "1–165" (the print sets the range right
to left, "165–1" seen left to right; an en dash is direction-neutral, so in RTL text "1–165" shows as printed). Our CTC model misreads these isolated numbers (954 for 354) and
puts the two ends in either order.
Per entry Tesseract's reading is taken if it fits the sequence (the entry starts at or after the previous
entry's start and at most 60 pages past its end), else ours (ends put in order) if that fits, else
whichever exists; data/BOOK/toc_fix.json overrides (hand readings of numbers broken in print). (Tesseract's confidence values are useless with a character whitelist.)
"""
import sys, os, re, json, subprocess, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image
import docx_ocr as D
from foreign import TESS, TD

RANGE = re.compile(r'^(\d{1,4})(?:[-–—](\d{1,4}))?$')

def clean(img):
    """keep the digits: drop dot leaders and fragments of the neighbouring lines (small components),
    crop to the rows of the remaining ink"""
    import numpy as np
    from scipy import ndimage
    a = np.asarray(img.convert('L')) < 128
    lab, n = ndimage.label(a)
    if n == 0: return img
    sl = ndimage.find_objects(lab)
    hs = [s[0].stop - s[0].start for s in sl]
    ws = [s[1].stop - s[1].start for s in sl]
    big = [i for i, h in enumerate(hs) if h >= 0.5 * max(hs)]
    top = min(sl[i][0].start for i in big); bot = max(sl[i][0].stop for i in big)
    keep = [i + 1 for i in range(n) if i in big or            # digits, and dashes inside their row band
            (ws[i] >= 0.4 * max(hs) and sl[i][0].start >= top and sl[i][0].stop <= bot)]
    m = np.isin(lab, keep)
    rows = np.flatnonzero(m.any(1)); cols = np.flatnonzero(m.any(0))
    out = np.where(m, 0, 255).astype('uint8')[max(0, rows[0] - 6):rows[-1] + 7, max(0, cols[0] - 10):cols[-1] + 11]
    out = np.pad(out, 12, constant_values=255)
    return Image.fromarray(out)

def read_digits(img, cleaned=True):
    if cleaned: img = clean(img)
    img = img.resize((img.width * 2, img.height * 2), Image.LANCZOS)
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'c.png'); img.save(p)
        r = subprocess.run([TESS, p, 'stdout', '--tessdata-dir', TD, '-l', 'eng', '--psm', '7',
                            '-c', 'tessedit_char_whitelist=0123456789-', 'tsv'],
                           capture_output=True, text=True, encoding='utf8')
    ws = [x.split('\t') for x in r.stdout.splitlines()[1:]]
    ws = [(x[11], float(x[10])) for x in ws if len(x) == 12 and x[11].strip() and float(x[10]) >= 0]
    if not ws: return '', 0
    t = re.sub(r'-+', '-', ''.join(w for w, _ in ws)).strip('-')
    return t, min(c for _, c in ws)

def parse_tess(t):
    m = RANGE.match(t)
    if not m: return None
    e, b = int(m.group(1)), int(m.group(2) or m.group(1))
    return (e, b) if 0 <= e - b < 250 else None          # (END, START): printed END-START

def parse_ours(t):
    g = [int(x) for x in re.findall(r'\d+', t) if len(x) <= 4]
    if len(g) == 1: return (g[0], g[0])
    if len(g) == 2 and 0 <= max(g) - min(g) < 250: return (max(g), min(g))   # we read the ends in either order
    return None

def main(book, hj, pj, outj, *flags):
    L = json.load(open(f'data/{book}/lines.json'))
    H = json.load(open(hj, encoding='utf8'))
    P = json.load(open(pj, encoding='utf8'))
    out = dict(H); st = dict(pieces=0, changed=0); entries = []
    for pg in sorted(L, key=int):
        if P[str(int(pg))]['page'] is not None: continue
        ls = D.page_lines(L, H, pg, None, cols=False)
        if not ls or not D.sparse(ls): continue
        groups = []                                   # rows as line dicts (same grouping as D.rows)
        for l in ls:
            if groups and abs(groups[-1][0]['y0'] - l['y0']) < 0.5 * l['h'] and abs(groups[-1][0]['y1'] - l['y1']) < 0.5 * l['h']:
                groups[-1].append(l)
            else: groups.append([l])
        for g in groups:
            if len(g) < 2: continue
            piece = min(g, key=lambda l: l['x0'])     # leftmost piece = the page numbers
            if not re.search(r'\d', piece['text']) or re.search(r'[א-ת]', piece['text']): continue
            st['pieces'] += 1
            im = Image.open(f'data/{book}/lines/{piece["id"]}.png')
            reads = []
            for cl in (True, False):                     # cleaned crop first, the raw crop as a second opinion
                t, conf = read_digits(im, cl)
                if re.fullmatch(r'\d{6,8}', t):          # dash lost: the split giving the shortest range
                    sp = [(int(t[:k]) - int(t[k:]), t[:k] + '-' + t[k:]) for k in (3, 4) if 3 <= len(t) - k <= 4]
                    sp = [x for x in sp if 0 <= x[0] < 250]
                    if sp: t = min(sp)[1]
                reads.append((parse_tess(t), t))
            entries.append((piece['id'], [r for r, _ in reads], parse_ours(H[piece['id']]), '/'.join(t for _, t in reads)))
    # choose per entry: Tesseract, else ours, whichever fits the sequence (an entry starts at or after the
    # previous entry's start, and not far beyond its end: sub-sections nest inside their section's range)
    prev = None
    for lid, te, ou, t in entries:          # te: Tesseract readings, cleaned crop first
        fits = lambda r: r and (prev is None or prev[1] <= r[1] <= prev[0] + 60)
        ft = [r for r in te if fits(r)]
        ch = ft[0] if ft else ou if fits(ou) else None          # nothing fits: leave the line as read
        src = 'tess' if ft else 'ours' if ch else 'none'
        st[src] = st.get(src, 0) + 1
        if ch:
            new = str(ch[1]) + (chr(0x2013) + str(ch[0]) if ch[1] != ch[0] else '')   # logical FIRST-LAST: shows as printed in RTL
            if new != H[lid]: st['changed'] += 1
            out[lid] = new; prev = ch
        if '--list' in flags: print(lid, repr(H[lid]), 'tess', repr(t), '->', src, repr(out[lid]))
    fx = f'data/{book}/toc_fix.json'                 # hand readings of numbers broken in print
    if os.path.exists(fx):
        for k, v in json.load(open(fx, encoding='utf8')).items():
            if not k.startswith('_'): out[k] = v; st['hand'] = st.get('hand', 0) + 1
    json.dump(out, open(outj, 'w', encoding='utf8'), ensure_ascii=False)
    print(book, st)

if __name__ == '__main__':
    main(*sys.argv[1:])
