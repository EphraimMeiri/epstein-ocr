"""Carry letter-spacing detected on the scan (scripts/emph.py) over to a digital text (BY / Sefaria blocks JSON).

usage: python -P scripts/emph_by.py BYJSON ALIGNJSON MARKED_HYP.json OUT.json
ALIGNJSON: align.py output for the same book (lines with stream b/f and key offsets ks/ke)
OUT.json: {"blocks": {block_index: [[start, end], ...]}, "footnotes": {fnid: [[start, end], ...]}}
  = character ranges of the digital text that are letter-spaced in print. docx_by.py (env DOCX_SPACED)
  prints them letter-spaced; the digital text's other bold stays bold.
"""
import sys, os, json, re, difflib
from collections import defaultdict
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from align import build_streams, Stream
from textnorm import FN

HEB = re.compile(r'[א-ת]')
SP0, SP1 = '', ''
key = lambda w: ''.join(HEB.findall(w))

def spaced_words(t):
    """marked OCR line -> [(word key, is_spaced)]"""
    out, sp = [], False
    for w in t.split(' '):
        s = sp or SP0 in w
        if SP0 in w: sp = True
        if SP1 in w: sp = False
        k = key(w)
        if k: out.append((k, s))
    return out

def main(byj, alj, hypj, outj):
    by = json.load(open(byj, encoding='utf8'))
    body, body_fn, foot, foot_fn, order = build_streams(by)
    S = {'b': Stream('b', body, body_fn), 'f': Stream('f', foot, foot_fn)}
    mask = {'b': np.zeros(len(body) + 1, bool), 'f': np.zeros(len(foot) + 1, bool)}
    A = json.load(open(alj, encoding='utf8'))['lines']
    M = json.load(open(hypj, encoding='utf8'))
    n_lines = n_sp = 0
    for lid, v in A.items():
        st = v.get('stream')
        if st not in S or 'ks' not in v or v.get('err', 1) > 0.15 or lid not in M: continue
        if SP0 not in M[lid]: continue
        s = S[st]
        a, b = int(s.idx[v['ks']]), int(s.idx[min(v['ke'], len(s.idx) - 1)])
        txt = s.orig[a:b]
        dw = [(m.start(), m.end(), key(m.group())) for m in re.finditer(r'\S+', txt)]
        dw = [x for x in dw if x[2]]
        ow = spaced_words(M[lid])
        sm = difflib.SequenceMatcher(None, [k for k, _ in ow], [x[2] for x in dw], autojunk=False)
        n_lines += 1
        for a0, b0, size in sm.get_matching_blocks():
            for d in range(size):
                if ow[a0 + d][1]:
                    s0, e0, _ = dw[b0 + d]
                    w = txt[s0:e0]
                    # trim punctuation/brackets around the word, keep inner quotes (מ"ד)
                    ls = len(w) - len(w.lstrip('([{"\'„“'))
                    rs = len(w) - len(w.rstrip(')]}.,:;!?"\'' + FN))
                    mask[st][a + s0 + ls:a + e0 - rs] = True; n_sp += 1
    for k, m in mask.items():                 # one run across the spaces between spaced words, and across
        orig = S[k].orig                      # a short abbreviation inside a spaced phrase (ר' in ר' מאיר)
        idx = np.flatnonzero(m)
        for a, b in zip(idx, idx[1:]):
            gap = orig[a + 1:b]
            if 1 < b - a <= 5 and chr(10) not in gap and FN not in gap and (gap.isspace() or len(gap.split()) == 1):
                m[a + 1:b] = True
    out = {'blocks': {}, 'footnotes': {}}
    def spans(m, o, n):
        r, i = [], 0
        seg = m[o:o + n]
        while i < n:
            if seg[i]:
                j = i
                while j < n and seg[j]: j += 1
                r.append([i, j]); i = j
            else: i += 1
        return r
    o = 0
    for bi, bl in enumerate(by['blocks']):
        r = spans(mask['b'], o, len(bl['text']))
        if r: out['blocks'][str(bi)] = r
        o += len(bl['text']) + 1
    o = 0
    for f in order:
        o += 2
        n = len(by['footnotes'][f]['text'])
        r = spans(mask['f'], o, n)
        if r: out['footnotes'][f] = r
        o += n + 1
    json.dump(out, open(outj, 'w', encoding='utf8'), ensure_ascii=False)
    print(outj, n_lines, 'lines with spacing,', n_sp, 'spaced words;', len(out['blocks']), 'blocks,', len(out['footnotes']), 'notes')

if __name__ == '__main__':
    main(*sys.argv[1:5])
