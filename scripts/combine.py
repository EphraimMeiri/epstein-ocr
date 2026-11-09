"""Combine two strong line hypotheses (A = primary, B = secondary) using a third, weaker engine (T) as
tie-breaker: at every span where A and B disagree, keep the variant that brings the line closer to T.
usage: python -P scripts/combine.py A.json B.json T.json OUT.json"""
import sys, json
from rapidfuzz.distance import Levenshtein as Lev

def combine(a, b, t):
    if a == b or not t:
        return a
    ops = [op for op in Lev.opcodes(a, b) if op[0] != 'equal']
    out = a
    # apply B's variant span by span (right to left so indices stay valid) when it agrees better with T
    for tag, i1, i2, j1, j2 in reversed(ops):
        cand = out[:i1] + b[j1:j2] + out[i2:]
        if Lev.distance(cand, t) < Lev.distance(out, t):
            out = cand
    return out

if __name__ == '__main__':
    A, B, T = (json.load(open(f, encoding='utf8')) for f in sys.argv[1:4])
    res = {k: combine(A[k], B.get(k, A[k]), T.get(k, '')) for k in A}
    json.dump(res, open(sys.argv[4], 'w', encoding='utf8'), ensure_ascii=False)
    print(len(res), 'lines,', sum(res[k] != A[k] for k in res), 'changed vs A')
