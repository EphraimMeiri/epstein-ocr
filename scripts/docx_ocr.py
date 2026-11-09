"""OCR book (lines.json + hypotheses + book_text page numbers) -> .docx with real footnotes.

usage: python -P scripts/docx_ocr.py OUT.docx "TITLE" "NOTE" BOOK:HYP:PAGEDJSON [BOOK:HYP:PAGEDJSON ...]

Per page:
* footnote zone = the lines from the first footnote line ("1)" etc.) to the bottom, starting at the
  vertical gap that separates it from the body (a continuation of the previous page's last note may
  stand above "1)" — it is appended to that note, with the page marker inside the note);
* notes = zone lines starting with "N)" (env DOCX_NOTES=sup: "N text", body markers glued digits "word20"); body markers "N)" glued to the preceding word are replaced by
  real footnote references carrying the printed number. Notes whose marker isn't found are attached at the
  end of the page's body text (counted in the report);
* paragraphs are rebuilt from line geometry (indented first line / short last line); lines are joined
  with spaces (no space after a maqaf), printed page markers [N] are inserted where the page begins.
"""
import sys, json, re
import numpy as np
sys.path.insert(0, 'scripts')
from docxw import Doc, Marked

FNLINE = re.compile(r'^\s*(\d{1,3})\s?\)\s*')
import os
if os.environ.get('DOCX_NOTES') == 'sup':
    # superscript note numbers without ")" (e.g. Epstein's פירוש הגאונים, Berlin 1921): "1 note text" in the
    # zone, "word20" in the body
    FNLINE = re.compile(r'^\s*(\d{1,3})\s+(?=\S)')

MARK = re.compile(r'(?<=[^\s(\[])(\d{1,3})\s?\)')          # superscript marker glued to its word
if os.environ.get('DOCX_NOTES') == 'sup':
    MARK = re.compile(r'(?<=[א-ת' + "'" + r'"\])])(\d{1,3})(?=[\s.,:;\]\)]|$)')
WEAK = re.compile(r'(?<=\S)\s(\d{1,2})\)(?=[\s.,;:]|$)|(?<=\S)\s?([!|lI])\)')   # OCR put a space before it / read 1 as !

SUP = os.environ.get('DOCX_NOTES') == 'sup'
RUNIN = re.compile(r'(?:(?<=[\s.,:;)\]])|^)(\d{1,3})(?=\s)')
CONF = {('3', '8'), ('8', '3'), ('5', '6'), ('6', '5'), ('1', '7'), ('7', '1'), ('0', '9'), ('9', '0')}

def confusable(a, b):
    """note numbers that differ only by typical OCR digit confusions (3/8 in the Berlin 1921 type)"""
    a, b = str(a), str(b)
    return len(a) == len(b) and a != b and all(x == y or (x, y) in CONF for x, y in zip(a, b))

def zone_by_height(ls):
    """notes in smaller type, without a clear white gap: first line from which the lines are short"""
    if len(ls) < 4: return len(ls)
    hs = [l['y1'] - l['y0'] for l in ls]
    for i in range(2, len(ls)):
        above, below = float(np.median(hs[:i])), float(np.median(hs[i:]))
        if hs[i] < 0.85 * above and below < 0.85 * above and float(np.median(hs[i:i + 3])) < 0.85 * above:
            return i
    return len(ls)

def runin_notes(zone, body):
    """notes set run-in, several per line ("1 text 2 text ..."): split the block on the expected sequence.
    The first note number is the smallest marker found in the body (else the first number in the block)."""
    if not zone: return [], []
    t = join(zone)
    bnums = sorted(int(m.group(1)) for l in body for m in MARK.finditer(l['text']))
    cands = [(m.start(), m.end(), int(m.group(1))) for m in RUNIN.finditer(t)]
    acc, last = [], None
    for st, en, n in cands:
        if last is None:
            if (bnums and (n == bnums[0] or confusable(n, bnums[0]))) or (st == 0 and n <= 3) or n == 1:
                n = bnums[0] if bnums and confusable(n, bnums[0]) else n
                acc.append((st, en, n)); last = n
        else:                     # next number; up to two may be lost (superscripts the OCR dropped)
            for k in (1, 2, 3):
                if n == last + k or confusable(n, last + k):
                    acc.append((st, en, last + k)); last += k; break
    if not acc: return [], [t]
    cont = [t[:acc[0][0]].strip()] if t[:acc[0][0]].strip() else []
    notes = []
    for k, (st, en, n) in enumerate(acc):
        e = acc[k + 1][0] if k + 1 < len(acc) else len(t)
        notes.append([str(n), [t[en:e].strip()]])
    return notes, cont

