"""Re-read the non-Hebrew passages (German, Latin, English, Greek) of an OCR'd book with Tesseract.

usage: python -P scripts/foreign.py BOOK HYP.json OUT_HYP.json [MODEL]
Our CTC model reads Hebrew; Latin and Greek script come out garbled. For each line with a run of
non-Hebrew words (>= 3 letters), the run's position in the line image comes from our model's CTC frames
(emph.line_words, CPU), widened to whole words; the crop is read by Tesseract (tessdata/: deu+lat+eng+fra,
and grc+ell when our reading looks Greek or the Latin reading is unsure; the more confident one wins).
Readings under 55% confidence are not used. Tesseract reads the crop left to right, which is how the
printer set it; numbers at the edges of the crop are left to our text; brackets and punctuation at the
edges are ours (logical order). Writes OUT_HYP_foreign_report.json (every replacement / rejection).
"""
import sys, os, re, json, math, subprocess, tempfile
import shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image

HEB = re.compile(r'[א-ת]')
LET = re.compile(r'[A-Za-z\u00c0-\u024f\u0370-\u03ff\u1f00-\u1fff\u0400-\u04ff\u0600-\u06ff]')
GRK = re.compile(r'[\u0370-\u03ff\u1f00-\u1fff]')
MARKS = re.compile('[\ue010-\ue013]')
TESS = os.environ.get('TESSERACT') or shutil.which('tesseract') or r'C:\Program Files\Tesseract-OCR\tesseract.exe'
TD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tessdata')

def foreign(w):
    """a word read mostly in non-Hebrew letters (our model sometimes mixes a Hebrew letter into a Latin word)"""
    w = MARKS.sub('', w)
    n, h = len(LET.findall(w)), len(HEB.findall(w))
    return n >= 1 and n > 2 * h

def runs_in(text):
    """[(first token, end token)] of the line's non-Hebrew runs (digits/punctuation inside a run belong to it)"""
    toks = text.split(' ')
    f = [foreign(w) for w in toks]
    out, i = [], 0
    while i < len(toks):
        if f[i]:
            j = i
            while j < len(toks) and (f[j] or (not HEB.search(toks[j]) and any(f[j + 1:j + 4]) and
                                               all(f[x] or not HEB.search(toks[x]) for x in range(j + 1, j + 1 + f[j + 1:j + 4].index(True))))):
                j += 1
            if sum(len(LET.findall(w)) for w in toks[i:j]) >= 3: out.append((i, j))
            i = j
        else: i += 1
    return toks, out

def snap(img, a, b, h):
    """widen [a, b) (line-image x) to whole words: grow while ink continues with gaps < 0.12 h"""
    import numpy as np
    ink = (np.asarray(img.convert('L')) < 128).any(0)
    g = max(3, int(0.12 * h))
    while a > 0 and ink[max(0, a - g):a].any(): a -= 1
    while b < len(ink) and ink[b:b + g].any(): b += 1
    return a, b

EDGE = '()[]{}.,;:"\' ‚„“”—–-'
def lead(w): return w[:len(w) - len(w.lstrip(EDGE))]
def trail(w):
    """ours' closing punctuation, with a footnote marker glued to the word (Studien3)) -> '3)'"""
    m = re.search(r'\d{1,3}\)[^\w]*$', w)
    return w[m.start():] if m else w[len(w.rstrip(EDGE)):]
ROMAN = re.compile(r'^[IVXLCDM0-9.,:;\-—–]+$')

def tess(img, lang):
    """-> (text, mean word confidence)"""
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'c.png'); img.save(p)
        r = subprocess.run([TESS, p, 'stdout', '--tessdata-dir', TD, '-l', lang, '--psm', '7', 'tsv'],
                           capture_output=True, text=True, encoding='utf8')
    ws = [x.split('	') for x in r.stdout.splitlines()[1:]]
    ws = [(x[11], float(x[10])) for x in ws if len(x) == 12 and x[11].strip() and float(x[10]) >= 0]
    while ws and not LET.search(ws[0][0]): ws.pop(0)        # numbers beside the run belong to the Hebrew text
    while ws and not LET.search(ws[-1][0]): ws.pop()
    if not ws: return '', 0
    return ' '.join(w for w, _ in ws), sum(c for _, c in ws) / len(ws)

