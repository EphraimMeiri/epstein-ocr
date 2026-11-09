"""Derive printed page numbers for the Ben-Yehuda digital text from a line alignment.

usage: python -P scripts/pagemap.py BOOK BYJSON ALIGNJSON OUTPREFIX [BOOKTEXT_JSON]
writes OUTPREFIX.json  (page breaks as block/offset positions, per-footnote page + printed number)
       OUTPREFIX.md    (readable text with {{page}} markers inline; footnotes per page)
"""
import sys, json, bisect
from collections import defaultdict
import numpy as np
sys.path.insert(0, 'scripts')
import align
from textnorm import FN

def page_numbers(L, pageoff):
    """printed page number for every pdf page; interpolate offsets between detected page numbers"""
    pages = sorted(int(p) for p in L)
    det = {int(k): v for k, v in pageoff.items()}
    ks = sorted(det)
    out = {}
    for p in pages:
        i = bisect.bisect_left(ks, p)
        prev = det[ks[i - 1]] if i > 0 else None
        nxt = det[ks[i]] if i < len(ks) else None
        if p in det: out[p] = p + det[p]
        elif prev is not None and prev == nxt: out[p] = p + prev
        elif prev is not None and nxt is not None:
            out[p] = None          # offset changes here: unnumbered inserted leaf or uncertain
        else:
            out[p] = p + (prev if prev is not None else nxt) if (prev is not None or nxt is not None) else None
    return out

def main(book, byjson, aj, outp, pagesjson=None):
    by = json.load(open(byjson, encoding='utf8'))
    A = json.load(open(aj, encoding='utf8'))
    L = json.load(open(f'data/{book}/lines.json'))
    body, body_fn, foot, foot_fn, order = align.build_streams(by)
    S = {'b': align.Stream('b', body, body_fn), 'f': align.Stream('f', foot, foot_fn)}
    pnum = page_numbers(L, A['pageoff'])
    if pagesjson:      # validated printed numbers from book_text.py (front matter left unnumbered)
        PJ = json.load(open(pagesjson, encoding='utf8'))
        pnum = {int(k): v['page'] for k, v in PJ.items()}
    # page start positions per stream (orig index), from reliably aligned lines
    starts = {'b': {}, 'f': {}}
    for lid, a in A['lines'].items():
        if a['stream'] not in ('b', 'f') or a['err'] > 0.3: continue
        pg = int(lid[1:5]); st = S[a['stream']]
        o = int(st.idx[a['ks']])
        cur = starts[a['stream']].get(pg)
        starts[a['stream']][pg] = o if cur is None else min(cur, o)
    # enforce monotonicity (drop outliers that go backwards)
    for s in starts:
        items = sorted(starts[s].items())
        keep, last = {}, -1
        for i, (pg, o) in enumerate(items):
            nxt = items[i + 1][1] if i + 1 < len(items) else 10**12
            if o >= last and o <= nxt + 5000:
                keep[pg] = o; last = o
        starts[s] = keep
    # body: map orig index -> (block, offset)
    blocks = by['blocks']
    bstart = np.cumsum([0] + [len(b['text']) + 1 for b in blocks])
    def bpos(o):
        i = int(np.searchsorted(bstart, o, side='right') - 1)
        return i, int(o - bstart[i])
    breaks = []
    for pg, o in sorted(starts['b'].items()):
        bi, off = bpos(o)
        # snap to a word start
        t = blocks[bi]['text']
        while off > 0 and not t[off - 1].isspace(): off -= 1
        breaks.append(dict(pdf_page=pg, page=pnum.get(pg), block=bi, offset=off))
    # footnotes: page of each note start (+ continuation)
    fstart = np.cumsum([0] + [len(FN + ' ' + by['footnotes'][f]['text']) + 1 for f in order])
    note_page = {}
    fbreaks = sorted(starts['f'].items())
    fo = [o for _, o in fbreaks]
    for i, f in enumerate(order):
        j = bisect.bisect_right(fo, int(fstart[i])) - 1
        endj = bisect.bisect_right(fo, int(fstart[i + 1]) - 2) - 1
        pg = fbreaks[j][0] if j >= 0 else None
        e = dict(pdf_page=pg, page=pnum.get(pg) if pg is not None else None,
                 printed_number=A['fnnum'].get(f))
        if endj > j:
            e['continues_on'] = [pnum.get(fbreaks[k][0]) for k in range(j + 1, endj + 1)]
        note_page[f] = e
    json.dump(dict(book=book, page_breaks=breaks, footnotes=note_page), open(outp + '.json', 'w', encoding='utf8'), ensure_ascii=False, indent=0)
    # readable markdown
    bk = defaultdict(list)
    for b in breaks: bk[b['block']].append(b)
    out = []
    refs_on_page = defaultdict(list)
    page = None
    for bi, b in enumerate(blocks):
        t = b['text']; pieces = []; last = 0
        marks = sorted(bk.get(bi, []), key=lambda x: x['offset'])
        fnpos = {o: f for o, f in b['fnrefs']}
        cuts = sorted(set([m['offset'] for m in marks] + list(fnpos)))
        mk = {m['offset']: m for m in marks}
        for c in cuts:
            pieces.append(t[last:c]); last = c
            if c in mk:
                page = mk[c]['page'] if mk[c]['page'] is not None else f"pdf{mk[c]['pdf_page']}"
                pieces.append(f'{{{{{page}}}}}')
            if c in fnpos:
                f = fnpos[c]; n = A['fnnum'].get(f)
                pieces.append(f'[^{f}]')
                last = c + 1 if t[c:c + 1] == FN else c
        pieces.append(t[last:])
        txt = ''.join(pieces).replace(FN, '')
        prefix = '#' * int(b['kind'][1]) + ' ' if b['kind'] in ('h1', 'h2', 'h3', 'h4') else ''
        out.append(prefix + txt)
    out.append('\n---\n')
    for f in order:
        e = note_page[f]
        txt = by['footnotes'][f]['text'].replace(FN, '')
        out.append(f"[^{f}]: (עמ' {e['page']}, הערה {e['printed_number']}) {txt}")
    open(outp + '.md', 'w', encoding='utf8').write('\n\n'.join(out))
    nb = sum(1 for b in breaks if b['page'] is not None)
    print(f'{len(breaks)} body page breaks ({nb} with printed page numbers); footnotes with page: {sum(1 for e in note_page.values() if e["page"])}/{len(order)}; with printed number: {sum(1 for e in note_page.values() if e["printed_number"])}')

if __name__ == '__main__':
    main(*sys.argv[1:6])
