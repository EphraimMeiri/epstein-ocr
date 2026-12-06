"""Turn the proofread index lines (out/edition-data/index/review/pXXXX/proof.tsv) into structured data.

    python -P scripts/edition/index_parse.py   -> out/edition-data/mevo.index.json + a check report

Reading order: a page is cut into regions wherever a blank band crosses all three columns (section
titles sit inside the middle column, so the columns alone would run one section into the next); within a
region full-width lines go by height, column lines right column first.

Sections א (Mishnah) and ד (Bavli) are resolved: dittos ("—") filled from the row above, and a Sefaria
address made. The other sections keep their printed rows; their page numbers are linked all the same.
Checks: page numbers within the book; Mishnah/Bavli rows in order within a tractate; and whether the
row's opening words occur on the page it points to (a misread digit usually fails that).
"""
import os, re, json, sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from refs import TRACTATES, number

DATA = os.path.join(ROOT, 'out', 'edition-data')
IDX = os.path.join(DATA, 'index')
# the hand-proofread transcriptions are kept in the repo here (copied from IDX/review/*/proof.tsv)
KEEP = os.path.join(ROOT, 'data', '33110', 'index')
LAST_PAGE = 1326

SECTION = re.compile(r'^([א-ח])\.\s*(.+?)\s*[\d*)]*$')
DASH = re.compile(r'^[—–-]+$')
NUMERAL = re.compile(r'^[א-ת]{1,2}$')
RANGE = re.compile(r'^([א-ת]{1,2})[־\-"״,]([א-ת]{1,2})$')


def numeral_value(t, top=30):
    """value of a Hebrew numeral token (1..top) or None"""
    if not NUMERAL.match(t):
        return None
    v = number(t)
    return v if v and 0 < v <= top and canonical(v) == t else None