def tokens(texts):
    out = []
    for pi, t in enumerate(texts):
        for mm in MARK.finditer(t): out.append((pi, mm.start(), mm.end(), mm.group(1), 2))
        for mm in WEAK.finditer(t): out.append((pi, mm.start(), mm.end(), mm.group(1) or '1', 1))
    out.sort(key=lambda x: (x[0], x[1]))
    keep = []
    for x in out:      # drop weak tokens overlapping a strong one
        if keep and keep[-1][0] == x[0] and x[1] < keep[-1][2]:
            if x[4] > keep[-1][4]: keep[-1] = x
            continue
        keep.append(x)
    return keep

def link(toks, nums):
    """align body marker tokens with the page's note numbers (LCS on equal numbers), then give each
    still-unmatched note the first unused token lying between its matched neighbours (misread digits)"""
    tn = [t[3] for t in toks]; w = [t[4] for t in toks]
    a, b = len(tn), len(nums)
    D = [[0] * (b + 1) for _ in range(a + 1)]
    for i in range(a - 1, -1, -1):
        for j in range(b - 1, -1, -1):
            D[i][j] = max(D[i + 1][j], D[i][j + 1], D[i + 1][j + 1] + w[i] if tn[i] == nums[j] else -1)
    i = j = 0; m = {}
    while i < a and j < b:
        if tn[i] == nums[j] and D[i][j] == D[i + 1][j + 1] + w[i]: m[j] = i; i += 1; j += 1
        elif D[i][j] == D[i + 1][j]: i += 1
        else: j += 1
    gaps = {}
    for j in range(b):
        if j in m: continue
        lo = max([m[k] for k in m if k < j], default=-1)
        hi = min([m[k] for k in m if k > j], default=a)
        gaps.setdefault((lo, hi), []).append(j)
    for (lo, hi), js in gaps.items():
        free = [t for t in range(lo + 1, hi) if toks[t][4] == 2]
        if len(free) == len(js):
            for j, t in zip(js, free): m[j] = t
    return {t: nums[j] for j, t in m.items()}

NUMPIECE = re.compile(r'^[\d\s\-–—,;.]+$')

def sparse(ls):
    """title page, dedication, contents, lists: few full-width lines -> keep the printed lines"""
    if len(ls) < 2: return True
    Lm = min(l['x0'] for l in ls); W = max(l['x1'] for l in ls) - Lm
    return sum((l['x1'] - l['x0']) > 0.75 * W for l in ls) < 0.4 * len(ls)

def rows(ls):
    """printed lines (the segmenter splits a line at wide gaps, e.g. contents entry | page numbers) ->
    [(texts right to left, centered)]"""
    out = []
    for l in ls:
        if out and abs(out[-1][0]['y0'] - l['y0']) < 0.5 * l['h'] and abs(out[-1][0]['y1'] - l['y1']) < 0.5 * l['h']:
            out[-1].append(l)
        else: out.append([l])
    Lm = min(l['x0'] for l in ls); R = max(l['x1'] for l in ls); W = R - Lm
    res = []
    for r in out:
        x0 = min(l['x0'] for l in r); x1 = max(l['x1'] for l in r)
        cen = (x0 - Lm) > 0.08 * W and (R - x1) > 0.08 * W and abs((x0 - Lm) - (R - x1)) < 0.08 * W
        res.append(([l['text'] for l in sorted(r, key=lambda l: -l['x1'])], cen))
    return res

FLET = re.compile('[A-Za-zÀ-ɏͰ-Ͽἀ-῿]')
FHEB = re.compile('[א-ת]')
LRE, PDF = chr(0x202a), chr(0x202c)
OPEN = '([{"\'' + chr(0x201e) + chr(0x201c) + chr(0x05f4)
CLOSE = ')]}.,;:"\'' + chr(0x201d) + chr(0x05f4)

