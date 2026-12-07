"""Build the reading edition from out/edition-data/<slug>.structure.json.

    python scripts/edition/structure.py mevo     # recover the structure
    python scripts/edition/scans.py mevo         # page images (once)
    python scripts/edition/build.py mevo         # write out/edition/mevo/

One HTML page per chapter and numbered section of the printed contents; deeper
headings are headings inside the page. Every page has the contents panel, the
reading modes (full text / argument with examples folded), footnote pop-ups,
the scan of the printed page in view, and a jump to any printed page.

The build checks that the text of all pages, in order, is the text of the Word
file (ignoring spacing) and that every footnote is complete.
"""
from collections import defaultdict
from html import escape
import json
from pathlib import Path
import re
import shutil
import sys

from lxml import html as lhtml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refs

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / 'out' / 'edition'
DATA = ROOT / 'out' / 'edition-data'   # structure.json files (not published)
REPO = 'https://github.com/EphraimMeiri/epstein-ocr'
FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='6' fill='%237a3b2e'/%3E"
           "%3Ctext x='16' y='24' font-size='22' text-anchor='middle' fill='%23fff' font-family='serif'%3E%D7%90%3C/text%3E%3C/svg%3E")
HEAD_META = (f'<meta name="description" content="מהדורות דיגיטליות של כתבי י״נ אפשטיין לפי הדפוס, עם סריקות העמודים.">'
             f'<link rel="icon" href="{FAVICON}">')
# Pages the OCR could not read in order: say so and send the reader to the scan.
UNREAD = {}
# Chapters replaced by data read separately from the scans (index_seg/index_parse): caption -> file in DATA.
TABLES = {'mevo': {'מפתחות': 'mevo.index.json', 'תיקוני טעויות': ROOT / 'data' / '33110' / 'index' / 'errata.tsv'}}
PNUM_HTML = re.compile(r"(\d+)(?:\s*[-–—]\s*(\d+))?(\s*הע['׳]\s*\d+)?")
# Asset version for the URLs, so a changed stylesheet or script is never served stale.
ASSET_V = __import__('hashlib').md5(b''.join(f.read_bytes() for f in sorted((Path(__file__).parent / 'assets').iterdir()))).hexdigest()[:8]
# Where each book's text comes from (landing page), and what its front-matter page holds.
ABOUT = {
    'mevo': dict(source='הטקסט פוענח (OCR) מסריקות הדפוס שבאתר <a href="https://hebrewbooks.org/33109">HebrewBooks</a> '
                        '(33109, 33110), במודל זיהוי שאומן במיוחד לאותיות הספר.',
                 front='שער, הקדמה, רשימת כתבי היד וקיצורים'),
    'tannaim': dict(source='הטקסט הוא של <a href="https://benyehuda.org/read/37790">פרויקט בן־יהודה</a>; מספרי העמודים '
                           'וההערות, והמילים המודפסות במרווח, נקבעו לפי סריקות הדפוס שבאתר '
                           '<a href="https://hebrewbooks.org/40976">HebrewBooks</a>. המפתחות, הקיצורים ותיקוני הטעויות '
                           'שבסוף הספר (מעמ׳ 747 ואילך) אינם בטקסט זה.',
                    front='מקור הטקסט'),
}
PDF_URL = 'https://hebrewbooks.org/pdfpager.aspx?req={src}&pgnum={page}'   # the scanned book online
GLOSSES = {'mevo': ['mevo_sections/opening_to_43.json', 'mevo_sections/audit_mevo.json']}

XREF = re.compile(r"((?:לעיל|להלן|למעלה|לקמן)\s+(?:ב?עמ['׳]|עמוד|בעמוד)\s*)(\d{1,4})|^(\s*עמ['׳]\s*)(\d{1,4})")


def bidi_caption(cap):
    m = re.match(r'^([IVXL]+\.|\d+[א-ת]?\.|[א-ת]{1,2}[.)]|[a-e]\))\s+(.*)$', cap)
    if m:
        return f'<bdi class="num">{escape(m[1])}</bdi> {escape(m[2])}'
    return escape(cap)


def pages_label(e):
    if e['first'] is None:
        return ''
    return str(e['first']) if e['last'] in (None, e['first']) else f"{e['first']}–{e['last']}"


class Page:
    def __init__(self, n, entry):
        self.n = n
        self.entry = entry
        self.units = []
        self.file = f'{n:03d}.html'


