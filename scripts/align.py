"""Align per-line OCR hypotheses of a scanned book to its Ben-Yehuda digital text.

usage: python -P scripts/align.py BOOK BYJSON HYPJSON OUTJSON

Produces OUTJSON = {
  "lines": {line_id: {"gt": text, "stream": "b"|"f"|"pn", "ks":..,"ke":.., "err": float, "hyp": ..}},
  "fnnum": {fnid: printed_number},
  "pageoff": int   # printed page number = pdf index + pageoff
}
Ground truth = BY text (label-normalised) for the matched span, with footnote placeholders
replaced by the printed footnote numbers (recovered by per-page sequence voting).
"""
import sys, json, re
from collections import defaultdict, Counter
import numpy as np
from rapidfuzz.distance import Levenshtein as Lev
sys.path.insert(0, 'scripts')
from textnorm import FN, keyed, label_norm, key_char

K = 6
WILD = '#'
MAQAF_BREAK = '־-'
ENUM = re.compile(r'^((?:[א-ת]{1,2}|\d{1,2})[).])\s')
FNCHARS = set('0123456789()*[]{}<>^«»•♦■+!ab')

def build_streams(by):
    blocks = by['blocks']; notes = by['footnotes']
    # footnote order = order of first reference in body (then any leftovers)
    order = []
    seen = set()
    for b in blocks:
        for _, f in b['fnrefs']:
            if f not in seen: seen.add(f); order.append(f)
    for f in notes:
        if f not in seen: seen.add(f); order.append(f)
    # nested refs inside notes refer to notes too; fine.
    body = '\n'.join(b['text'] for b in blocks)
    # map FN occurrences in body to fnids in sequence
    body_fn = [f for b in blocks for _, f in sorted(b['fnrefs'])]
    foot = '\n'.join(FN + ' ' + notes[f]['text'] for f in order)
    foot_fn = []
    for f in order:
        foot_fn.append(f)
        foot_fn += [g for _, g in sorted(notes[f]['fnrefs'])]
    # body offsets where a list item (<li>) starts: BY auto-numbers these, so the printed enumerator is not in its text
    li_starts, o = set(), 0
    for b in blocks:
        if b.get('kind') == 'li':
            li_starts.add(o)
        o += len(b['text']) + 1
    build_streams.li_starts = li_starts
    return body, body_fn, foot, foot_fn, order

class Stream:
    def __init__(self, name, orig, fnids):
        self.name, self.orig = name, orig
        ks, idx = [], []
        self.fn_at = {}          # orig index of FN -> fnid
        fi = 0
        for i, ch in enumerate(orig):
            if ch == FN:
                self.fn_at[i] = fnids[fi]; fi += 1
                for _ in range(3):           # wildcard slot for the printed footnote number
                    ks.append(WILD); idx.append(i)
                continue
            for k in key_char(ch):
                ks.append(k); idx.append(i)
        assert fi == len(fnids), (fi, len(fnids))
        self.key = ''.join(ks); self.idx = np.array(idx + [len(orig)])
        # word boundary before key position t (Hebrew print doesn't hyphenate: lines start/end on word boundaries)
        wb = np.zeros(len(self.key) + 1, bool); wb[0] = wb[-1] = True
        for t in range(1, len(self.key)):
            a_, b_ = self.idx[t - 1], self.idx[t]
            if b_ > a_ and any(c.isspace() for c in orig[a_ + 1:b_ + (0 if self.key[t] != WILD else 0)]):
                wb[t] = True
            elif orig[a_] in MAQAF_BREAK:   # print may break a line right after a maqaf / hyphen
                wb[t] = True
        self.wb = wb
        self.index = defaultdict(list)
        for p in range(len(self.key) - K + 1):
            self.index[self.key[p:p + K]].append(p)
        self.index = {k: v for k, v in self.index.items() if len(v) <= 40}