def ltr(text):
    """wrap each Latin/Greek passage (a run of words without Hebrew, from the first to the last word with a
    letter) in LRE..PDF: it then shows as one left-to-right block, as printed, instead of its punctuation
    and numbers being reordered by the surrounding Hebrew"""
    toks = re.split(r'(\s+)', text)
    out, i = [], 0
    while i < len(toks):
        w = toks[i]
        if w.strip() and FLET.search(w) and not FHEB.search(w):
            j = last = i
            while j + 2 < len(toks) and toks[j + 2].strip() and not FHEB.search(toks[j + 2]):
                j += 2
                if FLET.search(toks[j]): last = j
            seg = ''.join(toks[i:last + 1])
            a = len(seg) - len(seg.lstrip(OPEN))      # edge brackets/quotes stay outside
            b = len(seg.rstrip(CLOSE))
            if seg[b:b + 1] == '.' and re.search(r'(^|\W)\w{1,4}$', seg[:b]): b += 1   # abbreviation dot (Ev.) stays in
            out.append(seg[:a] + LRE + seg[a:b] + PDF + seg[b:]); i = last + 1
        else:
            out.append(w); i += 1
    return ''.join(out)

def page_lines(L, H, pg, pn, cols=True):
    ls = [dict(l, text=H.get(l['id'], '').strip()) for l in L[pg]['lines']]
    if pn is not None:          # drop the page-number line
        for i in list(range(min(2, len(ls)))) + list(range(max(0, len(ls) - 2), len(ls))):
            if ls[i]['text'] == str(pn):
                ls = ls[:i] + ls[i + 1:]; break
    ls = [l for l in ls if l['text']]
    return columns(ls) if cols else ls

def columns(ls):
    """side-by-side parallel texts: read the right column fully, then the left (segmenter emits by row)"""
    if not ls: return ls
    Lm = min(l['x0'] for l in ls); R = max(l['x1'] for l in ls); W = R - Lm; mid = (Lm + R) / 2
    half = [(l['x1'] - l['x0']) < 0.6 * W and (l['x1'] < mid + 0.1 * W or l['x0'] > mid - 0.1 * W) for l in ls]
    out, i, cid = [], 0, 0
    while i < len(ls):
        j = i
        while j < len(ls) and half[j]: j += 1
        run = ls[i:j]
        sides = {l['x0'] > mid - 0.1 * W for l in run}
        if len(run) >= 4 and len(sides) == 2:
            cid += 1
            for side in (True, False):
                out += [dict(l, col=f'{cid}{"R" if side else "L"}') for l in run if (l['x0'] > mid - 0.1 * W) == side]
            i = j
        else:
            out.append(ls[i]); i += 1
    return out

