"""Ben-Yehuda text -> .docx with real footnotes (printed note numbers) and printed page markers.

usage: python -P scripts/docx_by.py BYJSON PAGEDJSON OUT.docx "TITLE" "SOURCE NOTE" [SPLICE.json]
SPLICE.json (optional): {"before_block": i, "book": .., "hyp": .., "pages": .., "pdf": [a, b],
  "drop_breaks_pdf": [a, b], "extra_breaks": [{"block": i, "offset": 0, "page": n}]}
  inserts the OCR'd pdf pages a..b (docx_ocr.add_book) before block i — for sections missing from the
  digital text — and drops page breaks the aligner placed from those pages.
env DOCX_SPACED=emph_by.py output: print those ranges letter-spaced (the rest of the text's bold stays bold).
PAGEDJSON: output of pagemap.py (page_breaks [{block, offset, page}], footnotes {fnid: {printed_number}})
"""
import sys, json, os
from collections import defaultdict
sys.path.insert(0, 'scripts')
from docxw import Doc
from textnorm import FN

def runs_for(text, emph, fnrefs, breaks, doc, fntext, marks, spaced=()):
    """split a block into runs at emphasis spans, footnote refs and page breaks.
    spaced: char ranges letter-spaced in print (emph_by.py) -> 'spaced'; the text's other bold stays bold"""
    cuts = defaultdict(list)                     # offset -> events
    for off, fid in fnrefs: cuts[off].append(('fn', fid))
    for off, pg in breaks: cuts[off].append(('pg', pg))
    bold = [False] * (len(text) + 1)
    for a, b in emph:
        for i in range(a, min(b, len(text))): bold[i] = 'b'
    for a, b in spaced:
        for i in range(a, min(b, len(text))): bold[i] = 'spaced'
    runs, cur, curb = [], '', False
    def flush():
        nonlocal cur
        if cur: runs.append(('t', cur, {curb} if curb else set()))
        cur = ''
    for i in range(len(text) + 1):
        for ev in sorted(cuts.get(i, []), key=lambda e: e[0] != 'pg'):   # page marker before a note ref
            flush()
            if ev[0] == 'pg':
                runs.append(('pg', f'[{ev[1]}]'))
            else:
                fid = ev[1]
                idx = doc.footnote(marks.get(fid, '?'), fntext(fid))
                runs.append(('fn', idx, marks.get(fid, '?')))
        if i == len(text): break
        ch = text[i]
        if ch == FN: continue
        if bold[i] != curb: flush(); curb = bold[i]
        cur += ch
    flush()
    return runs

def main(byj, pj, out, title, note, splice=None):
    by = json.load(open(byj, encoding='utf8'))
    P = json.load(open(pj, encoding='utf8'))
    SP = json.load(open(splice, encoding='utf8')) if splice else None
    brk = defaultdict(list)
    for b in P['page_breaks']:
        if SP and SP['drop_breaks_pdf'][0] <= b['pdf_page'] <= SP['drop_breaks_pdf'][1]: continue
        if b.get('page') is not None: brk[b['block']].append((b['offset'], b['page']))
    for b in (SP or {}).get('extra_breaks', []):
        brk[b['block']].append((b['offset'], b['page']))
    marks = {}
    for fid, v in P['footnotes'].items():
        marks[fid] = str(v['printed_number']) if v.get('printed_number') is not None else '*'
    doc = Doc()
    SPC = json.load(open(os.environ['DOCX_SPACED'], encoding='utf8')) if os.environ.get('DOCX_SPACED') else {'blocks': {}, 'footnotes': {}}
    def fntext(fid):
        f = by['footnotes'].get(fid, {'text': '', 'emph': []})
        return runs_for(f['text'], f.get('emph', []), [], [], doc, None, marks, SPC['footnotes'].get(fid, []))
    doc.para([('t', title)], style='Title')
    for ln in note.split('|'):
        doc.para([('t', ln.strip())], style='Note')
    nfn = 0
    lim = int(os.environ.get('DOCX_LIMIT', '0')) or len(by['blocks'])     # sample renders
    for bi, b in enumerate(by['blocks'][:lim]):
        if SP and bi == SP['before_block']:
            import docx_ocr
            st = dict(pages=0, notes=0, linked=0, unlinked=0, cont=0)
            docx_ocr.add_book(doc, st, SP['book'], SP['hyp'], SP['pages'], tuple(SP['pdf']))
            print('spliced OCR', st)
        if SP and bi in SP.get('skip_blocks', []): continue
        fr = b.get('fnrefs', [])
        nfn += len(fr)
        runs = runs_for(b['text'], b.get('emph', []), fr, brk.get(bi, []), doc, fntext, marks, SPC['blocks'].get(str(bi), []))
        k = b.get('kind', 'p')
        style = {'h1': 'Heading1', 'h2': 'Heading2'}.get(k)
        doc.para(runs, style=style)
    doc.save(out, title)
    print(f'{out}: {len(by["blocks"])} blocks, {len(doc.notes)} footnotes, '
          f'{sum(len(v) for v in brk.values())} page markers, {sum(1 for m in marks.values() if m == "*")} notes without printed number')

if __name__ == '__main__':
    main(*sys.argv[1:7])
