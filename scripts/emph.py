"""Emphasis detection per word: letter-spaced (ש פ ו ר, "spaced") vs bold type.

Letter positions come from the CTC model (each letter is emitted at a frame near its centre).
Spaced: the widest blank column run between each pair of adjacent Hebrew letters (median over the word's
  pairs) relative to the line's x-height. Bimodal on the Tannaim volume: plain < 0.18, spaced 0.36-0.57.
Bold: stroke width (2 x mean distance transform on the stroke medial axis) / x-height, smoothed over
  the word and its neighbours, relative to the book's median (its regular text). Weights overlap per word (the Tannaim volume
  sets quoted lemmas in a lighter face; Tosefet Rishonim's body face is heavy and its lemmas light), so
  per-word bold is unreliable: off unless EMPH_BOLD=1.

usage (features + BY labels on 40976):  python -P scripts/emph.py train MODEL OUT.json
usage (apply to a book):  python -P scripts/emph.py apply MODEL BOOK OUT_HYP.json
  OUT_HYP.json = {line_id: text with markers}: SP0..SP1 around spaced words, BO0..BO1 around bold
  (private-use chars; strip() removes them). Also writes OUT_HYP_feats.json (per-word measurements).
"""
import sys, os, json, re
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ctc_model import load_line, to_logical, H

HEB = re.compile(r'[א-ת]')
SP0, SP1, BO0, BO1 = '', '', '', ''
MARKS = SP0 + SP1 + BO0 + BO1
QUOTES = "'" + '"' + '׳״'

def strip(t):
    return t.translate({ord(c): None for c in MARKS})