def split_zone(ls):
    """index where the footnote zone starts (len(ls) if none). Footnotes are set in smaller type, so
    their character density (chars per pixel of line width) is ~1.2x the body's."""
    if len(ls) < 3: return len(ls)
    gaps = [ls[i]['y0'] - ls[i - 1]['y1'] for i in range(1, len(ls))]
    med = float(np.median(gaps)) if gaps else 0
    Lm = min(l['x0'] for l in ls); W = max(l['x1'] for l in ls) - Lm
    dens = [len(l['text']) / max(1, l['x1'] - l['x0']) for l in ls]
    wide = [(l['x1'] - l['x0']) > 0.5 * W for l in ls]
    if sum(wide) < 0.5 * len(ls):
        # table page (e.g. lists of readings): take the trailing block of note lines only — numbered
        # lines, wide continuation lines, or a short last line of a note right before a numbered line
        z, i = len(ls), len(ls) - 1
        while i >= 0:
            t = ls[i]['text']
            if FNLINE.match(t): z = i
            elif not (wide[i] or (i + 1 < len(ls) and FNLINE.match(ls[i + 1]['text']))): break
            i -= 1
        return z
    def mdens(a, b):
        v = [dens[i] for i in range(a, b) if wide[i]]
        return float(np.median(v)) if v else None
    for k in range(len(ls)):
        m = FNLINE.match(ls[k]['text'])
        if not m or k < 1 or k < len(ls) * 0.25: continue
        body_d = mdens(0, max(1, k // 2)) or mdens(0, k); zone_d = mdens(k, len(ls))   # top half = body
        bigk = ls[k]['y0'] - ls[k - 1]['y1'] > max(2.5 * med, 45)          # wide white gap right above "N)"
        if body_d and zone_d and zone_d < 1.08 * body_d and not bigk: continue   # not small type
        if not (body_d and zone_d):          # only short lines on one side: zone must be mostly note starts
            zl = ls[k:]
            if sum(1 for l in zl if FNLINE.match(l['text'])) < 0.5 * len(zl): continue
        nums = [int(FNLINE.match(l['text']).group(1)) for l in ls[k:] if FNLINE.match(l['text'])]
        md = float(np.median(nums))         # numbers must cluster (one misread like 48 for 26 is fine)
        if len(nums) >= 2 and sum(abs(n - md) <= len(nums) + 3 for n in nums) < 0.6 * len(nums): continue
        # the zone may start a few lines above (continuation of a note from the previous page)
        best = None
        for i in range(max(1, k - 15, int(len(ls) * 0.25)), k + 1):
            g = ls[i]['y0'] - ls[i - 1]['y1']
            if g > max(1.6 * med, med + 18) and (best is None or g > best[1]):
                cd = mdens(i, k) if i < k else None
                if i == k or (not any(FNLINE.match(l['text']) for l in ls[i:k]) and cd and cd >= 1.08 * body_d):
                    best = (i, g)
        strong = body_d and zone_d and zone_d >= 1.15 * body_d
        if best is None and not strong: continue
        return best[0] if best else k
    return len(ls)

def paragraphs(ls):
    """group lines into paragraphs: returns list of (lines, centered)"""
    if not ls: return []
    xr = np.array([l['x1'] for l in ls]); xl = np.array([l['x0'] for l in ls])
    R = np.percentile(xr, 80); Lm = np.percentile(xl, 20)
    width = R - Lm
    out, cur = [], []
    for i, l in enumerate(ls):
        if l.get('col'):
            if cur and cur[-1].get('col') != l['col']: out.append((cur, False)); cur = []
            cur.append(l); continue
        if cur and cur[-1].get('col'): out.append((cur, False)); cur = []
        indent = R - l['x1']
        short_prev = cur and (cur[-1]['x0'] - Lm) > 0.06 * width
        centered = indent > 0.08 * width and (l['x0'] - Lm) > 0.08 * width and abs(indent - (l['x0'] - Lm)) < 0.06 * width
        if centered:
            if cur: out.append((cur, False)); cur = []
            out.append(([l], True)); continue
        if cur and (indent > 0.035 * width or short_prev):
            out.append((cur, False)); cur = []
        cur.append(l)
    if cur: out.append((cur, False))
    return out

def join(lines):
    s = ''
    for l in lines:
        t = l['text']
        if not s: s = t
        elif s.endswith(('־', '-')) and not s.endswith(' -'): s += t
        else: s += ' ' + t
    return s

def main(out, title, note, *specs):
    doc = Doc()
    doc.para([('t', title)], style='Title')
    for ln in note.split('|'): doc.para([('t', ln.strip())], style='Note')
    stats = dict(pages=0, notes=0, linked=0, unlinked=0, cont=0)
    import os
    rng = os.environ.get('DOCX_PAGES')          # sample renders: 'a-b' (pdf indices)
    for spec in specs:
        parts = spec.split(':')                  # BOOK:HYP:PAGEDJSON[:HEADING]
        book, hj, pj = parts[:3]
        if len(parts) > 3: doc.para([('t', parts[3])], style='Heading1')
        add_book(doc, stats, book, hj, pj, tuple(map(int, rng.split('-'))) if rng else None)
    doc.save(out, title)
    print(out, stats)

def add_book(doc, stats, book, hj, pj, rng=None):
    """append the OCR'd pages of BOOK (pdf index range rng=(a, b) inclusive, default all) to doc"""
    if True:
        L = json.load(open(f'data/{book}/lines.json'))
        H = json.load(open(hj, encoding='utf8'))
        P = json.load(open(pj, encoding='utf8'))
        para_runs = None          # runs of the open paragraph (continues across pages)
        mk, mkn = Marked(), Marked()   # emphasis markers in the text (scripts/emph.py) -> run properties
        last_note = None          # (runs list) of the previous page's last footnote
        def close():
            nonlocal para_runs
            if para_runs: doc.para(para_runs[0], align=para_runs[1])
            para_runs = None
        pgs = sorted(L, key=int)
        if rng: a, b = rng; pgs = [p for p in pgs if a <= int(p) <= b]
        for pg in pgs:
            info = P[str(int(pg))]
            pn = info['page']
            lab = (f'[{pn}]' if pn is not None else f'[pdf {int(pg) + 1}]') + ('' if not info.get('page_duplicate_in_print') else '[כפול במקור]')
            ls = page_lines(L, H, pg, pn)
            stats['pages'] += 1
            if pn is None and sparse(ls):          # front matter: one paragraph per printed line
                close()
                rl = rows(page_lines(L, H, pg, pn, cols=False))
                rl = [(ts, c) for ts, c in rl                  # scraps of a neighbouring line ('"8')
                      if len(re.findall(r'[^\W_]', ' '.join(ts).translate({c: None for c in range(0xe010, 0xe014)}))) > 1]
                if rl and len(rl) <= 20 and not any(len(ts) > 1 for ts, _ in rl):
                    rl = [(ts, True) for ts, _ in rl]          # title / dedication page: all centred
                for k, (ts, cen) in enumerate(rl):
                    runs = [('pg', lab), ('t', ' ')] if k == 0 else []
                    if len(ts) > 1 and NUMPIECE.match(ts[-1]):           # contents entry .... pages
                        runs += mk(ltr(' '.join(ts[:-1]))) + [('tab',)] + mk(ts[-1])
                        doc.para(runs, style='TocLine')
                    else:
                        runs += mk(ltr('   '.join(ts)))
                        doc.para(runs, style='TextLine', align='center' if cen else None)
                if not rl: doc.para([('pg', lab)])
                last_note = None
                continue
            if SUP:
                z = zone_by_height(ls)                  # notes block = the smaller type at the bottom
                body, zone = ls[:z], ls[z:]
                notes, cont = runin_notes(zone, body)
            else:
                z = split_zone(ls)
                body, zone = ls[:z], ls[z:]
                notes, cont = [], []
            # footnotes on this page
            for l in (zone if not SUP else []):
                m = FNLINE.match(l['text'])
                if m:
                    notes.append([m.group(1), [l['text'][m.end():]]])
                elif notes:
                    notes[-1][1].append(l['text'])
                else:
                    cont.append(l['text'])
            if cont and last_note is not None:
                last_note.extend([('pg', lab)] + mkn(ltr(' ' + ' '.join(cont)))); stats['cont'] += 1
            elif cont:
                body = body + [dict(zone[0], text=c) for c in cont]  # nothing to continue: keep as text
            note_runs = {}
            for num, txt in notes:
                runs = mkn(ltr(join([{'text': t} for t in txt])))
                note_runs[num] = (doc.footnote(num, runs), runs)
            stats['notes'] += len(notes)
            if notes: last_note = note_runs[notes[-1][0]][1]
            elif not cont: last_note = None
            # body paragraphs with footnote references
            paras = paragraphs(body)
            texts = [join(pl) for pl, _ in paras]
            toks = tokens(texts)
            nums = sorted({n for n, _ in notes}, key=int)   # short notes are often set side by side
            if SUP:                                       # body markers misread like the note numbers (13 -> 18)
                have = set(nums); used = {t[3] for t in toks}
                toks = [t if t[3] in have else next(((*t[:3], n, t[4]) for n in nums if confusable(t[3], n) and n not in used), t) for t in toks]
            assign = link(toks, nums)                     # token index -> note number
            stats['linked'] += len(assign)
            unl = [n for n in nums if n not in assign.values()]
            stats['unlinked'] += len(unl)
            first = True
            for pi, (pl, centered) in enumerate(paras):
                text = texts[pi]
                runs, pos = [], 0
                for ti, (tp, st, en, _, _) in enumerate(toks):
                    if tp != pi or ti not in assign: continue
                    n = assign[ti]
                    runs.extend(mk(ltr(text[pos:st])))
                    runs.append(('fn', note_runs[n][0], n))
                    pos = en
                runs.extend(mk(ltr(text[pos:])))
                if pi == len(paras) - 1:
                    for n in unl:      # unmatched: attach at the end of the page's text
                        runs.append(('fn', note_runs[n][0], n))
                    unl = []
                new_para = centered or (pl[0]['x1'] < max(l['x1'] for l in body) - 0.035 * (max(l['x1'] for l in body) - min(l['x0'] for l in body))) or para_runs is None or para_runs[1]
                if first:
                    if para_runs is not None and not new_para:
                        para_runs[0].extend([('t', ' '), ('pg', lab), ('t', ' ')] + runs)
                    else:
                        close(); para_runs = [[('pg', lab), ('t', ' ')] + runs, 'center' if centered else None]
                    first = False
                else:
                    close(); para_runs = [runs, 'center' if centered else None]
            if not paras:
                close(); para_runs = [[('pg', lab)] + [('fn', note_runs[n][0], n) for n in unl], None]
            # a short last line ends the paragraph
            if body and paras and not paras[-1][1]:
                lastl = paras[-1][0][-1]
                Lm = min(l['x0'] for l in body); W = max(l['x1'] for l in body) - Lm
                if lastl['x0'] - Lm > 0.06 * W: close()
        close()

if __name__ == '__main__':
    main(*sys.argv[1:])