class Renderer:
    def __init__(self, data):
        self.data = data
        self.entries = {e['id']: e for e in data['contents']}
        self.notes = data['notes']
        self.page_file = {}         # printed page key -> file
        self.page_number_file = {}  # printed page number -> file#key (first occurrence)
        self.glosses = self.load_glosses()
        self.search = []            # [file number, element id, printed page, text]
        self.links = 0
        self.inline_links = 0
        self.in_cite = False
        self.file_no = 0
        self.replaced_src = set()   # Word paragraphs replaced by a table read from the scans

    def load_glosses(self):
        found = defaultdict(list)
        for name in GLOSSES.get(self.data['slug'], []):
            path = ROOT / 'scripts' / name
            if path.exists():
                for k, spans in json.loads(path.read_text('utf-8-sig')).items():
                    for a, b, label in spans:
                        found[int(k)].append(label)
        return found

    # ------------------------------------------------------------ inline text
    def text(self, value, emph):
        spans = []      # (start, end, html): page cross-references, then citations in the running text
        for m in XREF.finditer(value):
            lead, num = (m[1], m[2]) if m[2] else (m[3], m[4])
            target = self.page_number_file.get(num)
            if target:
                start = m.start() + len(lead)
                spans.append((start, start + len(num), f'<a class="xref" href="{target}">{escape(num)}</a>'))
        if not self.in_cite:
            for a, b, address, label in refs.inline(value):
                if not any(x < b and a < y for x, y, _ in spans):
                    self.inline_links += 1
                    spans.append((a, b, f'<a class="ref" href="https://www.sefaria.org/{address}?lang=he" target="_blank" '
                                        f'rel="noopener" title="{escape(label)} בספריא">{escape(value[a:b])}</a>'))
        out, pos = [], 0
        for a, b, html in sorted(spans):
            out.append(escape(value[pos:a])); out.append(html); pos = b
        out.append(escape(value[pos:]))
        s = ''.join(out)
        return f'<span class="sp">{s}</span>' if emph else s

    def segs(self, segs, ctx):
        out = []
        for s in segs:
            if s[0] == 't':
                out.append(self.text(s[1], s[2]))
            elif s[0] == 'n':
                key = s[1]
                ctx['notes'].append((ctx['page'], key, s[2]))
                out.append(f'<sup class="fn"><a href="#n{key}" id="r{key}">{escape(s[2])}</a></sup>')
            elif s[0] == 'pg' and len(s) < 3:
                # A footnote continued on the next printed page.
                out.append(f'<a class="pg" data-p="{s[1]}" title="עמוד {s[1]} בדפוס"></a>')
            elif s[0] == 'pg':
                ctx['page'] = s[1]
                out.append(f'<a class="pg" id="{s[2]}" href="#{s[2]}" data-p="{s[1]}" title="עמוד {s[1]} בדפוס"></a>')
        return ''.join(out)

    def parts(self, parts, ctx):
        cls = {'cite': 'cite', 'quote': 'q', 'topic': 'topic', 'enum': 'en'}
        out = []
        for part in parts:
            self.in_cite = part['r'] == 'cite'      # the citation itself gets the ↗ link after it
            inner = self.segs(part['segs'], ctx)
            self.in_cite = False
            c = cls.get(part['r'])
            fix = f' data-fix="{escape(part["fix"])}" title="המספר חסר בטקסט; הושלם לפי הסדר"' if part.get('fix') else ''
            out.append(f'<span class="{c}"{fix}>{inner}</span>' if c else inner)
            if part['r'] == 'cite':
                hit = refs.resolve(''.join(x[1] for x in part['segs'] if x[0] == 't'), ctx.get('tractate'))
                if hit:
                    self.links += 1
                    out.append(f'<a class="sefaria x" href="https://www.sefaria.org/{hit[0]}?lang=he" target="_blank" '
                               f'rel="noopener" title="{escape(hit[1])} בספריא">↗</a>')
        return ''.join(out)

    # ------------------------------------------------------------ units
    def index(self, ident, page, parts):
        # Text only: footnote numbers would break words for searching.
        text = ''.join(s[1] for part in parts for s in part['segs'] if s[0] == 't')
        text = re.sub(r'\s+', ' ', text).strip()
        if text:
            self.search.append([self.file_no, ident, page or '', text])

    def unit(self, u, ctx, base_level):
        t = u['type']
        if t == 'p':
            cls = {'argument': 'arg', 'source': 'src', 'apparatus': 'app'}[u['role']] + (' sm' if u.get('small') else '')
            self.index(f'p{u["src"][0]}', ctx['page'], u['parts'])
            return f'<p class="{cls}" id="p{u["src"][0]}">{self.parts(u["parts"], ctx)}</p>'
        if t == 'example':
            ctx['ex'] += 1
            gloss = next((g for i in u['src'] for g in self.glosses.get(i, [])), None)
            if gloss is None and u['body']:
                gloss = next((g for i in u['body'][0].get('src', []) for g in self.glosses.get(i, [])), None)
            g = f'<span class="gloss x">{escape(gloss)}</span>' if gloss else ''
            self.index(f'ex{u["src"][0]}', ctx['page'], u['head'])
            cite = ''.join(x[1] for part in u['head'] if part['r'] == 'cite' for x in part['segs'] if x[0] == 't')
            outer = ctx.get('tractate')
            ctx['tractate'] = refs.tractate_in(cite) or outer
            head = self.parts(u['head'], ctx)
            body = ''.join(self.unit(v, ctx, base_level) for v in u['body'])
            ctx['tractate'] = outer
            sm = ' sm' if u.get('small') else ''
            return (f'<details class="ex{sm}" open id="ex{u["src"][0]}"><summary>{head}{g}</summary>'
                    f'<div class="exbody">{body}</div></details>')
        if t == 'heading':
            level = max(2, min(4, u['level'] - base_level + 1))
            if u.get('approx'):
                e = self.entries[u['entry']]
                return (f'<h{level} class="approx-head x" id="{e["id"]}">{bidi_caption(e["caption"])}'
                        f'<small>כותרת מן התוכן, עמ׳ {e["first"]}</small></h{level}>')
            ident = u['entry'] or f'h{u["src"][0]}'
            cls = ' class="label"' if u.get('label') else ''
            fix = (f'<span class="supplied x" title="המספר חסר בטקסט; הושלם לפי הסדר">{escape(u["fix"])}</span>'
                   if u.get('fix') else '')
            return f'<h{level}{cls} id="{ident}">{fix}{self.segs(u["segs"], ctx)}</h{level}>'
        if t == 'lines':
            lines = ''.join(f'<p class="{l["style"]}">{self.segs(l["segs"], ctx)}</p>' for l in u['lines'])
            heads = [l for l in u['lines'] if l['style'] == 'Heading1']
            label = escape(''.join(s[1] for s in heads[0]['segs'] if s[0] == 't')) if heads else 'שער'
            return f'<details class="titlepage lines"><summary class="x">שער: {label}</summary>{lines}</details>'
        raise ValueError(t)

    # ------------------------------------------------------------ pagination
    def paginate(self):
        pages = [Page(0, None)]
        for u in self.data['units']:
            if u['type'] == 'heading' and u['entry'] and u['level'] <= 2:
                pages.append(Page(len(pages), self.entries[u['entry']]))
            pages[-1].units.append(u)
        if not pages[0].units:
            pages.pop(0)
        for i, p in enumerate(pages, 1):
            p.n, p.file = i, f'{i:03d}.html'
        # Where each printed page and contents entry lands.
        self.entry_file = {}
        def walk(units, page):
            for u in units:
                if u['type'] == 'heading' and u['entry']:
                    self.entry_file[u['entry']] = page.file + ('' if u is page.units[0] else '#' + u['entry'])
                for seglist in self.seglists(u):
                    for s in seglist:
                        if s[0] == 'pg':
                            self.page_file[s[2]] = page.file
                            self.page_number_file.setdefault(s[1], f'{page.file}#{s[2]}')
                if u['type'] == 'example':
                    walk(u['body'], page)
        for p in pages:
            walk(p.units, p)
        return pages

    @staticmethod
    def seglists(u):
        if u['type'] == 'p':
            return [part['segs'] for part in u['parts']]
        if u['type'] == 'example':
            return [part['segs'] for part in u['head']]
        if u['type'] == 'lines':
            return [l['segs'] for l in u['lines']]
        return [u.get('segs', [])]

    # ------------------------------------------------------------ pages
    def chrome(self, title, crumbs, body, first_page='', extra_class=''):
        slug = self.data['slug']
        return f'''<!doctype html>
<html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title>{HEAD_META}<link rel="stylesheet" href="../assets/edition.css?v={ASSET_V}"><script src="book.js"></script></head>
<body class="{extra_class}" data-first="{first_page}">
<header class="bar"><button class="toggle-toc" title="תוכן העניינים">☰</button><a class="book" href="index.html">{escape(self.data['title'])}</a><span class="crumbs">{crumbs}</span>
<span class="tools"><span class="seg"><button data-mode="full" title="כל הטקסט">מלא</button><button data-mode="arg" title="הדוגמאות מקופלות לשורה אחת">טיעון</button></span>
<button class="toggle-scan" title="סריקת העמוד שבתצוגה">סריקה</button>
<button class="open-search" title="חיפוש בכל הספר">חיפוש</button>
<form class="jump"><input name="n" inputmode="numeric" placeholder="עמ׳" aria-label="עמוד בדפוס"><button>מעבר</button><output></output></form></span></header>
<div class="layout"><nav class="toc" aria-label="תוכן"></nav>
<main>{body}</main>
<aside class="scan" aria-label="סריקה"><div class="scanbar">עמ׳ <b></b><button class="next" title="העמוד הבא">‹</button><button class="prev" title="העמוד הקודם">›</button><button class="sync" title="חזרה לעמוד שבתצוגה">⟲</button><a class="pdf sp2" target="_blank">PDF</a><button class="close" title="סגירה">✕</button></div><div class="scanview"></div></aside>
</div><script src="../assets/edition.js?v={ASSET_V}"></script></body></html>
'''

    def notes_html(self, ctx):
        if not ctx['notes']:
            return ''
        by_page = defaultdict(list)
        order = []
        for page, key, label in ctx['notes']:
            if page not in by_page:
                order.append(page)
            by_page[page].append((key, label))
        out = ['<section class="notes"><h2 class="x">הערות</h2>']
        for page in order:
            out.append(f'<h3 class="x">עמ׳ {page}</h3>' if page else '')
            out.append('<ol>')
            for key, label in by_page[page]:
                note = self.notes.get(key)
                inner = ''.join(f'<p>{self.segs(p, dict(notes=[], page=page, ex=0))}</p>' for p in note['segs']) if note else ''
                out.append(f'<li id="n{key}"><a class="nb x" href="#r{key}">{escape(label)}</a>{inner}</li>')
            out.append('</ol>')
        out.append('</section>')
        return ''.join(out)

    def crumbs_for(self, entry):
        chain = []
        if entry is None:
            return ''
        idx = self.data['contents'].index(entry)
        level = entry['level']
        for e in reversed(self.data['contents'][:idx]):
            if e['level'] < level:
                chain.insert(0, e)
                level = e['level']
        return ' › '.join(f'<a href="{self.entry_file.get(e["id"], "#")}">{bidi_caption(e["caption"])}</a>' for e in chain)

    def build(self):
        slug = self.data['slug']
        folder = OUT / slug
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
        pages = self.paginate()
        texts, note_checks = [], []
        page_now = None
        for i, page in enumerate(pages):
            self.file_no = i
            ctx = dict(notes=[], page=page_now, ex=0)
            first = page_now or ''
            e = page.entry
            body = []
            if e:
                head, rest = page.units[0], page.units[1:]
                kicker = self.crumbs_for(e)
                inner = (self.segs(head['segs'], ctx) if not head.get('approx') else bidi_caption(e['caption']))
                cls = ' class="x"' if head.get('approx') else ''
                body.append(f'<h1 id="{e["id"]}"{cls}>{inner}</h1>')
            else:
                rest = page.units
            if e and e['caption'] in UNREAD:
                body.append(f'<p class="notice x">{UNREAD[e["caption"]]}</p>')
            table = TABLES.get(slug, {}).get(e['caption']) if e else None
            if table and str(table).endswith('.tsv') and Path(table).exists():
                body.append(self.errata_table(Path(table), rest, ctx))
            elif table and (DATA / table).exists():
                body.append(self.index_table(json.loads((DATA / table).read_text('utf8')), rest, ctx))
            else:
                body += [self.unit(u, ctx, e['level'] if e else 1) for u in rest]
            if e and not any(u['type'] in ('p', 'example', 'lines') for u in rest):
                body.append(self.children_list(e))     # a part's title page: list its sections
            body.append(self.notes_html(ctx))
            prev_link = f'<a href="{pages[i-1].file}">‹ {self.title_of(pages[i-1])}</a>' if i else '<span></span>'
            next_link = f'<a href="{pages[i+1].file}">{self.title_of(pages[i+1])} ›</a>' if i + 1 < len(pages) else '<span></span>'
            body.append(f'<nav class="pager x">{prev_link}{next_link}</nav>')
            title = (e['caption'] if e else 'פתח דבר') + ' · ' + self.data['title']
            doc = self.chrome(title, self.crumbs_for(e), ''.join(body), first)
            (folder / page.file).write_text(doc, 'utf8')
            page_now = ctx['page']
            texts.append(self.main_text(doc))
            note_checks.append(doc)
        self.write_front(folder)
        self.write_book_js(folder, pages)
        files = [p.file for p in pages]
        (folder / 'search.json').write_text(json.dumps(dict(files=files, rows=self.search), ensure_ascii=False,
                                                      separators=(',', ':')), 'utf8')
        self.write_landing(folder, pages)
        self.check(texts, note_checks)
        return pages

    def children_list(self, entry):
        entries = self.data['contents']
        i = next(k for k, x in enumerate(entries) if x['id'] == entry['id'])
        items = []
        for x in entries[i + 1:]:
            if x['level'] <= entry['level']:
                break
            href = self.entry_file.get(x['id'])
            if href and x['level'] <= entry['level'] + 2:
                items.append(f'<li class="lvl{x["level"] - entry["level"]}"><a href="{href}">{bidi_caption(x["caption"])}</a>'
                             f' <bdi class="pp" dir="ltr">{pages_label(x)}</bdi></li>')
        return f'<ul class="parts x">{"".join(items)}</ul>' if items else ''

    # ------------------------------------------------------------ index (מפתחות)
    def replace_units(self, units):
        """Mark a chapter's Word paragraphs as replaced (left out of the text check); return its page ids."""
        pg_ids = {}
        def collect(us):
            for u in us:
                self.replaced_src.update(u.get('src', []))
                for l in u.get('lines', []):
                    self.replaced_src.update(l.get('src', []))
                for seglist in self.seglists(u):
                    for s in seglist:
                        if s[0] == 'pg' and len(s) > 2:
                            pg_ids.setdefault(int(s[1]), s[2])
                if u['type'] == 'example':
                    collect(u['body'])
        collect(units)
        return pg_ids

    # ------------------------------------------------------------ errata (תיקוני טעויות)
    def errata_table(self, path, units, ctx):
        """The errata list, transcribed from the scans (data/<book>/index/errata.tsv), as a table whose
        page numbers link to the page corrected."""
        pg_ids = self.replace_units(units)
        here = self.page_file.get(next(iter(pg_ids.values()), ''), '')
        rows, seen = [], set()
        for line in path.read_text('utf8').splitlines():
            if not line.strip() or line.startswith('#'):
                continue
            scan, page, where, wrong, right, note = (line.split('	') + [''] * 6)[:6]
            p = int(scan) + 506                         # scan p0819 = p. 1325
            mark = ''
            if p not in seen and p in pg_ids:
                seen.add(p); ctx['page'] = str(p)
                mark = f'<a class="pg" id="{pg_ids[p]}" href="#{pg_ids[p]}" data-p="{p}" title="עמוד {p} בדפוס"></a>'
            href = self.page_number_file.get(page, '')
            if href.split('#')[0] == here:
                href = '#' + href.split('#')[1]
            num = f'<a href="{href}" title="עמ׳ {page}">{page}</a>' if href else page
            fix = escape(right) if right else f'<em>{escape(note)}</em>'
            if right and note:
                fix += f' <em>{escape(note)}</em>'
            rows.append(f'<tr><td class="er-p">{mark}{num}</td><td class="er-w">{escape(where)}</td>'
                        f'<td class="er-x">{escape(wrong)}</td><td class="er-r">{fix}</td></tr>')
        rest = ''.join(f'<a class="pg" id="{v}" data-p="{k}"></a>' for k, v in sorted(pg_ids.items()) if k not in seen)
        intro = ('<p class="ix-intro">רשימת התיקונים נקראה מחדש מן הסריקה (בדפוס: „״״ = כנ״ל). '
                 'מספר העמוד מקשר למקום בספר; בנוסח הספר כאן הטעויות נשארו כפי שנדפסו.</p>')
        return (f'<div class="errata x">{intro}<table><thead><tr><th>עמוד</th><th>מקום</th><th>נדפס</th>'
                f'<th>צ״ל</th></tr></thead><tbody>{"".join(rows)}</tbody></table>{rest}</div>')

    def index_table(self, data, units, ctx):
        """The printed index, read column by column from the scans, in place of the Word text.
        Every page number links to that page; Mishnah and Bavli rows also link to Sefaria."""
        pg_ids = self.replace_units(units)
        here = self.page_file.get(next(iter(pg_ids.values()), ''), '')
        def page_link(m):
            n = m[1]
            lo = int(n)
            if m[2]:
                x, y = m[1], m[2]
                if len(y) < len(x):
                    y = x[:len(x) - len(y)] + y
                elif len(x) < len(y):
                    x = y[:len(y) - len(x)] + x
                lo = min(int(x), int(y))
            href = self.page_number_file.get(str(lo))
            if not href:
                return escape(m[0])
            if href.split('#')[0] == here:
                href = '#' + href.split('#')[1]
            return f'<a href="{href}" title="עמ׳ {lo}">{escape(m[0])}</a>'
        def pages_html(s, in_text=False):
            out, k = [], 0
            for m in PNUM_HTML.finditer(s):
                if in_text and re.search(r'[A-Za-z]\.?\s*$', s[:m.start()]):
                    continue                            # "Syr. 4": not a page of this book
                out.append(escape(s[k:m.start()])); out.append(page_link(m)); k = m.end()
            out.append(escape(s[k:]))
            return ''.join(out)
        printed_page = lambda scan: scan + 506          # scan p0801 = p. 1307
        seen_pages = set()
        def marker(scan):
            p = printed_page(scan)
            if p in seen_pages or p not in pg_ids:
                return ''
            seen_pages.add(p)
            ctx['page'] = str(p)
            return f'<a class="pg" id="{pg_ids[p]}" href="#{pg_ids[p]}" data-p="{p}" title="עמוד {p} בדפוס"></a>'
        intro = ('<p class="ix-intro">המפתחות נקראו מחדש מן הסריקה, טור אחר טור, ונבדקו מול הדפוס. '
                 'כל מספר עמוד הוא קישור למקומו בספר; ליד שורות המשנה והבבלי קישור ↗ לספריא '
                 '(הקו „—״ פירושו: כנ״ל).</p>')
        nav = ''.join(f'<a href="#ix-{s["letter"]}">{s["letter"]}. {escape(s["title"])}</a>' for s in data['sections'])
        out = [f'<div class="ix x">{intro}<nav class="ix-nav">{nav}</nav>']
        for sec in data['sections']:
            out.append(f'<section id="ix-{sec["letter"]}"><h2>{sec["letter"]}. {escape(sec["title"])}</h2>')
            groups = sec['groups']
            if len(groups) > 6:
                out.append('<p class="ix-jump">' + ' · '.join(
                    f'<a href="#ix-{sec["letter"]}-{i}">{escape(g["title"])}</a>' for i, g in enumerate(groups) if g['title'])
                    + '</p>')
            out.append('<div class="ix-cols">')
            for i, g in enumerate(groups):
                rows = []
                for r in g['rows']:
                    ref = r.get('ref')
                    link = ''
                    if ref and ref.get('sefaria'):
                        self.links += 1
                        link = (f' <a class="sefaria" href="https://www.sefaria.org/{ref["sefaria"]}?lang=he" '
                                f'target="_blank" rel="noopener" title="{escape(ref["sefaria"])} בספריא">↗</a>')
                    pp = f'<bdi class="ix-pp" dir="ltr">{pages_html(r["printed"])}</bdi>' if r['printed'] else ''
                    rows.append(f'<li>{marker(r["scan"])}<span class="ix-t">{pages_html(r["text"], True) if not r["printed"] else escape(r["text"])}</span>{link}{pp}</li>')
                title = f'<h3 id="ix-{sec["letter"]}-{i}">{marker(g["scan"])}{escape(g["title"])}</h3>' if g['title'] else ''
                out.append(f'<div class="ix-group">{title}<ul>{"".join(rows)}</ul></div>')
            out.append('</div>')
            for f in data.get('footnotes', []):
                if sec['letter'] == 'ח' and f['scan'] != 801:
                    out.append(f'<p class="ix-foot">{escape(f["text"])}</p>')
            out.append('</section>')
        # page markers the rows did not reach (a page of headings only) still need to exist for jumps
        rest = ''.join(f'<a class="pg" id="{v}" data-p="{k}"></a>' for k, v in sorted(pg_ids.items()) if k not in seen_pages)
        out.append(rest + '</div>')
        return ''.join(out)

    def title_of(self, page):
        return escape(page.entry['caption']) if page.entry else 'פתח דבר'

    # ------------------------------------------------------------ front matter
    def write_front(self, folder):
        ctx = dict(notes=[], page=None, ex=0)
        lines = ''.join(f'<p class="{p["style"]}">{self.segs(p["segs"], ctx)}</p>' for p in self.data['front'])
        body = f'<h1 class="x">שער, הקדמה ורשימות</h1><div class="lines">{lines}</div>' + self.notes_html(ctx)
        doc = self.chrome('שער והקדמה · ' + self.data['title'], '', body)
        (folder / 'front.html').write_text(doc, 'utf8')
        self.front_text = self.main_text(doc)

    def write_book_js(self, folder, pages):
        toc = []
        for e in self.data['contents']:
            href = self.entry_file.get(e['id'])
            if href:
                toc.append([e['id'], e['level'], e['caption'], pages_label(e), href, 0])
        approx = {u['entry'] for u in self.data['units'] if u['type'] == 'heading' and u.get('approx')}
        for row in toc:
            row[5] = 1 if row[0] in approx else 0
        scans = {}
        for n, hits in self.data['scans'].items():
            src, i = hits[0]
            scans[n] = [f'../scans/{src}/{i:04d}.png', PDF_URL.format(src=src, page=i + 1)]
        book = dict(title=self.data['title'], toc=toc, pages=self.page_number_file, scans=scans)
        (folder / 'book.js').write_text('window.BOOK=' + json.dumps(book, ensure_ascii=False, separators=(',', ':')) + ';\n', 'utf8')

    def write_landing(self, folder, pages):
        def tree(entries):
            out, stack = [], [0]
            for e in entries:
                href = self.entry_file.get(e['id'])
                if not href:
                    continue
                while stack[-1] >= e['level']:
                    out.append('</ul></li>')
                    stack.pop()
                out.append(f'<li><a href="{href}">{bidi_caption(e["caption"])}<bdi class="pp" dir="ltr">{pages_label(e)}</bdi></a><ul>')
                stack.append(e['level'])
            out += ['</ul></li>'] * (len(stack) - 1)
            return ''.join(out).replace('<ul></ul>', '')
        n_ex = sum(1 for u in self.walk_units() if u['type'] == 'example')
        body = f'''<h1>{escape(self.data['title'])}</h1>
<p class="lede">י״נ אפשטיין, {escape(self.data['imprint'])}. מהדורה דיגיטלית לפי הדפוס: מספרי העמודים וההערות כבדפוס, והסריקה של כל עמוד לצד הטקסט.</p>
<div class="legend">
<p><b>הטקסט.</b> {ABOUT[self.data['slug']]['source']}</p>
<p><b>מבנה.</b> פרקים וסעיפים לפי התוכן שבדפוס. בתוך כל סעיף מובחנים הטיעון, המקורות המובאים (<span class="cite">ציון:</span> <span class="q">לשון המקור</span>), חילופי הנוסח (<span style="font-size:.9em;color:var(--muted)">באות קטנה</span>), ו־{n_ex} הדוגמאות הממוספרות שבספר.</p>
<p><b>תצוגה.</b> „מלא״ מציג את כל הטקסט; „טיעון״ מקפל כל דוגמה לשורה אחת (המספר, המקור ותחילת הלשון), ופותחים דוגמה בלחיצה.</p>
<p><b>הערות.</b> לחיצה על מספר הערה פותחת אותה במקום; ההערות מקובצות גם בסוף כל סעיף לפי עמודי הדפוס.</p>
<p><b>סריקה.</b> כפתור „סריקה״ מציג את עמוד הדפוס שבתצוגה ומתעדכן בגלילה; לחיצה על מספר עמוד בטקסט מציגה את אותו עמוד.</p>
</div>
<form class="jump" style="font:1rem var(--ui)"><label>מעבר לעמוד בדפוס <input name="n" inputmode="numeric" style="width:5rem"></label> <button>מעבר</button> <output></output></form>
<p><a href="front.html">{ABOUT[self.data['slug']]['front']}</a></p>
<h2>תוכן</h2><ul class="full">{tree(self.data['contents'])}</ul>'''
        doc = self.chrome(self.data['title'], '', body, extra_class='landing')
        doc = doc.replace('<aside class="scan"', '<aside hidden class="scan-none"')
        (folder / 'index.html').write_text(doc, 'utf8')

    def walk_units(self):
        def walk(units):
            for u in units:
                yield u
                if u['type'] == 'example':
                    yield from walk(u['body'])
        return walk(self.data['units'])

    # ------------------------------------------------------------ integrity
    @staticmethod
    def main_text(doc):
        tree = lhtml.fromstring(doc.encode('utf8'))
        main = tree.find('.//main')
        for el in main.xpath('.//*[contains(concat(" ",@class," ")," x ")] | .//section[@class="notes"]'):
            el.drop_tree()
        return re.sub(r'\s+', '', main.text_content())

    def check(self, texts, docs):
        def raw(segs):
            return ''.join(s[1] if s[0] == 't' else s[2] if s[0] == 'n' else '' for s in segs)
        # The Word paragraphs as segmented, minus page-marker runs.
        expect = []
        for p in self.data['front']:
            expect.append(raw(p['segs']))
        front_expect = re.sub(r'\s+', '', ''.join(expect))
        got = ''.join(texts)
        src = self.data['source_text']
        n_front = len(self.data['front'])
        body_expect = ''.join(src[str(i)] for i in range(n_front, len(src)) if i not in self.replaced_src)
        body_expect = re.sub(r'\s+', '', body_expect)
        got = re.sub(r'\s+', '', got)
        if got != body_expect:
            k = next((k for k, (a, b) in enumerate(zip(got, body_expect)) if a != b), min(len(got), len(body_expect)))
            raise SystemExit(f'TEXT MISMATCH at {k}:\n built: …{got[k-80:k+80]}\n  word: …{body_expect[k-80:k+80]}')
        if self.front_text != front_expect:
            raise SystemExit('FRONT MATTER MISMATCH')
        # Footnotes: every referenced note is listed once with its full text.
        listed = 0
        for doc in docs + [None]:
            if doc is None:
                break
            tree = lhtml.fromstring(doc.encode('utf8'))
            for li in tree.xpath('//section[@class="notes"]//li'):
                key = li.get('id')[1:]
                for x in li.xpath('.//*[contains(concat(" ",@class," ")," x ")]'):
                    x.drop_tree()
                want = self.notes[key]['raw']
                if re.sub(r'\s+', '', li.text_content()) != re.sub(r'\s+', '', want):
                    raise SystemExit(f'NOTE MISMATCH {key}')
                listed += 1
        print(f'  text check: {len(got):,} characters match the Word file; {listed} footnotes complete')


