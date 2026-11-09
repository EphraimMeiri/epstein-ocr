"""CER/WER of hypothesis files against ground-truth lines.

usage: python -P scripts/evaluate.py SPLITFILE name1=hyp1.json [name2=hyp2.json ...]
GT is read from <image>.gt.txt next to each listed image. Hyps are {line_id: text}.
Reports: CER (label-normalised), CER ignoring bracket direction and quote style,
WER, and CER restricted to body vs footnote (by line height heuristic not needed: uses GT stream if given).
"""
import sys, json, os, re
sys.path.insert(0, 'scripts')
from textnorm import label_norm
from rapidfuzz.distance import Levenshtein as Lev

def relaxed(s):
    s = re.sub(r'[()\[\]{}<>]', '(', s)
    s = re.sub(r'["\']', "'", s)
    return s

def score(pairs):
    ce = cl = we = wl = re_ = 0
    for g, h in pairs:
        ce += Lev.distance(g, h); cl += len(g)
        re_ += Lev.distance(relaxed(g), relaxed(h))
        gw, hw = g.split(), h.split()
        we += Lev.distance(gw, hw); wl += len(gw)
    return dict(CER=100 * ce / cl, CER_relaxed=100 * re_ / cl, WER=100 * we / wl, chars=cl, lines=len(pairs))

def main():
    split = sys.argv[1]
    imgs = [l.strip() for l in open(split) if l.strip()]
    gts = {}
    for p in imgs:
        lid = os.path.splitext(os.path.basename(p))[0]
        gts[lid] = label_norm(open(p[:-4] + '.gt.txt', encoding='utf8').read())
    rows = []
    for arg in sys.argv[2:]:
        name, fn = arg.split('=', 1)
        H = json.load(open(fn, encoding='utf8'))
        pairs = [(g, label_norm(H.get(l, ''))) for l, g in gts.items()]
        missing = sum(1 for l in gts if l not in H)
        r = score(pairs); r['name'] = name; r['missing'] = missing
        rows.append(r)
    print(f"{'model':28s} {'CER%':>7s} {'CER-rel%':>9s} {'WER%':>7s} {'lines':>6s} {'chars':>8s} miss")
    for r in rows:
        print(f"{r['name']:28s} {r['CER']:7.2f} {r['CER_relaxed']:9.2f} {r['WER']:7.2f} {r['lines']:6d} {r['chars']:8d} {r['missing']}")
    return rows

if __name__ == '__main__':
    main()