def main(book, hj, outj, model='models/ctc_lstm_v1_final.pt'):
    import difflib
    from emph import load, line_words
    L = json.load(open(f'data/{book}/lines.json'))
    Hy = json.load(open(hj, encoding='utf8'))
    out, rep = dict(Hy), []
    st = dict(lines=0, runs=0, replaced=0, skipped=0)
    cand = {l['id']: l for v in L.values() for l in v['lines'] if runs_in(Hy.get(l['id'], ''))[1]}
    m, cs = load(model, 'cpu')              # word positions from our model's CTC frames (CPU: a few hundred lines)
    F = line_words(m, cs, [f'data/{book}/lines/{i}.png' for i in sorted(cand)], 'cpu')
    for lid, l in sorted(cand.items()):
            t = Hy[lid]
            toks, rs = runs_in(t)
            st['lines'] += 1; st['runs'] += len(rs)
            # visual groups: maximal runs of the model's visual words that are not Hebrew; a run of ours takes
            # the extent of every group holding one of its words (LTR runs keep their order: match by text)
            vis = F[lid]['vis']
            vg, cur = [], None
            for k, (w, x0, x1) in enumerate(vis):
                if foreign(w) or (not HEB.search(w) and cur is not None):
                    if cur is None: cur = [x0, x1, set()]; vg.append(cur)
                    cur[0] = min(cur[0], x0); cur[1] = max(cur[1], x1); cur[2].add(w)
                else: cur = None
            groups = []
            for i, j in rs:
                want = {MARKS.sub('', w) for w in toks[i:j]}
                gs = [g for g in vg if g[2] & want]
                groups.append((min(g[0] for g in gs), max(g[1] for g in gs)) if gs else None)
            mr, mg = [], []                    # runs that fall in the same group: one replacement
            for r_, g in zip(rs, groups):
                if mr and g and mg[-1] and g[0] < mg[-1][1] and mg[-1][0] < g[1]:
                    if any(HEB.search(w) for w in toks[mr[-1][1]:r_[0]]):   # a Hebrew word between: keep ours
                        mg[-1] = None; mr.append(r_); mg.append(None); continue
                    mr[-1] = (mr[-1][0], r_[1]); mg[-1] = (min(g[0], mg[-1][0]), max(g[1], mg[-1][1]))
                else: mr.append(r_); mg.append(g)
            rs, groups = mr, mg
            img = Image.open(f'data/{book}/lines/{lid}.png')
            new = list(toks)
            for (i, j), g in sorted(zip(rs, groups), key=lambda z: -z[0][0]):
                if g is None: st['skipped'] += 1; continue
                x0, x1 = g
                ours = ' '.join(toks[i:j])
                greek = len(GRK.findall(ours)) > 0.4 * len(LET.findall(ours))
                core_ours = [MARKS.sub('', w).strip(EDGE) for w in toks[i:j]]
                if all(ROMAN.match(w) or not LET.search(w) for w in core_ours if w): continue   # roman numerals: ours is fine
                a, b = snap(img, max(0, int(x0)), min(img.width, int(x1)), l['h'])
                box = (max(0, a - 6), 0, min(img.width, b + 6), img.height)
                if box[2] - box[0] < 15: continue
                crop = img.crop(box)
                crop = crop.resize((crop.width * 2, crop.height * 2), Image.LANCZOS)
                cands = [tess(crop, 'deu+lat+eng+fra')]
                if greek or cands[0][1] < 75: cands.append(tess(crop, 'grc+ell'))
                r, conf = max(cands, key=lambda c: c[1])
                if conf < 55: rep.append((lid, 'lowconf', ours, r, conf)); continue
                no, nr = len(LET.findall(ours)), len(LET.findall(r))
                if no >= 4 and nr > 2.5 * no + 4:            # crop ran into Hebrew read as Latin
                    rep.append((lid, 'toolong', ours, r, conf)); continue
                r = r.strip(EDGE)
                if not r or HEB.search(r) or not LET.search(r): continue
                w0, w1 = MARKS.sub('', toks[i]), MARKS.sub('', toks[j - 1])
                if re.search(r'\d{1,3}\)[^\w]*$', w1): r = re.sub(r'\d+$', '', r)   # Tesseract's copy of the marker
                r = lead(w0) + r + trail(w1)       # brackets/punctuation at the edges: ours (logical order)
                mk = ''.join(MARKS.findall(ours))      # keep emphasis markers balanced
                op = ''.join(c for c in mk if c in ''); cl = ''.join(c for c in mk if c in '')
                new[i:j] = [op + r + cl]; st['replaced'] += 1
                rep.append((lid, ours, r))
            out[lid] = ' '.join(new)
    json.dump(out, open(outj, 'w', encoding='utf8'), ensure_ascii=False)
    json.dump(rep, open(outj[:-5] + '_foreign_report.json', 'w', encoding='utf8'), ensure_ascii=False, indent=0)
    print(book, st)

if __name__ == '__main__':
    main(*sys.argv[1:5])