def library():
    books = []
    for path in sorted(DATA.glob('*.structure.json')):
        data = json.loads(path.read_text('utf8'))
        if (OUT / data['slug'] / 'index.html').exists():
            books.append(f'<li><a href="{data["slug"]}/index.html">{escape(data["title"])}</a>'
                         f'<span class="imprint">{escape(data.get("imprint", ""))}</span></li>')
    (OUT / 'index.html').write_text(f'''<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>כתבי י״נ אפשטיין · מהדורה דיגיטלית</title>
{HEAD_META}<link rel="stylesheet" href="assets/edition.css?v={ASSET_V}"></head><body class="landing"><main><h1>כתבי י״נ אפשטיין</h1>
<p class="lede">מהדורות קריאה דיגיטליות לפי הדפוס: מספרי העמודים וההערות כבדפוס, מבנה הפרקים, הטיעון והדוגמאות, וסריקת כל עמוד לצד הטקסט.</p>
<ul class="books">{''.join(books)}</ul>
<h2>על המהדורה</h2>
<div class="legend">
<p><b>הטקסט.</b> „מבוא לנוסח המשנה״ פוענח (OCR) מסריקות הדפוס שבאתר <a href="https://hebrewbooks.org/">HebrewBooks</a>, במודל זיהוי שאומן במיוחד לאותיות הספר; „מבואות לספרות התנאים״ הוא הטקסט של <a href="https://benyehuda.org/">פרויקט בן־יהודה</a>, מותאם לדפוס לפי הסריקות. מספרי העמודים ומספרי ההערות הם של הדפוס, כך שאפשר לצטט מן המהדורה כמו מן הספר.</p>
<p><b>המבנה.</b> הפרקים והסעיפים נקבעו לפי התוכן שבדפוס. ההבחנה בין הטיעון לבין הדוגמאות, המקורות המובאים וחילופי הנוסח, וכן גודל האות והשורות הריקות שבדפוס, נקבעו בעיבוד ממוחשב, ויש בהם טעויות. מספר שהמהדורה השלימה (כשהמספר שבדפוס לא פוענח) מסומן כהשלמה.</p>
<p><b>בדיקה.</b> בכל מקום אפשר לפתוח את סריקת העמוד (כפתור „סריקה״) ולהשוות. מראי מקומות למשנה ולבבלי מקושרים לספריא (בקו מנוקד בתוך הטקסט, ו־↗ ליד מקור מובא).</p>
<p><b>קוד ונתונים.</b> הקוד, מודל הזיהוי ותיאור התהליך ב־<a href="{REPO}">GitHub</a>. נשמח לדיווח על טעויות ב־<a href="{REPO}/issues">דף הדיווחים</a>. הטקסט והמבנה ברישיון <a href="https://creativecommons.org/licenses/by/4.0/deed.he">CC BY 4.0</a>.</p>
</div>
<p class="english" dir="ltr" lang="en">Digital reading editions of J. N. Epstein's works, following the printed page: page and footnote numbers as in print, the structure of chapters, argument and examples, and the scan of every page beside the text. Text by OCR from the HebrewBooks scans (Mevo le-Nusah ha-Mishnah) or from Project Ben-Yehuda, matched to the print (Mevo'ot le-Sifrut ha-Tannaim); structure by automatic analysis, which makes mistakes. <a href="{REPO}">Source and corrections on GitHub</a>.</p>
</main></body></html>''', 'utf8')
    (OUT / '404.html').write_text(f'''<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>הדף לא נמצא</title>
{HEAD_META}<link rel="stylesheet" href="/assets/edition.css?v={ASSET_V}"></head><body class="landing"><main><h1>הדף לא נמצא</h1>
<p class="lede"><a href="/">לדף הראשי</a></p></main></body></html>''', 'utf8')


def main(slugs):
    (OUT / 'assets').mkdir(parents=True, exist_ok=True)
    for f in (HERE / 'assets').iterdir():
        shutil.copy(f, OUT / 'assets' / f.name)
    shutil.copy(HERE / '_headers', OUT / '_headers')     # Netlify: cache the scans
    for slug in slugs:
        data = json.loads((DATA / f'{slug}.structure.json').read_text('utf8'))
        r = Renderer(data)
        pages = r.build()
        print(f'{slug}: {len(pages)} pages in out/edition/{slug}/; {r.links} citations linked to Sefaria, {r.inline_links} more in the running text')
    library()


if __name__ == '__main__':
    main(sys.argv[1:] or ['mevo'])