def canonical(v):
    ones = ' אבגדהוזחט'; tens = ' יכלמנסעפצ'; hundreds = ' קרשת'
    s = ''
    while v >= 400: s += 'ת'; v -= 400
    if v >= 100: s += hundreds[v // 100]; v %= 100
    if v in (15, 16): return s + ('טו' if v == 15 else 'טז')
    if v >= 10: s += tens[v // 10]; v %= 10
    if v: s += ones[v]
    return s


def numeric_field(t, top=30):
    """a chapter/mishnah field: '—', a numeral, or a range like ב־ג -> (lo, hi) or 'DITTO' or None"""
    if DASH.match(t):
        return 'DITTO'
    v = numeral_value(t, top)
    if v:
        return (v, v)
    m = RANGE.match(t)
    if m:
        a, b = numeral_value(m[1], top), numeral_value(m[2], top)
        if a and b and a < b:
            return (a, b)
    return None


# ------------------------------------------------------------------ reading order
def page_lines(n, page):
    d = os.path.join(IDX, 'review', f'p{int(n):04d}')
    f = os.path.join(d, 'proof.tsv')
    if not os.path.exists(f):
        f = os.path.join(KEEP, f'p{int(n):04d}.proof.tsv')
    if not os.path.exists(f):
        f = os.path.join(d, 'draft.tsv')
    items = page['items']
    rows = []
    for line in open(f, encoding='utf8'):
        line = line.rstrip('\n')
        if not line or line.startswith('#'):
            continue
        cells = line.split('\t') + ['', '', '']
        ident, text, pages, flag = cells[0].strip(), cells[1].strip(), cells[2].strip(), cells[3].strip()
        if text == 'DELETE':
            continue
        base = int(re.match(r'\d+', ident)[0])
        sub = len(ident) - len(str(base))           # '12a' sorts after 12
        rows.append(dict(id=ident, base=base, sub=sub, text=text, pages=pages, flag=flag == '?', item=items[base]))
    # regions: blank bands across the whole width
    med = page['med']
    spans = sorted((it['y0'], it['y1']) for it in items)
    breaks, reach = [], spans[0][1]
    for y0, y1 in spans[1:]:
        if y0 - reach > 1.15 * med:
            breaks.append((reach + y0) / 2)
        reach = max(reach, y1)
    for r in rows:                                  # a section title is always a region of its own
        if SECTION.match(r['text']) and not r['pages']:
            breaks += [r['item']['y0'] - 1, r['item']['y1'] + 1]
    breaks.sort()
    def region(it):
        return sum(1 for b in breaks if it['y0'] > b)
    def key(r):
        it = r['item']
        col = -1 if it['kind'] == 'span' else it['col']
        return (region(it), col if it['kind'] != 'span' else -1, it['y0'], r['sub'])
    # inside a region full-width lines interleave by height with nothing, so keep them before columns only
    # when they sit above the columns; a full-width line in mid-region is its own region anyway
    rows.sort(key=key)
    for r in rows:
        r['page_scan'] = int(n)
        r['col'] = 'span' if r['item']['kind'] == 'span' else r['item']['col']
    return rows


# ------------------------------------------------------------------ pages field
PNUM = re.compile(r"(\d+)(?:\s*[-–—]\s*(\d+))?(\s*הע['׳]\s*\d+)?")


def parse_pages(s):
    """printed page list -> [{'label', 'page'}] in printed (visual) order"""
    out = []
    for m in PNUM.finditer(s):
        a, b, note = m[1], m[2], m[3]
        lo = int(a)
        if b:
            x, y = int(a), int(b)
            if len(b) < len(a):                     # 972-3 -> 972-973
                y = int(a[:len(a) - len(b)] + b)
            elif len(a) < len(b):                   # 13-1111 -> 1111-1113
                x = int(b[:len(b) - len(a)] + a)
            lo = min(x, y)
        out.append(dict(label=m[0].strip(), page=lo))
    return out


# ------------------------------------------------------------------ structure
VARIANTS = {'מגלה': 'מגילה', 'עוקצים': 'עוקצין', 'ע"ז': 'עבודה זרה'}


def tractate_of(text):
    t = re.sub(r'\s+', ' ', text).strip()
    t = VARIANTS.get(t, t)
    if t in TRACTATES:
        return t, TRACTATES[t][0]
    t2 = t.replace(' ', '')
    for k, v in TRACTATES.items():
        if k.replace(' ', '') == t2:
            return k, v[0]
    return None


def build(pages):
    sections, sec, group = [], None, None
    footnotes = []
    for n in sorted(pages, key=int):
        for r in page_lines(n, pages[n]):
            text, pp = r['text'], r['pages']
            if text == 'PAGENUM' or (not text and re.fullmatch(r'\d{4}', pp or '')):
                continue
            if text in ('מפתחות', 'מפתחות*)') or text.startswith('מפתחות'):
                continue
            if text.startswith('*)') or text.startswith('°)'):
                footnotes.append(dict(text=text, scan=r['page_scan']))
                continue
            m = SECTION.match(text)
            if m and not pp and len(text) < 60:
                sec = dict(letter=m[1], title=m[2].rstrip('*° '), groups=[]); sections.append(sec)
                group = None
                continue
            if sec is None:
                continue
            if sec['letter'] == 'ח' and text.startswith('נמושות'):
                return sections, footnotes
            tr = tractate_of(text) if not pp else None
            letter_spaced = not pp and (tr or (len(text) < 30 and not re.search(r'[—\d]', text)
                                                and sec['letter'] in 'גו' and r['col'] != 'span'))
            if tr or (sec['letter'] in 'ג' and letter_spaced and not text.startswith('(')):
                group = dict(title=tr[0] if tr else text, sefaria=tr[1] if tr else None, rows=[], scan=r['page_scan'])
                sec['groups'].append(group)
                continue
            if group is None:
                group = dict(title='', sefaria=None, rows=[], scan=r['page_scan']); sec['groups'].append(group)
            group['rows'].append(dict(text=text, pages=parse_pages(pp), printed=pp, scan=r['page_scan'],
                                      flag=r['flag'], id=f"{r['page_scan']}:{r['id']}"))
    return sections, footnotes


def resolve(sections):
    """fill dittos and make Sefaria refs for the Mishnah and Bavli sections"""
    problems = []
    for sec in sections:
        for g in sec['groups']:
            if sec['letter'] == 'א' and g['sefaria']:
                prev = [None, None]
                for row in g['rows']:
                    toks = re.sub(r'^([^…]*?[א-ת])…', r'\1 …', row['text']).split()
                    fields = []
                    while toks and len(fields) < 2:
                        f = numeric_field(toks[0])
                        if f is None:
                            break
                        fields.append(f); toks.pop(0)
                    if not fields:
                        m = re.match(r'^פ["״]([א-ת]{1,2})', row['text'])
                        if m and numeral_value(m[1]):
                            v = numeral_value(m[1]); prev = [(v, v), None]
                            row['ref'] = dict(sefaria=f"Mishnah_{g['sefaria']}.{v}", label=f'פרק {m[1]}')
                        continue
                    chap = prev[0] if fields[0] == 'DITTO' else fields[0]
                    mis = (prev[1] if len(fields) < 2 or fields[1] == 'DITTO' else fields[1]) if len(fields) > 1 else None
                    if len(fields) == 1 and fields[0] != 'DITTO':
                        mis = None                      # a lone numeral: a chapter with no mishnah? keep chapter
                    if len(fields) == 1 and fields[0] == 'DITTO':
                        chap, mis = prev
                    if chap is None:
                        problems.append(('ditto with nothing above', row)); continue
                    if mis is None and len(fields) == 1:
                        # a row like "— י": the dash is the chapter, the numeral the mishnah, already handled;
                        # a single numeral alone is ambiguous
                        pass
                    if prev[0] and (chap < prev[0] or (chap == prev[0] and mis and prev[1] and mis < prev[1])):
                        problems.append(('out of order', row))
                    prev = [chap, mis]
                    c = f'{chap[0]}' if chap[0] == chap[1] else f'{chap[0]}-{chap[1]}'
                    if mis:
                        s = f"Mishnah_{g['sefaria']}.{c}.{mis[0]}" + (f'-{mis[1]}' if mis[1] != mis[0] else '')
                        row['ref'] = dict(sefaria=s, chapter=chap[0], mishnah=mis[0])
                    else:
                        row['ref'] = dict(sefaria=f"Mishnah_{g['sefaria']}.{c}", chapter=chap[0])
                    row['lemma'] = ' '.join(t for t in toks if not DASH.match(t))
            if sec['letter'] == 'ד' and g['sefaria']:
                last = 0
                for row in g['rows']:
                    m = re.match(r'^([א-ת]{1,3})\s*([אב])', row['text'])
                    if not m:
                        continue
                    daf = number(m[1])
                    if not daf or canonical(daf) != m[1]:
                        problems.append(('bad folio', row)); continue
                    if daf < last:
                        problems.append(('out of order', row))
                    last = daf
                    row['ref'] = dict(sefaria=f"{g['sefaria']}.{daf}{'a' if m[2] == 'א' else 'b'}", daf=daf)
    return problems


# ------------------------------------------------------------------ check against the book's own text
def page_texts():
    """printed page number -> its text, from the structure file"""
    d = json.load(open(os.path.join(DATA, 'mevo.structure.json'), encoding='utf8'))
    out = defaultdict(list)
    cur = [None]
    def segs_of(u):
        for k in ('segs',):
            if k in u: yield u[k]
        for p in u.get('parts', []) + u.get('head', []):
            yield p['segs']
        for l in u.get('lines', []):
            yield l['segs']
    def walk(units):
        for u in units:
            for segs in segs_of(u):
                for s in segs:
                    if s[0] == 'pg':
                        cur[0] = int(s[1])
                    elif s[0] == 't' and cur[0]:
                        out[cur[0]].append(s[1])
                    elif s[0] == 'n' and cur[0]:
                        out[cur[0]].append(d['notes'][s[1]]['raw'])
            if u['type'] == 'example':
                walk(u['body'])
    walk(d['units'])
    return {k: re.sub(r'\s+', ' ', ' '.join(v)) for k, v in out.items()}


def norm(s):
    return re.sub(r'[^א-ת ]', '', s.replace('ך', 'כ').replace('ם', 'מ').replace('ן', 'נ').replace('ף', 'פ').replace('ץ', 'צ'))


def check(sections, texts):
    stats = defaultdict(int); misses = []
    for sec in sections:
        for g in sec['groups']:
            for row in g['rows']:
                for p in row['pages']:
                    stats['pages'] += 1
                    if not 1 <= p['page'] <= LAST_PAGE:
                        misses.append(('page out of range', row)); continue
                lemma = row.get('lemma') or ''
                words = [w for w in norm(lemma).split() if len(w) > 2][:2]
                if not words or not row['pages']:
                    continue
                for p in row['pages']:
                    near = ' '.join(norm(texts.get(p['page'] + k, '')) for k in (-1, 0, 1))
                    stats['lemma checks'] += 1
                    if all(w in near for w in words):
                        stats['lemma found'] += 1
                    else:
                        misses.append((f"lemma not on p. {p['page']}", row))
    return stats, misses


def main():
    lj = os.path.join(IDX, 'lines.json')
    pages = json.load(open(lj if os.path.exists(lj) else os.path.join(KEEP, 'lines.json'), encoding='utf8'))
    sections, footnotes = build(pages)
    problems = resolve(sections)
    stats, misses = check(sections, page_texts())
    out = dict(sections=sections, footnotes=footnotes)
    json.dump(out, open(os.path.join(DATA, 'mevo.index.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    for s in sections:
        print(s['letter'], s['title'], len(s['groups']), 'groups', sum(len(g['rows']) for g in s['groups']), 'rows',
              sum(1 for g in s['groups'] for r in g['rows'] if r.get('ref')), 'resolved')
    print(dict(stats))
    rep = os.path.join(IDX, 'report.txt')
    with open(rep, 'w', encoding='utf8') as f:
        for why, row in problems + misses:
            f.write(f"{why}\t{row['id']}\t{row['text']}\t{row['printed']}\t{row.get('ref', {}).get('sefaria', '')}\n")
    print(len(problems), 'order/ditto problems;', len(misses), 'check misses ->', rep)


if __name__ == '__main__':
    main()
