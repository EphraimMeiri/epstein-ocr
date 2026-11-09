"""share of OCR'd Hebrew words missing from a lexicon built from digital texts (proxy for OCR error)"""
import json, re, sys, collections, glob
W = re.compile(r'[א-ת]{2,}')
lex = collections.Counter()
for f in ['data/by_37790.json', 'data/sef_amoraim.json', 'data/by_41022.json']:
    d = json.load(open(f, encoding='utf8'))
    for b in d['blocks']: lex.update(W.findall(b['text']))
    for n in d['footnotes'].values(): lex.update(W.findall(n['text']))
for f in glob.glob('raw/tk/*.txt'):
    lex.update(W.findall(open(f, encoding='utf8').read()))
print('lexicon', len(lex), 'types', sum(lex.values()), 'tokens', file=sys.stderr)
for book in sys.argv[1:]:
    H = json.load(open(f'data/{book}/hyp_ctc_v0.json', encoding='utf8'))
    toks = [w for t in H.values() for w in W.findall(t)]
    oov = sum(1 for w in toks if w not in lex)
    print(f'{book}: {len(toks)} words, OOV {100*oov/len(toks):.1f}%')