def semiglobal(q, S):
    """align q fully against a substring of S. returns (dist, s_start, s_end, pairs) where pairs[i] = S index aligned to q[i] (or -1)"""
    m, n = len(q), len(S)
    qa = np.frombuffer(q.encode('utf-32-le'), dtype=np.uint32)
    sa = np.frombuffer(S.encode('utf-32-le'), dtype=np.uint32)
    D = np.zeros((m + 1, n + 1), dtype=np.int32)
    D[:, 0] = np.arange(m + 1)
    wild = sa == ord(WILD)
    hc = np.where(wild, 0, 1).astype(np.int32)          # skipping a wildcard in S is free
    ar = np.concatenate([[0], np.cumsum(hc)]).astype(np.int32)
    fnq = np.array([ch in FNCHARS for ch in q])
    for i in range(1, m + 1):
        c = (sa != qa[i - 1]).astype(np.int32)
        if fnq[i - 1]:
            c[wild] = 0
        tmp = np.empty(n + 1, dtype=np.int32)
        tmp[0] = D[i - 1, 0] + 1
        tmp[1:] = np.minimum(D[i - 1, :-1] + c, D[i - 1, 1:] + 1)
        D[i] = np.minimum.accumulate(tmp - ar) + ar
    j = int(np.argmin(D[m])); dist = int(D[m, j]); end = j
    # traceback
    i = m; pairs = [-1] * m
    while i > 0 and j > 0:
        cc = 0 if (S[j - 1] == q[i - 1] or (S[j - 1] == WILD and fnq[i - 1])) else 1
        if D[i, j] == D[i - 1, j - 1] + cc:
            pairs[i - 1] = j - 1; i -= 1; j -= 1
        elif D[i, j] == D[i - 1, j] + 1:
            i -= 1
        else:
            j -= 1
    start = j
    return dist, start, end, pairs

