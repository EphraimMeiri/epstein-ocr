"""Remove what is not the book's text from an OCR hypothesis: the scan's library stamps, the hebrewbooks
watermark, and garbage our model reads off pictures and ornaments.

usage: python -P scripts/clean_hyp.py HYP.json OUT.json [--list]
A line is dropped when
* it is the hebrewbooks.org watermark ("הועתק והוכנס לאינטרנט", "www.hebrewbooks.org", "ע"י חיים תשס"ט")
  or the library stamp ("אהל יוסף יצחק ליובאוויטש"), or
* its garbage words (Arabic/Cyrillic letters, | = < > / \\, or Hebrew/Latin/Greek letters mixed in one word)
  are at least as many as its Hebrew words, or
* it has no Hebrew letter, no real Latin/Greek word, no 4-letter run, and isn't a number / roman numeral.
Dropped lines become "" (the builders skip empty lines). --list prints them.
"""
import sys, re, json

HEB = re.compile(r'[א-ת]')
LAT = re.compile(r'[A-Za-zÀ-ɏ]')
GRK = re.compile(r'[Ͱ-Ͽἀ-῿]')
ODD = re.compile(r'[؀-ۿЀ-ӿ|=<>/\\]')
MK = re.compile('[-]')
WATERMARK = re.compile(r'hebrew\s*books|hebre.books|לאינטרנט|חיים תשס|אהל\s*יוסף\s*יצחק|ליובאוו', re.I)   # + the Lubavitch library stamp
NUMERIC = re.compile(r'[\dIVXLC\s.,:;\-–—()\[\]*"\']*')
REALLAT = re.compile(r'\b[A-Za-zÀ-ɏ][a-zÀ-ɏ]{2,}\b')

REALGRK = re.compile(r'[Ͱ-Ͽἀ-῿]{3,}')

def junk_tok(w):
    """a word with letters that can't be a word: Arabic/Cyrillic, stray symbols, scripts mixed"""
    w = re.sub(r'(?<=\d)/(?=\d)', '', MK.sub('', w))
    return bool(re.search(r'\w', w)) and (bool(ODD.search(w)) or sum(bool(x.search(w)) for x in (HEB, LAT, GRK)) >= 2)

def heb_word(w):
    w = MK.sub('', w)
    h = len(HEB.findall(w))
    return h >= 2 and h >= 0.7 * len(re.findall(r'\w', w))

def why(t):
    t0 = MK.sub('', t).strip()
    if not t0: return None
    toks = t0.split()
    if len(toks) <= 5 and WATERMARK.search(t0): return 'watermark'
    j = sum(junk_tok(w) for w in toks); hw = sum(heb_word(w) for w in toks)
    sym = sum(1 for w in toks if ODD.search(w) and not re.search(r'\w', w))
    real = REALLAT.search(t0) or REALGRK.search(t0)
    odd = any(ODD.search(re.sub(r'(?<=\d)/(?=\d)', '', w)) for w in toks)
    hebjunk = any(junk_tok(w) and HEB.search(w) for w in toks)
    nfor = len(LAT.findall(t0)) + len(GRK.findall(t0))      # a long Latin/Greek passage is text (foreign.py re-reads it)
    if hw == 0 and not real and nfor < 20 and (hebjunk or (odd and len(HEB.findall(t0)) <= 2)): return 'garbage'
    if j >= 2 and j >= hw and hw <= 1 and nfor < 20 and not re.search(r'[A-Za-z]{4,}', t0): return 'garbage'
    if not HEB.search(t0) and not real and not NUMERIC.fullmatch(t0) and not re.search(r'[^\W\d_]{4,}', t0): return 'no-words'
    lt = [w for w in toks if re.search(r'[^\W\d_]', w)]
    if not HEB.search(t0) and lt and all(junk_tok(w) for w in lt) and sum(len(re.findall(r'[^\W\d_]', w)) for w in lt) <= 6:
        return 'garbage'                   # a short scrap read in mixed scripts (γγAI)
    return None

def main(hj, outj, *flags):
    H = json.load(open(hj, encoding='utf8'))
    out, n = {}, {}
    for k, t in H.items():
        w = why(t)
        if w:
            n[w] = n.get(w, 0) + 1
            if '--list' in flags: print(k, w, repr(t[:90]))
        out[k] = '' if w else t
    json.dump(out, open(outj, 'w', encoding='utf8'), ensure_ascii=False)
    print(outj, 'dropped', n)

if __name__ == '__main__':
    main(*sys.argv[1:])
