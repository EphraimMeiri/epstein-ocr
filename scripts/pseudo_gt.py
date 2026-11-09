"""Pseudo ground truth for fine-tuning on a new typeface, with no digital text of the book.

usage: python -P scripts/pseudo_gt.py OUT_PREFIX EXCLUDE_PAGES BOOK [BOOK ...]
  EXCLUDE_PAGES: "book:p,p,...;book:p,..." pdf pages kept out (hand-checked test lines)
A line is taken when our OCR and the PDF's own text layer (an independent OCR engine) agree:
  * same Hebrew letters, text-layer digits a subsequence of ours (spaces, punctuation and the text layer's junk ignored) -> our text;
  * or the Hebrew letters differ by <= 3 substitutions and every disagreement is settled by a lexicon
    (built from digital texts + our OCR of the Epstein books): the reading that makes a known word wins;
    disagreements the lexicon can't settle fall back on a per-book letter-pair prior learned from the
    settled ones (e.g. our ח vs the text layer's ה: text layer right in >=90% of >=8 cases);
    a line with any unsettled disagreement is dropped.
Writes LINE.gt.txt next to each line image and OUT_PREFIX_{train,val}.txt manifests (val = every 20th page).
"""
import sys, re, json, glob, collections
from rapidfuzz.distance import Levenshtein as L

HEB = re.compile(r'[א-ת]')
WRD = re.compile(r'[א-ת]+')
MAXSUB = int(__import__('os').environ.get('PSEUDO_MAXSUB', '3'))
FINAL = str.maketrans('ךםןףץ', 'כמנפצ')

def lexicon():
    lex = collections.Counter()
    for f in ['data/by_37790.json', 'data/sef_amoraim.json', 'data/by_41022.json']:
        d = json.load(open(f, encoding='utf8'))
        for b in d['blocks']: lex.update(WRD.findall(b['text']))
        for n in d['footnotes'].values(): lex.update(WRD.findall(n['text']))
    for f in glob.glob('raw/tk/*.txt'):
        lex.update(WRD.findall(open(f, encoding='utf8').read()))
    ocr = collections.Counter()
    for b in ['33109', '33110', '40975']:                 # ~0.3-0.6% CER: frequent words only
        for t in json.load(open(f'data/{b}/hyp_ctc_v0.json', encoding='utf8')).values():
            ocr.update(WRD.findall(t))
    for w, c in ocr.items():
        if c >= 3: lex[w] += c
    return lex

def main(outp, excl, *books):
    ex = collections.defaultdict(set)
    for part in filter(None, excl.split(';')):
        b, ps = part.split(':'); ex[b] = {int(p) for p in ps.split(',')}
    lex = lexicon()
    known = lambda w: w in lex
    tr, va, st = [], [], collections.Counter()
    for book in books:
        H = json.load(open(f'data/{book}/hyp_ctc_v0.json', encoding='utf8'))
        T = json.load(open(f'data/{book}/hyp_textlayer.json', encoding='utf8'))
        # pass 1: per letter pair (ours, text layer), who the lexicon sides with -> prior for pass 2
        pair = collections.defaultdict(lambda: [0, 0])          # [ours right, text layer right]
        def decide(lid, h, prior, rec):
            t = T.get(lid, '')
            if len(HEB.findall(h)) < 8: return 'short', None
            dh, dt = re.sub(r'\D', '', h), re.sub(r'\D', '', t)
            it = iter(dh)                      # the text layer drops superscript note numbers: its digits
            if not all(c in it for c in dt):   # must be a subsequence of ours
                return 'digits', None
            pos = [m.start() for m in HEB.finditer(h)]
            a = ''.join(h[p] for p in pos); b = ''.join(HEB.findall(t))
            if a == b: return 'agree', h
            ops = L.editops(a, b)
            if len(ops) > MAXSUB or any(o.tag != 'replace' for o in ops): return 'differ', None
            s = list(h); ok = True; used_prior = False
            for o in ops:
                p = pos[o.src_pos]; c_tl = b[o.dest_pos]
                i, j = p, p
                while i > 0 and HEB.match(h[i - 1]): i -= 1
                while j < len(h) and HEB.match(h[j]): j += 1
                w_ours = h[i:j]; w_tl = h[i:p] + c_tl + h[p + 1:j]
                if w_ours.translate(FINAL) == w_tl.translate(FINAL) and p == j - 1:
                    continue                                  # final-form quibble: keep ours
                ko, kt = known(w_ours), known(w_tl)
                if kt and not ko:
                    s[p] = c_tl
                    if rec: pair[(h[p], c_tl)][1] += 1
                elif ko and not kt:
                    if rec: pair[(h[p], c_tl)][0] += 1
                elif prior is not None and (h[p], c_tl) in prior:
                    used_prior = True
                    if prior[(h[p], c_tl)] == 'tl': s[p] = c_tl
                else:
                    ok = False
            if not ok: return 'unsettled', None
            lab = ''.join(s)
            return ('prior' if used_prior else 'settled' if lab != h else 'kept_ours'), lab
        for lid, h in H.items(): decide(lid, h.strip(), None, True)
        prior = {}
        for k, (o, t) in pair.items():                       # a side must win >= 90% of >= 8 cases
            if o + t >= 8 and t >= 0.9 * (o + t): prior[k] = 'tl'
            elif o + t >= 8 and o >= 0.9 * (o + t): prior[k] = 'ours'
        print(book, 'pair priors:', {f'{a}->{b}': (v, pair[(a, b)]) for (a, b), v in sorted(prior.items(), key=lambda kv: -sum(pair[kv[0]]))[:14]})
        for lid, h in H.items():
            pg = int(lid[1:5])
            if pg in ex[book]: continue
            why, label = decide(lid, h.strip(), prior, False)
            st[why] += 1
            if label is None: continue
            img = f'data/{book}/lines/{lid}.png'
            open(img[:-4] + '.gt.txt', 'w', encoding='utf8').write(label)
            (va if pg % 20 == 7 else tr).append(img)
    open(outp + '_train.txt', 'w').write('\n'.join(tr) + '\n')
    open(outp + '_val.txt', 'w').write('\n'.join(va) + '\n')
    print(dict(st), 'train', len(tr), 'val', len(va))

if __name__ == '__main__':
    main(*sys.argv[1:])