def line_words(model, charset, paths, dev='cpu', bs=24):
    """{line_id: {text: logical OCR text, h: line px height, words: [feature dict or None per word of text]}}"""
    import torch
    from PIL import Image
    from scipy import ndimage
    import difflib
    out = {}
    for s in range(0, len(paths), bs):
        chunk = paths[s:s + bs]
        arrs = [load_line(p) for p in chunk]
        W = (max(a.shape[1] for a in arrs) + 3) // 4 * 4
        x = torch.zeros(len(arrs), 1, H, W)
        for k, a in enumerate(arrs): x[k, 0, :, :a.shape[1]] = torch.from_numpy(a)
        wl = torch.tensor([a.shape[1] // 4 for a in arrs])
        with torch.inference_mode():
            lo = model(x.to(dev), wl.to(dev)).float().argmax(-1).cpu().numpy()
        for k, p in enumerate(chunk):
            seq = lo[k, :int(wl[k])]
            chars, prev = [], 0                      # (visual char, frame)
            for f, c in enumerate(seq):
                if c != prev and c != 0: chars.append((charset[c - 1], f))
                prev = c
            vw, cur = [], []                         # visual words
            for ch, f in chars:
                if ch == ' ':
                    if cur: vw.append(cur); cur = []
                else: cur.append((ch, f))
            if cur: vw.append(cur)
            im = np.asarray(Image.open(p).convert('L')) < 128          # full-resolution ink
            sc = im.shape[0] / H                                       # original px per model px
            hh = im.shape[0]; core = im[hh // 4: 3 * hh // 4]
            rows = im.sum(1); xh = max(4, int((rows > 0.35 * rows.max()).sum())) if rows.max() else hh // 2
            dt = ndimage.distance_transform_edt(im)
            ridge = (dt == ndimage.maximum_filter(dt, size=3)) & (dt > 0)
            X = lambda f: int((f + .5) * 4 * sc)                       # frame centre -> original x
            feats = []
            for w in vw:
                n = sum(1 for ch, _ in w if HEB.match(ch))
                # widest blank column run between each pair of adjacent letters (median over pairs) / x-height
                pg = []
                hl = [k for k, (ch, _) in enumerate(w) if HEB.match(ch)]
                for j, k in zip(hl, hl[1:]):                         # adjacent letters, or across ' and " only
                    if all(w[q][0] in QUOTES for q in range(j + 1, k)):
                        col = core[:, X(w[j][1]):X(w[k][1])].any(0); r = best = 0
                        for c in col:
                            r = 0 if c else r + 1; best = max(best, r)
                        pg.append(best)
                gap = float(np.median(pg)) / xh if pg else None
                x0 = max(0, int(w[0][1] * 4 * sc)); x1 = min(im.shape[1], int((w[-1][1] + 1) * 4 * sc))
                r = ridge[:, x0:x1]
                sw = 2 * float(dt[:, x0:x1][r].mean()) / xh if r.any() else None
                feats.append(dict(w=to_logical(''.join(ch for ch, _ in w)), gap=gap, sw=sw, n=n, x0=x0, x1=x1))
            logical = to_logical(''.join(c for c, _ in chars))
            # visual word order -> logical words: match by text (mixed RTL/LTR lines reorder runs)
            lw = logical.split(' ')
            vis = feats[::-1]
            sm = difflib.SequenceMatcher(None, lw, [f['w'] for f in vis], autojunk=False)
            per = [None] * len(lw)
            for a0, b0, size in sm.get_matching_blocks():
                for d in range(size): per[a0 + d] = vis[b0 + d]
            out[os.path.splitext(os.path.basename(p))[0]] = dict(text=logical, h=int(im.shape[0]), words=per,
                                                              vis=[(f['w'], f['x0'], f['x1']) for f in feats])
    return out

SP_GAP_N = 0.21     # ... or >= 0.21 next to a spaced word
SP_GAP = 0.25        # spaced: median blank gap between adjacent letters >= 0.25 x-height (plain <0.18, spaced 0.36-0.57)
BOLD = os.environ.get('EMPH_BOLD', '0') == '1'   # off by default: unreliable on these books (see README)
BO_T, BO_MIN = 1.22, 2   # bold: 3-word median stroke/x-height >= BO_T x book median, in runs of >= BO_MIN words
                         # (or one word of >= 4 letters); approximate - see README

def decide(F, gap=None):
    """F = line_words output -> ({line_id: marked text}, stats)
    bold reference = the book's median stroke/x-height (its regular text). Not the page: the Tannaim volume
    sets quoted lemmas in a lighter face, against which regular text would look bold."""
    allv = [w['sw'] for v in F.values() for w in v['words'] if w and w['sw'] and w['n'] >= 3 and (w['gap'] or 0) < SP_GAP]
    gref = float(np.median(allv)) if allv else 1.0
    out, st = {}, dict(words=0, spaced=0, bold=0)
    for lid, v in F.items():
        ws = v['words']; lw = v['text'].split(' ')
        G = gap or SP_GAP
        sp = [bool(w and w['gap'] is not None and w['gap'] >= G) for w in ws]
        for i, w in enumerate(ws):                   # a word next to a spaced one, with a wide-ish gap
            if not sp[i] and w and w['gap'] is not None and w['gap'] >= SP_GAP_N and                ((i > 0 and sp[i - 1]) or (i + 1 < len(ws) and sp[i + 1])): sp[i] = True
        for i in range(1, len(ws) - 1):              # unmeasurable word (one letter: ר', ו) inside a spaced run
            if not sp[i] and sp[i - 1] and sp[i + 1] and (ws[i] is None or ws[i]['gap'] is None): sp[i] = True
        ref = gref
        rel = [(w['sw'] / ref if (w and w['sw'] and w['n'] >= 2 and not sp[i]) else None) for i, w in enumerate(ws)]
        sm = []
        for i in range(len(ws)):                     # median of the word and its neighbours (letter shapes vary)
            win = [x for x in rel[max(0, i - 1):i + 2] if x is not None]
            sm.append(float(np.median(win)) if (rel[i] is not None and win) else None)
        bo = [bool(BOLD and x is not None and x >= BO_T) for x in sm]
        i = 0
        while i < len(bo):                           # keep runs of >= BO_MIN words, or a single long word
            if not bo[i]: i += 1; continue
            j = i
            while j < len(bo) and bo[j]: j += 1
            if j - i < BO_MIN and not (ws[i] and ws[i]['n'] >= 4 and rel[i] and rel[i] >= BO_T + 0.08):
                for k in range(i, j): bo[k] = False
            i = j
        parts = []
        for i, t in enumerate(lw):
            st['words'] += 1
            if sp[i]: parts.append(SP0 + t + SP1); st['spaced'] += 1
            elif bo[i]: parts.append(BO0 + t + BO1); st['bold'] += 1
            else: parts.append(t)
        out[lid] = ' '.join(parts).replace(SP1 + ' ' + SP0, ' ').replace(BO1 + ' ' + BO0, ' ')
    return out, st

def load(mp, dev='cpu'):
    import torch
    from ctc_model import CTCRec
    ck = torch.load(mp, map_location='cpu', weights_only=False)
    cfg = ck['cfg']
    m = CTCRec(cfg['nclass'], head=cfg['head'], width=cfg['width'], layers=cfg['layers'], lite=cfg.get('lite', False))
    m.load_state_dict(ck['model']); m.eval().to(dev)
    return m, ck['charset']

def labels_40976():
    """line_id -> list of (word, is_bold_in_BY) for perfectly aligned lines"""
    from align import build_streams, Stream
    from textnorm import FN
    by = json.load(open('data/by_37790.json', encoding='utf8'))
    body, body_fn, foot, foot_fn, order = build_streams(by)
    em_b = np.zeros(len(body) + 1, bool); o = 0
    for b in by['blocks']:
        for s, e in b['emph']: em_b[o + s:o + e] = True
        o += len(b['text']) + 1
    em_f = np.zeros(len(foot) + 1, bool); o = 0
    for f in order:
        o += 2
        for s, e in by['footnotes'][f]['emph']: em_f[o + s:o + e] = True
        o += len(by['footnotes'][f]['text']) + 1
    st = {'b': (Stream('b', body, body_fn), em_b), 'f': (Stream('f', foot, foot_fn), em_f)}
    A = json.load(open('data/40976/align_v1.json', encoding='utf8'))['lines']
    out = {}
    for lid, v in A.items():
        if v.get('stream') not in st or v.get('err', 1) > 0 or 'ks' not in v: continue
        S, em = st[v['stream']]
        a, b = int(S.idx[v['ks']]), int(S.idx[min(v['ke'], len(S.idx) - 1)])
        txt = S.orig[a:b]
        words = []
        for m in re.finditer(r'\S+', txt):
            w = m.group().replace(FN, '')
            if not w: continue
            heb = [i for i in range(m.start(), m.end()) if HEB.match(txt[i])]
            if heb: words.append((w, bool(em[a + heb[len(heb) // 2]])))
        out[lid] = words
    return out

if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'train':
        mp, outj = sys.argv[2:4]
        lab = labels_40976()
        ids = sorted(lab)
        import random; random.seed(1); random.shuffle(ids); ids = ids[:int(os.environ.get('EMPH_N', '6000'))]
        m, cs = load(mp)
        F = line_words(m, cs, [f'data/40976/lines/{i}.png' for i in ids])
        rows = []
        import difflib
        key = lambda w: ''.join(HEB.findall(w))
        for i in ids:
            ws = [w for w in F[i]['words'] if w and HEB.search(w['w'])]
            ls = lab[i]
            sm = difflib.SequenceMatcher(None, [key(w['w']) for w in ws], [key(g) for g, _ in ls], autojunk=False)
            for a0, b0, size in sm.get_matching_blocks():
                for d in range(size):
                    w, (gw, e) = ws[a0 + d], ls[b0 + d]
                    rows.append(dict(line=i, h=F[i]['h'], gw=gw, by_bold=e, **w))
        json.dump(rows, open(outj, 'w', encoding='utf8'), ensure_ascii=False)
        print(len(rows), 'words', sum(r['by_bold'] for r in rows), 'BY-bold')
    elif cmd == 'apply':
        mp, book, outj = sys.argv[2:5]
        import glob
        fj = outj.replace('.json', '_feats.json')
        cf = f'data/{book}/edition.json'      # per-book override {"spaced_gap": 0.4} (loose typefaces, 300 dpi)
        G = json.load(open(cf, encoding='utf8')).get('spaced_gap') if os.path.exists(cf) else None
        if os.environ.get('EMPH_REUSE') and os.path.exists(fj):       # re-decide from saved measurements
            M, st = decide(json.load(open(fj, encoding='utf8')), G)
            json.dump(M, open(outj, 'w', encoding='utf8'), ensure_ascii=False)
            print(book, len(M), 'lines', st); sys.exit()
        dev = os.environ.get('OCR_DEVICE', 'cpu')
        if dev.startswith('cuda'):
            from gpusafe import cap_vram; cap_vram()
        m, cs = load(mp, dev)
        paths = sorted(glob.glob(f'data/{book}/lines/*.png'))
        F = line_words(m, cs, paths, dev)
        json.dump(F, open(outj.replace('.json', '_feats.json'), 'w', encoding='utf8'), ensure_ascii=False)
        M, st = decide(F, G)
        json.dump(M, open(outj, 'w', encoding='utf8'), ensure_ascii=False)
        print(book, len(M), 'lines', st)
