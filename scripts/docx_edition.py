"""OCR'd critical edition (text + line-numbered apparatus, e.g. Mekhilta deRashbi 14131) -> .docx

data/BOOK/edition.json (optional) lists pdf pages to mark instead of OCR (handwriting, photos).
usage: python -P scripts/docx_edition.py BOOK HYP.json PAGED.json OUT.docx "TITLE" "NOTE(| = new line)"
Keeps the printed lines (the apparatus cites them by the margin line numbers): each page = page marker +
running head, one paragraph per printed line (margin numbers gray), then the apparatus
in small type. Env DOCX_PAGES=a-b renders pdf pages a..b only.
"""
import sys, os, re, json
import numpy as np
sys.path.insert(0, 'scripts')
from docxw import Doc, Marked
from docx_ocr import columns

APP = re.compile(r'^\s*\d{1,2}[.,]\s')          # apparatus entry "12. word] ..."
LNUM = re.compile(r'^(\d{1,2})\s+(?=\S)')        # margin line number (5, 10, 15 ...)

def split_app(ls):
    """index where the apparatus starts: the largest white gap in the lower 70% of the page, if the
    lines below are set denser (smaller type) or start with 'N.' (len(ls) if none)"""
    if len(ls) < 4: return len(ls)
    gaps = [ls[i]['y0'] - ls[i - 1]['y1'] for i in range(1, len(ls))]
    med = float(np.median(gaps))
    dens = [len(l['text']) / max(1, l['x1'] - l['x0']) for l in ls]
    cands = sorted(range(max(1, int(len(ls) * 0.3)), len(ls)), key=lambda k: -(ls[k]['y0'] - ls[k - 1]['y1']))
    for k in cands[:3]:
        g = ls[k]['y0'] - ls[k - 1]['y1']
        if g <= max(1.8 * med, med + 15): break
        above, below = np.median(dens[:k]), np.median(dens[k:])
        if APP.match(ls[k]['text']) or below > 1.12 * above or g > max(4 * med, 40):
            return k
    return len(ls)

def main(book, hj, pj, out, title, note):
    L = json.load(open(f'data/{book}/lines.json'))
    H = json.load(open(hj, encoding='utf8'))
    P = json.load(open(pj, encoding='utf8'))
    doc = Doc()
    doc.para([('t', title)], style='Title')
    for ln in note.split('|'): doc.para([('t', ln.strip())], style='Note')
    pgs = sorted(L, key=int)
    rng = os.environ.get('DOCX_PAGES')
    if rng:
        a, b = map(int, rng.split('-')); pgs = [p for p in pgs if a <= int(p) <= b]
    cf = f'data/{book}/edition.json'          # pdf pages OCR can't read: {"handwritten": [..], "images": [..]}
    CF = json.load(open(cf, encoding='utf8')) if os.path.exists(cf) else {}
    st = dict(pages=0, app=0, lines=0)
    mk = Marked()                              # emphasis markers (scripts/emph.py) -> run properties
    for pg in pgs:
        info = P[str(int(pg))]; pn = info['page']
        ls = [dict(l, text=H.get(l['id'], '').strip()) for l in L[pg]['lines']]
        ls = [l for l in ls if l['text']]
        head = []
        if ls:                                       # header row: page number + running head
            y = ls[0]['y0']
            top = [l for l in ls[:3] if l['y0'] < y + 25 and len(l['text']) < 30 and not LNUM.match(l['text'])]
            if top and len(ls) > len(top) and ls[len(top)]['y0'] - max(l['y1'] for l in top) > 20:
                head = [l['text'] for l in top if l['text'] != str(pn)]
                ls = ls[len(top):]
        lab = f'[{pn}]' if pn is not None else f'[pdf {int(pg) + 1}]'
        doc.para([('pg', lab)] + ([('t', '  ' + ' '.join(head), {'gray'})] if head else []), style='Heading2')
        st['pages'] += 1
        if int(pg) in CF.get('handwritten', []) or int(pg) in CF.get('images', []):
            what = 'הערות בכתב יד — לא פוענחו, ראה בסריקה' if int(pg) in CF.get('handwritten', []) else 'צילומי כתבי יד — ראה בסריקה'
            doc.para([('t', f'[{what}, עמוד {int(pg) + 1} בקובץ]', {'gray'})], style='TextLine'); continue
        ls = columns(ls)
        if not ls: continue
        z = split_app(ls)
        body, app = ls[:z], ls[z:]
        for l in body:                               # one paragraph per printed line
            m = LNUM.match(l['text'])
            if m:
                doc.para([('t', m.group(1) + ' ', {'gray', 'small'})] + mk(l['text'][m.end():]), style='TextLine')
            else:
                doc.para(mk(l['text']), style='TextLine')
        st['lines'] += len(body)
        if app:
            st['app'] += 1
            s = ''
            for l in app:
                t = l['text']
                s = s + t if s.endswith(('־', '-')) else (s + ' ' + t if s else t)
            doc.para(mk(s), style='Apparatus')
    doc.save(out, title)
    print(out, st)

if __name__ == '__main__':
    main(*sys.argv[1:7])