def place(qk, streams, prior):
    """k-mer diagonal voting. prior: dict stream-> expected key position. returns list of candidates (votes, stream, diag)"""
    votes = Counter()
    for j in range(len(qk) - K + 1):
        km = qk[j:j + K]
        for si, st in enumerate(streams):
            for p in st.index.get(km, ()):
                votes[(si, (p - j) // 16)] += 1
    # merge neighbouring buckets
    cands = []
    for (si, b), v in votes.items():
        tot = v + votes.get((si, b - 1), 0) + votes.get((si, b + 1), 0)
        cands.append((tot, si, b * 16))
    cands.sort(reverse=True)
    return cands

def kdist(q, S):
    """global edit distance with wildcard semantics (wildcards free to skip / match fn chars)"""
    if not S:
        return len(q)
    m, n = len(q), len(S)
    D = np.arange(n + 1, dtype=np.int32)
    sa = np.frombuffer(S.encode('utf-32-le'), dtype=np.uint32)
    wild = sa == ord(WILD)
    hc = np.where(wild, 0, 1).astype(np.int32)
    ar = np.concatenate([[0], np.cumsum(hc)]).astype(np.int32)
    D = ar.copy()
    for i in range(1, m + 1):
        c = (sa != ord(q[i - 1])).astype(np.int32)
        if q[i - 1] in FNCHARS:
            c[wild] = 0
        tmp = np.empty(n + 1, dtype=np.int32)
        tmp[0] = D[0] + 1
        tmp[1:] = np.minimum(D[:-1] + c, D[1:] + 1)
        D = np.minimum.accumulate(tmp - ar) + ar
    return int(D[n])

DIGITS = re.compile(r'(\d{1,3})')

def main(book, byjson, hypjson, outjson):
    by = json.load(open(byjson, encoding='utf8'))
    hyp = json.load(open(hypjson, encoding='utf8'))
    L = json.load(open(f'data/{book}/lines.json'))
    body, body_fn, foot, foot_fn, order = build_streams(by)
    rank = {f: i for i, f in enumerate(order)}
    streams = [Stream('b', body, body_fn), Stream('f', foot, foot_fn)]
    print('streams', len(streams[0].key), len(streams[1].key))
    res = {}
    pages = sorted(L)
    pn_raw = {}
    # ---- pass 1: candidates per line
    info = {}
    for pg in pages:
        lines = L[pg]['lines']
        for li, l in enumerate(lines):
            lid = l['id']; q = hyp.get(lid, '')
            qk, qidx = keyed(q)
            if re.fullmatch(r'\s*\d{1,3}\s*', q or '') and (li <= 1 or li >= len(lines) - 2):
                pn_raw[lid] = int(q)
                continue
            if len(qk) < 8:
                continue
            cands = [c for c in place(qk, streams, None)[:12] if c[0] >= 3]
            info[lid] = dict(pg=int(pg), li=li, q=q, qk=qk, qidx=qidx, cands=cands)

    def evaluate(d, si, qk):
        st = streams[si]
        lo = max(0, d - 30); hi = min(len(st.key), d + len(qk) + 30)
        dist, s_, e_, pairs = semiglobal(qk, st.key[lo:hi])
        return (dist / max(1, len(qk)), si, lo + s_, lo + e_, [p_ + lo if p_ >= 0 else -1 for p_ in pairs])

    best1 = {}
    for lid, it in info.items():
        b = None
        for tot, si, d in it['cands'][:3]:
            r = evaluate(d, si, it['qk'])
            if b is None or r[0] < b[0]: b = r
        if b: best1[lid] = b
    # ---- pass 2: monotone trajectory per stream (median of confident placements per page)
    npg = len(pages)
    traj = np.full((2, npg), np.nan)
    for pi, pg in enumerate(pages):
        for si in (0, 1):
            xs = [best1[l['id']][2] for l in L[pg]['lines'] if l['id'] in best1 and best1[l['id']][1] == si
                  and best1[l['id']][0] < 0.2 and len(info[l['id']]['qk']) >= 15]
            if len(xs) >= (3 if si == 0 else 2):
                traj[si, pi] = np.median(xs)
    for si in (0, 1):
        t = traj[si]
        # reject points that break monotonicity w.r.t. a running median
        ok = ~np.isnan(t)
        idx = np.where(ok)[0]
        vals = t[idx]
        med = np.array([np.median(vals[max(0, i - 4):i + 5]) for i in range(len(vals))])
        good = np.abs(vals - med) < (6000 if si == 0 else 3000)
        idx, vals = idx[good], vals[good]
        vals = np.maximum.accumulate(vals)
        traj[si] = np.interp(np.arange(npg), idx, vals) if len(idx) else 0
    # ---- pass 3: final placement constrained to trajectory
    allplaced = []
    order_pos = {}          # line id -> global reading index
    blockers = set()        # global indices of unplaced lines that are substantial
    gi = 0
    for pi, pg in enumerate(pages):
        for li, l in enumerate(L[pg]['lines']):
            lid = l['id']; order_pos[lid] = gi; gi += 1
            if lid in pn_raw:
                res[lid] = dict(stream='pn', num=pn_raw[lid], hyp=hyp.get(lid, ''))
                continue
            if lid not in info:
                if len(keyed(hyp.get(lid, ''))[0]) >= 4: blockers.add(order_pos[lid])
                continue
            it = info[lid]
            win = lambda si, d: (-5000 if si == 0 else -2500) <= d - traj[si, pi] <= (9000 if si == 0 else 4500)
            b = best1.get(lid)
            if b is None or not win(b[1], b[2]):
                b = None
                for tot, si, d in it['cands']:
                    if win(si, d):
                        r = evaluate(d, si, it['qk'])
                        if b is None or r[0] < b[0]: b = r
            if b is None or b[0] > 0.4:
                blockers.add(order_pos[lid])
                continue
            err, si, ks, ke, pairs = b
            allplaced.append(dict(li=li, lid=lid, pg=pg, si=si, ks=ks, ke=ke, err=err, q=it['q'], qk=it['qk'], qidx=it['qidx'], pairs=pairs, gi=order_pos[lid]))
    stream_at = {p['gi']: p['si'] for p in allplaced}
    placed_g = sorted(stream_at)
    import bisect
    def blocks(x, si):
        i = bisect.bisect_left(placed_g, x)
        prev_s = stream_at[placed_g[i - 1]] if i > 0 else None
        next_s = stream_at[placed_g[i]] if i < len(placed_g) else None
        return prev_s == si and next_s == si
    blk = {}
    for si in (0, 1):
        arr = np.zeros(gi + 1, dtype=np.int32)
        for x in blockers:
            if blocks(x, si): arr[x + 1] = 1
        blk[si] = np.cumsum(arr)
    # ---- boundary repair between consecutive lines of the same stream (book-wide reading order)
    for si in (0, 1):
        st = streams[si]
        ps = sorted([p for p in allplaced if p['si'] == si], key=lambda p: p['gi'])
        for a, b in zip(ps, ps[1:]):
            if blk[si][b['gi']] - blk[si][a['gi'] + 1] > 0:
                continue
            gap = b['ks'] - a['ke']
            if gap == 0 or not (-12 <= gap <= 12):
                continue
            lo, hi = min(a['ke'], b['ks']), max(a['ke'], b['ks'])
            lo = max(lo, a['ks'] + 1); hi = min(hi, b['ke'] - 1)
            bestt = None
            ts = [t for t in range(lo, hi + 1) if st.wb[t]] or list(range(lo, hi + 1))
            for t in ts:
                c = kdist(a['qk'], st.key[a['ks']:t]) + kdist(b['qk'], st.key[t:b['ke']])
                if bestt is None or c <= bestt[0]: bestt = (c, t)
            if not bestt:
                continue
            t = bestt[1]
            # never split a wildcard run; a note-start number belongs to the following line
            while 0 < t < len(st.key) and st.key[t] == WILD and st.key[t - 1] == WILD: t -= 1
            if 0 < t <= len(st.key) and st.key[t - 1] == WILD:
                o = int(st.idx[t - 1])
                if o > 0 and st.orig[o - 1] == chr(10):
                    while t > 0 and st.key[t - 1] == WILD: t -= 1
            if t > 0 and t < len(st.key) and st.key[t] == WILD:
                o = int(st.idx[t])
                if not (o > 0 and st.orig[o - 1] == chr(10)):
                    while t < len(st.key) and st.key[t] == WILD: t += 1
            if not (a['ks'] < t < b['ke']):
                continue
            a['ke'] = t; b['ks'] = t
            for x in (a, b):
                x['err'] = kdist(x['qk'], st.key[x['ks']:x['ke']]) / max(1, len(x['qk']))
                _, s0, _, pr = semiglobal(x['qk'], st.key[x['ks']:x['ke']])
                x['pairs'] = [q_ + x['ks'] if q_ >= 0 else -1 for q_ in pr]
    # gap filling: a single unplaced line (typically a short paragraph-final line, too short for k-mer
    # placement) sandwiched between two consecutive placed lines of one stream gets the gap text
    gid2lid = {order_pos[l]: l for l in order_pos}
    placed_gis = {p['gi'] for p in allplaced}
    nfill = 0
    for si in (0, 1):
        st = streams[si]
        ps = sorted([p for p in allplaced if p['si'] == si], key=lambda p: p['gi'])
        for a, b in zip(ps, ps[1:]):
            if b['gi'] - a['gi'] < 2 or b['ks'] <= a['ke']:
                continue
            between = [g for g in range(a['gi'] + 1, b['gi']) if g not in placed_gis and gid2lid[g] not in pn_raw]
            if len(between) != 1 or b['ks'] - a['ke'] > 80:
                continue
            lid = gid2lid[between[0]]
            q = hyp.get(lid, '')
            qk, qidx = keyed(q)
            gap = st.key[a['ke']:b['ks']]
            if not qk or not gap.replace(WILD, ''):
                continue
            err = kdist(qk, gap) / max(len(qk), len(gap.replace(WILD, '')))
            if err > 0.3:
                continue
            _, s0, _, pr = semiglobal(qk, gap) if len(gap) >= 1 else (0, 0, 0, [-1] * len(qk))
            pg_ = lid[1:5]
            allplaced.append(dict(li=int(lid[6:]), lid=lid, pg=pg_, si=si, ks=a['ke'], ke=b['ks'], err=err, q=q, qk=qk,
                                  qidx=qidx, pairs=[x + a['ke'] if x >= 0 else -1 for x in pr], gi=between[0]))
            placed_gis.add(between[0]); nfill += 1
    print('gap-filled lines:', nfill)
    # snap remaining starts/ends outward to word boundaries (max 8 key chars)
    for p in allplaced:
        st = streams[p['si']]
        for _ in range(8):
            if st.wb[p['ks']]: break
            p['ks'] -= 1
        for _ in range(8):
            if st.wb[p['ke']]: break
            p['ke'] += 1
        # a note-start number in front of the first word belongs to this line
        while p['ks'] > 0 and st.key[p['ks'] - 1] == WILD and st.orig[int(st.idx[p['ks'] - 1]) - 1] == chr(10):
            p['ks'] -= 1
    by_page = defaultdict(list)
    for p in allplaced: by_page[p['pg']].append(p)
    for pg in pages:
        placed = by_page[pg]
        for p in placed:
            st = streams[p['si']]
            os_ = int(st.idx[p['ks']]); oe = int(st.idx[p['ke'] - 1]) + 1 if p['ke'] > p['ks'] else os_
            # include FN marks / combining marks that directly follow; FN that directly precede only at a note start
            while oe < len(st.orig) and (st.orig[oe] == FN or (st.orig[oe] in ' ' and oe + 1 < len(st.orig) and st.orig[oe + 1] == FN)):
                oe += 1
            while oe < len(st.orig) and (0x0591 <= ord(st.orig[oe]) <= 0x05C7 and st.orig[oe] != '־'):
                oe += 1
            # a footnote line that starts a note: include the leading FN placeholder
            if p['si'] == 1 and os_ >= 2 and st.orig[os_ - 1] == ' ' and st.orig[os_ - 2] == FN:
                os_ -= 2
            # FN digits observed in hypothesis at each FN position
            fnobs = []
            for o in range(os_, oe):
                if st.orig[o] == FN:
                    k0 = int(np.searchsorted(st.idx, o)); kps = set(range(k0, k0 + 3))
                    qis = [qi for qi, sp in enumerate(p['pairs']) if sp in kps]
                    if qis:
                        frag = p['q'][p['qidx'][min(qis)]:p['qidx'][max(qis)] + 1]
                    elif p['si'] == 1 and o == os_:
                        frag = p['q'][:6]
                    else:
                        frag = ''
                    m = DIGITS.search(frag)
                    fnobs.append((st.fn_at[o], int(m.group(1)) if m else None))
            res[p['lid']] = dict(stream=st.name, ks=p['ks'], ke=p['ke'], os=os_, oe=oe, err=round(p['err'], 3), hyp=p['q'], fnobs=fnobs, page=int(pg))
    # ---- footnote numbering: per page, offset = printed - rank (majority)
    page_fn = defaultdict(list)
    for lid, r in res.items():
        for f, n in r.get('fnobs', []):
            page_fn[r['page']].append((f, n))
    fnnum = {}
    for pg, obs in page_fn.items():
        offs = Counter(n - rank[f] for f, n in obs if n is not None)
        if not offs:
            continue
        off, c = offs.most_common(1)[0]
        if c < 2 and len(obs) > 2:
            continue
        for f, _ in obs:
            fnnum.setdefault(f, rank[f] + off)
    # printed page numbers: keep a detected number if it agrees with a neighbour's (num - pdfindex) offset
    offs = {int(l[1:5]): n - int(l[1:5]) for l, n in pn_raw.items()}
    pg_sorted = sorted(offs)
    good_off = {}
    for i, p_ in enumerate(pg_sorted):
        nb = [offs[q] for q in pg_sorted[max(0, i - 2):i + 3] if q != p_]
        if offs[p_] in nb: good_off[p_] = offs[p_]
    pageoff = good_off
    # ---- build GT text
    out = {}
    for lid, r in res.items():
        if r['stream'] == 'pn':
            pg = int(lid[1:5])
            if pg in pageoff:
                out[lid] = dict(gt=str(r['num']), stream='pn', err=0.0, hyp=r['hyp'])
            continue
        st = streams[0] if r['stream'] == 'b' else streams[1]
        seg = st.orig[r['os']:r['oe']]
        ok = True
        parts = []
        for i, ch in enumerate(seg):
            o = r['os'] + i
            if ch == FN:
                f = st.fn_at[o]
                if f not in fnnum:
                    ok = False; parts.append('#')
                else:
                    parts.append(f'{fnnum[f]})')
            else:
                parts.append(ch)
        gt = label_norm(''.join(parts).replace('\n', ' '))
        if r['stream'] == 'b' and r['os'] in build_streams.li_starts:
            m = ENUM.match(label_norm(r['hyp']))
            if m and not gt.startswith(m.group(1)):
                gt = m.group(1) + ' ' + gt
        r2 = dict(gt=gt, stream=r['stream'], err=r['err'], hyp=r['hyp'], ks=r['ks'], ke=r['ke'], page=r['page'], fnok=ok)
        out[lid] = r2
    json.dump(dict(lines=out, fnnum=fnnum, pageoff=pageoff), open(outjson, 'w', encoding='utf8'), ensure_ascii=False)
    n = len(sum((v['lines'] for v in L.values()), []))
    e = np.array([v['err'] for v in out.values() if v['stream'] != 'pn'])
    print(f'{book}: {len(out)}/{n} lines aligned; page numbers ok on {len(pageoff)} pages, offsets {sorted(Counter(pageoff.values()).items())}; fn numbered {len(fnnum)}/{len(order)}')
    print('err quantiles', np.quantile(e, [.1, .25, .5, .75, .9]).round(3), ' <0.1:', (e < .1).sum(), ' <0.2:', (e < .2).sum())

if __name__ == '__main__':
    main(*sys.argv[1:5])
