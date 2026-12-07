"""Recover the printed structure of an Epstein study from its Word export.

The Word file is a faithful but flat transcription: one paragraph per OCR
paragraph (often one per printed line), footnotes with their printed numbers,
page markers, and letter-spaced emphasis.  This pass turns it into a hierarchy

    contents heading (chapter / section / subsection …)
      argument paragraph
      source paragraph       citation: quotation  [comment]
      numbered example       ג) citation: quotation …
        source / apparatus / discussion paragraphs

and writes it to out/edition-data/<slug>.structure.json for the reader builder.
All text is kept: every unit lists the Word paragraphs it came from and the
builder checks that the rendered text equals the source text.

    python scripts/edition/structure.py mevo
"""
from collections import Counter
from copy import deepcopy
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from lxml import etree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / 'out'
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
BIDI = re.compile('[‎‏‪-‮]')

BOOKS = {
    'mevo': dict(docx='33109-33110_mavo_lenusach_hamishna.new.docx', title='מבוא לנוסח המשנה',
                 imprint='ירושלים תש״ח, שני כרכים', contents='mevo_contents.txt', body_start=280,
                 scans=['33109', '33110']),
    # Ben-Yehuda's text (real paragraphs, not printed lines) with the print's page markers and notes.
    'tannaim': dict(docx='37790_mevoot_latsifrut_hatannaim.new.docx', title='מבואות לספרות התנאים',
                    imprint='ירושלים–תל אביב תשי״ז', contents='tannaim_contents.txt', body_start=3,
                    scans=['40976'], reflow=False, page_slack=7, page_breaks='37790_mevoot_paged.json'),
}

# ---------------------------------------------------------------- Word input

def wtext(node):
    return ''.join(t.text or '' for t in node.iter(W + 't'))


def wstyle(node, kind):
    s = node.find(f'{W}{kind}Pr/{W}{kind}Style')
    return s.get(W + 'val', '') if s is not None else ''


def load_docx(slug):
    cfg = BOOKS[slug]
    with ZipFile(OUT / cfg['docx']) as z:
        body = etree.fromstring(z.read('word/document.xml')).find(W + 'body')
        paras = body.findall(W + 'p')
        notes = {n.get(W + 'id'): n for n in etree.fromstring(z.read('word/footnotes.xml'))}
    if slug == 'mevo':
        repair_mevo(paras, notes)
    if slug == 'tannaim':
        repair_tannaim(paras)
    return paras, notes


def repair_tannaim(paras):
    """Ben-Yehuda conversion leftovers, checked against the scans."""
    fixes = {'# מבוא למדרשי־הלכה': ('# ', ''),          # a Markdown heading mark (part III title, p. 495)
             'XIII. סוטה': ('XIII.', 'XII.')}             # chapter XII (p. 394; XIII is קידושין)
    for p in paras:
        text = wtext(p)
        for whole, (old, new) in list(fixes.items()):
            if text.strip() == whole:
                t = next(t for t in p.iter(W + 't') if old in (t.text or ''))
                t.text = t.text.replace(old, new, 1)
                del fixes[whole]
    assert not fixes, fixes


def repair_mevo(paras, notes):
    """Corrections established against the scan (shared with build_epstein_readers)."""
    sys.path.insert(0, str(ROOT / 'scripts'))
    from build_mevo_continuation import repair_early_notes
    repair_early_notes(paras, notes)
    # PDF leaf 415, printed p. 403: note 5 belongs right after Rashi's name.
    first = next(paras[3915].iter(W + 'r'))
    mark = paras[3916].findall(W + 'r')[-1]
    assert mark.find(W + 'footnoteReference').get(W + 'id') == '2034' and wtext(mark) == '5'
    leading, tail = wtext(first).split('רש"י6', 1)
    rest = deepcopy(first)
    first.find(W + 't').text = leading + 'רש"י'
    rest.find(W + 't').text = tail.replace('‪d‬', '1)').replace('"כדברי\',', '"כדברי",')
    first.addnext(mark)
    mark.addnext(rest)


def segments(p, skip_label=False):
    """Runs as segments: ['t', text, emphasis], ['n', note id, label], ['pg', number]."""
    segs = []
    runs = list(p.iter(W + 'r'))
    if skip_label and runs and wstyle(runs[0], 'r') == 'FootnoteReference':
        runs = runs[1:]
    for r in runs:
        value = wtext(r)
        ref = r.find(W + 'footnoteReference')
        if ref is not None:
            segs.append(['n', ref.get(W + 'id'), value])
            continue
        if wstyle(r, 'r') == 'PageMarker':
            m = re.match(r'\s*\[(\d+)\]', value)
            if m:
                segs.append(['pg', m[1]])
                continue
        if r.find(W + 'tab') is not None:
            value = '\t' + value
        if not value:
            continue
        emph = 1 if r.find(f'{W}rPr/{W}spacing') is not None else 0
        if segs and segs[-1][0] == 't' and segs[-1][2] == emph:
            segs[-1][1] += value
        else:
            segs.append(['t', value, emph])
    if skip_label:
        while segs and segs[0][0] == 't' and not segs[0][1].strip():
            segs.pop(0)
        if segs and segs[0][0] == 't':
            segs[0][1] = segs[0][1].lstrip()
    return segs


def raw(segs):
    """The Word text of segments, as wtext() gives it (for the integrity check)."""
    out = []
    for s in segs:
        if s[0] == 't':
            out.append(s[1])
        elif s[0] == 'n':
            out.append(s[2])
    return ''.join(out)


def plain(segs):
    return ''.join(s[1] for s in segs if s[0] == 't')


def split(segs, k):
    """Split segments at plain-text offset k. Note marks stay with the word before
    them; page markers go with the text after them."""
    left, right, pos = [], [], 0
    for s in segs:
        if s[0] == 't':
            n = len(s[1])
            if pos + n <= k:
                left.append(s)
            elif pos >= k:
                right.append(s)
            else:
                left.append(['t', s[1][:k - pos], s[2]])
                right.append(['t', s[1][k - pos:], s[2]])
            pos += n
        elif s[0] == 'n':
            (left if pos <= k and not right else right).append(s)
        else:
            (left if pos < k else right).append(s)
    return left, right


def strip_page_marker_space(segs):
    """The Word file puts a space after each page marker; drop it at paragraph start."""
    out = deepcopy(segs)
    for i, s in enumerate(out):
        if s[0] == 'pg':
            continue
        if s[0] == 't' and i and out[i - 1][0] == 'pg':
            s[1] = s[1].lstrip(' ')
        break
    return [s for s in out if s[0] != 't' or s[1]]


# ------------------------------------------------------------------ contents

ROMAN = re.compile(r'^[‪-‮]*([IVXL]+)[‪-‮]*\.?[‪-‮]*\s+')
NUMBERING = re.compile(r'^((?:\d{1,2}[א-ת]?|[א-ת]{1,2})[.)]|[a-e]\))\s+')


def read_contents(slug):
    entries = []
    for line in (HERE / BOOKS[slug]['contents']).read_text('utf8').splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        indent = len(line) - len(line.lstrip(' '))
        caption, _, pages = line.strip().partition('\t')
        pages, _, printed = pages.partition('\t')
        first, _, last = pages.partition('–')
        m = ROMAN.match(caption) or NUMBERING.match(caption)
        entries.append(dict(level=indent // 2 + 1, caption=caption, num=m[1] if m else '',
                            title=caption[m.end():] if m else caption,
                            first=int(first) if first else None,
                            last=int(last or first) if first else None,
                            # the heading as the body prints it, when it differs from the contents
                            line=printed.strip() or None))
    for i, e in enumerate(entries):
        e['id'] = f't{i:03d}'
    return entries


def letters(s):
    return ''.join(re.findall('[א-תA-Za-zͰ-Ͽ]', s))


# ---------------------------------------------------------------- the passes

TERMINAL = re.compile(r'[.:;!?…]["\'״”)\]]*\s*$')
ENUM = re.compile(r'^(?:(?P<d>\d{1,3}[א-ת]?)\s*(?P<dp>[.)])|(?P<h>[א-ת]{1,2})\)|(?P<hd>[א-ת]{1,2})\.|(?P<l>[a-eδ])\)|(?P<x>\.))\s+')
GEMATRIA = {c: v for v, c in enumerate('אבגדהוזחט', 1)}
GEMATRIA.update({c: v for v, c in zip(range(10, 100, 10), 'יכלמנסעפצ')})
TRACTATES = (
    'ברכות|פיאה|פאה|דמאי|כלאים|שביעית|תרומות|מעשרות|מעשר שני|מע"ש|חלה|ערלה|ביכורים|בכורים|'
    'שבת|עירובין|ערובין|פסחים|פסח\'|שקלים|יומא|סוכה|ביצה|ר"ה|ראש השנה|תענית|מגילה|'
    'מועד קטן|מו"ק|חגיגה|יבמות|כתובות|נדרים|נזיר|סוטה|גיטין|גטין|קידושין|'
    'ב"ק|ב"מ|ב"ב|בבא קמא|בבא מציעא|בבא בתרא|סנהדרין|מכות|שבועות|עדיות|ע"ז|אבות|הוריות|זבחים|מנחות|'
    'חולין|בכורות|ערכין|תמורה|כריתות|מעילה|תמיד|מדות|מידות|קנים|כלים|אהלות|'
    'נגעים|פרה|טהרות|מקואות|מקוואות|נדה|מכשירין|זבים|טבול יום|טבו"י|ידים|עוקצים|עוקצין'
)
WORK = (r"(?:ירוש(?:למי|'|׳)?|בבלי|גמרא|תוס(?:פתא|'|׳)|ספרי|ספרא|ת\"כ|מכילתא(?: דרשב\"י)?|"
        r"מדרש תנאים|מה\"ג|ב\"ר|ויק\"ר|שאילתות|רי\"ף|רא\"ש|רש\"י|ריבמ\"צ|ר\"ש|ערוך|שרי\"ר|הלכות גדולות|ה\"ג)")
# A source paragraph: a reference (work and/or tractate plus locator) then a colon.
SOURCE = re.compile(
    r"^(?:ו?ב?(?:" + WORK + r")(?:\s+(?:" + TRACTATES + r"))?|ו?ב?(?:" + TRACTATES + r")|שם)"
    r"(?=[\s,'(])[^:]{0,90}?:(?=\s*\S)")
# Variant apparatus: a lemma closed by ']' or a list of witness sigla before a colon.
SIGLA = r"(?:מב\"ב|מי\"ר|מי\"ב|ד\"נ|ד\"ו|דפו'|דפוי\"י|כ\"י|כי\"י|בכ\"י|בכי\"י|ובכ\"י|לו|פ|ק|מ|ב|ה|א\"פ|פי\"ר|ופ|וק|וב)"
APPARATUS = re.compile(r"^(?:[^\]:\n]{1,40}\]\s|(?:" + SIGLA + r")(?:[\s,]+(?:ו?" + SIGLA + r"|\d{2,4}|\([^)]{0,30}\)))*\s*:)")
# Where Epstein's own voice resumes after a quotation inside one paragraph.
# A reading confirmed by witnesses: "כך מי"ר, ד"נ ואילך…", "כך, "אף", מב"ב…", "כך בכל הנוסחאות".
CONFIRMED = re.compile(r'^(?:כך|כ"ה|כן),?(?:\s*"?[^",:.]{1,25}"?,)?\s+(?:ב?' + SIGLA + r'(?![א-ת])|בכל הנוסחאות|ב?מב"ב)')
VOICE = re.compile(
    r"(?:(?<=[.;])|(?<=וכו')|(?<=וכו'[.,]))\s+[-–—]?\s*(?=(?:כלומר|ז\"א|זאת אומרת|פירוש(?:ו|ה)?|ופירושו|כאן|וכאן|הרי|נמצא|"
    r"משמע|מכאן|ומכאן|יוצא|לפי|אבל|ואבל|אולם|ואולם|אמנם|ואמנם|ובאמת|וזהו|זהו|והוא|הוא|ונראה|נראה|"
    r"ועי'|עי'|וכן נכון|והעיקר|העיקר|ולא|אין|ואין|ודאי|בוודאי|וודאי|ועל כן|על כן|ולפיכך|ומפני|מפני)(?![א-ת]))")
CONCLUSION = re.compile(r"^(?:יוצא|נמצא|נמצאנו|מכל|מכאן|ומכאן|הרי לך|הרי לנו|לסיכום|כללו של דבר|סוף דבר|ומעתה|ובכן|מתוך כל|"
                        r"ספק הוא|כל אלה|כל אלו)(?![א-ת])")
HEBREW_HEAD = re.compile(r'^[א-ת]{1,2}\.\s+(?![א-ת]\.\s)\S')   # not initials: "י. נ. אפשטיין"
# A source locator: chapter/mishnah (פ"ג מ"א), folio (כז ע"ד, נג ב), a page number.
REFERENCE_HINT = re.compile(r"""(?<![א-ת])[פמ]["״'][א-ת]|ע["״][אבגד](?![א-ת])|(?<![א-ת])[א-ת]{1,3} [אב](?![א-ת])|\d{2,}""")


TRACTATE_NAMES = {name for name in __import__('refs').TRACTATES if '"' not in name and "'" not in name}

# Digits the OCR reads for Hebrew numeral letters: 1 for ז, 6 for ו, 8 for ח, 0 and 9 for ט.
LOOKALIKE = {'1': 7, '6': 6, '8': 8, '0': 9, '9': 9}


def number_label(kind, value):
    if kind.startswith('h'):
        tens, ones = divmod(value, 10)
        return ('יכלמנ'[tens - 1] if tens else '') + ('אבגדהוזחט'[ones - 1] if ones else '') + kind[1]
    return f'{value}{kind[1]}'


def enum_value(m):
    if m['d']:
        return 'd' + m['dp'], int(re.match(r'\d+', m['d'])[0])
    if m['hd']:
        v = sum(GEMATRIA.get(c, 0) for c in m['hd'])
        return 'h.', v if 0 < v < 40 else None
    if m['h']:
        v = sum(GEMATRIA.get(c, 0) for c in m['h'])
        return 'h)', v if 0 < v < 40 else None
    if m['l']:
        return 'l)', 4 if m['l'] == 'δ' else ord(m['l']) - 96
    return '?', None


class Para:
    def __init__(self, src, segs, style, small=False):
        self.src = list(src)
        self.segs = segs
        self.style = style
        self.small = small     # set in small type on the page (apparatus, excursus)
        self.gap = False       # printed after a blank line

    @property
    def text(self):
        return plain(self.segs)


def reflow(paras):
    """Join paragraphs that are single printed lines broken mid-sentence."""
    out = []
    for p in paras:
        prev = out[-1] if out else None
        t = BIDI.sub("", p.text).strip()
        if (prev is not None and prev.style == p.style == '' and t and prev.small == p.small and not p.gap and
                40 <= getattr(prev, 'last_line', len(prev.text.strip())) <= 95 and not TERMINAL.search(prev.text) and
                not ENUM.match(t) and not SOURCE.match(t) and not APPARATUS.match(t) and
                not HEBREW_HEAD.match(t)):
            joint = prev.segs + ([['t', ' ', 0]] if not prev.text.endswith((' ', '־', '-')) else [])
            prev.segs = joint + p.segs
            prev.src += p.src
            prev.last_line = len(t)
        else:
            out.append(p)
    return out


def match_headings(paras, entries, page_of, slack=1):
    """Place each contents entry on a paragraph on its printed page (±1).

    A heading line may be the caption, a prefix of it (the caption continues on
    the next line), or a reworded form with the same number; a long paragraph
    matches only if it opens with the full caption (heading run into the text).
    Returns {position: (entry, runs_on)} and the entries not found."""
    def norm_num(s):
        return BIDI.sub('', s or '').strip().rstrip('.)')

    found, missing = {}, []
    cursor = 0
    for e in entries:
        if e['first'] is None:
            missing.append(e)
            continue
        want = letters(e['title'])
        best = None
        for k in range(cursor, len(paras)):
            pg = page_of[k]
            if pg is not None and pg > e['first'] + 1:
                break
            if pg is not None and pg < e['first'] - slack:
                continue
            t = BIDI.sub('', paras[k].text).strip().lstrip('[')   # "[ב. חלוקתה]": the editor's heading
            m = ENUM.match(t) or ROMAN.match(t)
            have = letters(t[m.end():] if m else t)
            if e['line']:
                if letters(t).startswith(letters(e['line'])):
                    best = (2, k, False)     # the printed heading line itself
                    break
                continue
            same_num = bool(e['num'] and m and norm_num(m.group(0)) == norm_num(e['num']))
            short = len(have) <= len(want) * 1.6 + 12
            if short:
                score = SequenceMatcher(None, have, want, autojunk=False).ratio()
                if len(have) >= min(8, max(4, len(want) // 2)):
                    score = max(score, SequenceMatcher(None, have, want[:len(have)], autojunk=False).ratio())
                if len(have) >= 4 and (have.startswith(want) or want.startswith(have)):
                    score = max(score, .9)
                if len(want) <= 5:
                    score = 1.0 if have == want or (same_num and have.startswith(want)) else 0
            elif len(want) <= 5:
                # A name opening the section's first paragraph: "רב הונא, הגדול …"
                words = BIDI.sub('', e['title']).split()
                score = 1.0 if pg == e['first'] and re.match(re.escape(' '.join(words)) + r'[\s,(]', t) else 0
            else:
                score = SequenceMatcher(None, have[:len(want)], want, autojunk=False).ratio()
                score = score if score >= (.8 if same_num else .9) else 0
            if same_num:
                score += .15 if ROMAN.match(t) is None else (.6 if short else .3)
            if score >= .8 and (best is None or score > best[0]):
                best = (score, k, not short)
        if best:
            found[best[1]] = (e, best[2])
            cursor = best[1] + 1
        else:
            missing.append(e)
    return found, missing


def heading_end(text, entry):
    """Plain offset where the entry's caption ends inside a paragraph."""
    need = len(letters(entry['title']))
    t0 = text.lstrip().lstrip('[')
    m = ENUM.match(t0) or ROMAN.match(t0)
    k = len(text) - len(t0) + (m.end() if m else 0)
    seen = 0
    while k < len(text) and seen < need:
        if letters(text[k]):
            seen += 1
        k += 1
    tail = re.match(r'[^א-תA-Za-z]*?[.:]', text[k:k + 4])
    return k + (tail.end() if tail else 0)


# A folio of the tractate in hand: "ט ע"א:", "קלו ב:", "עז סע"א = רע"ב:" (chapter X lists).
FOLIO_SOURCE = re.compile(r"""^[א-ת]{1,3}["'״]?[א-ת]?\s+(?:[סר]?ע["״][אב]|[אב])(?![א-ת])[^:]{0,30}?:(?=\s*\S)""")


DOUBT = re.compile(r'^(?:ויש מהם |ו)?מסופק(?:ים)?:$')
DOUBT_TAIL = re.compile(r'(?<=[.!)])\s+(?:ויש מהם )?מסופקים?:\s*$')


def citation_end(t, start=0, folio=False):
    """End (after the colon) of a source citation beginning at `start`, or None.
    With `folio`, a bare folio reference counts too (an example's first line)."""
    m = SOURCE.match(t[start:]) or (FOLIO_SOURCE.match(t[start:]) if folio else None)
    return start + m.end() if m else None


def parts_for(p, role, start=0, folio=False):
    """Split a source paragraph into citation / quotation / comment parts."""
    t = p.text
    cut = citation_end(t, start, folio)
    if cut is None:
        return None
    lead, rest = split(p.segs, cut)
    q_end = len(t)
    v = VOICE.search(t, cut + 12)
    if v:
        q_end = v.start()
    quote, after = split(rest, q_end - cut)
    parts = [dict(r='cite', segs=lead), dict(r='quote', segs=quote)]
    if plain(after).strip():
        parts.append(dict(r='text', segs=after))
    return parts


def classify(p):
    small = dict(small=True) if p.small else {}
    t = p.text.strip()
    lead = len(p.text) - len(p.text.lstrip())
    if APPARATUS.match(t) or CONFIRMED.match(t):
        return dict(role='apparatus', parts=[dict(r='text', segs=p.segs)], **small)
    parts = parts_for(p, 'source', lead)
    if parts:
        return dict(role='source', parts=parts, **small)
    return dict(role='argument', parts=[dict(r='text', segs=p.segs)], **small)


def example_head(p, m):
    """Parts of an example's first paragraph: number, optional topic, citation, quotation."""
    t = p.text
    lead = len(t) - len(t.lstrip())
    e_end = lead + m.end()
    num, rest = split(p.segs, e_end)
    # A page marker before the number stays outside the number's badge.
    lead_pg = [x for x in num if x[0] == 'pg']
    num = [x for x in num if x[0] != 'pg']
    parts = ([dict(r='text', segs=lead_pg)] if lead_pg else []) + [dict(r='enum', segs=num)]
    body = Para(p.src, rest, p.style, p.small)
    bt = body.text
    # Volume II style: "1. אימא. ברכות פ"ז מ"ג: …" — a one- or two-word topic first.
    topic = re.match(r'^\s*([^\s.:]{1,12}(?:\s[^\s.:]{1,8})?(?:\(\?\))?)\.\s+(?=\S)', bt)
    if topic and citation_end(bt, topic.end()) is not None:
        tp, rest2 = split(body.segs, topic.end())
        parts.append(dict(r='topic', segs=tp))
        body = Para(p.src, rest2, p.style, p.small)
        bt = body.text
    sub = parts_for(body, 'source', len(bt) - len(bt.lstrip()), folio=True)
    if sub:
        parts += sub
    else:
        # Citation without a colon ("א) כיצד מעברין את הערים (עירובין פ"ה מ"א).")
        parts.append(dict(r='text', segs=body.segs))
    return parts


def supply_heading_numbers(out, entries):
    """". מר זוטרא" between "2. רב נחמן" and "4. רבי יודן": the OCR lost the 3.
    The number is supplied (shown as the edition's) from the printed contents
    entry, or when the neighbours at the same level are N and N+2."""
    def value(t):
        m = re.match(r'^(\d{1,3})\.\s', t)
        if m:
            return 'd', int(m[1])
        m = re.match(r'^([א-ת]{1,2})\.\s', t)
        return ('h', __import__('refs').number(m[1])) if m else None
    heads = [u for u in out if u['type'] == 'heading' and not u.get('approx')]
    text = [plain(u['segs']).strip() for u in heads]

    def neighbour(i, step):
        j = i + step
        while 0 <= j < len(heads):
            if heads[j]['level'] < heads[i]['level']:
                return None
            if heads[j]['level'] == heads[i]['level']:
                return value(text[j])
            j += step
        return None
    for i, u in enumerate(heads):
        if not re.match(r'^\.\s', text[i]):
            continue
        e = entries.get(u['entry'])
        m = e and re.match(r'^(\d{1,3}|[א-ת]{1,2})\.', e['caption'])
        if m:
            u['fix'] = m[1]
            continue
        prev, nxt = neighbour(i, -1), neighbour(i, 1)
        if prev and nxt and prev[0] == nxt[0] and nxt[1] == prev[1] + 2:
            u['fix'] = str(prev[1] + 1) if prev[0] == 'd' else number_label('h)', prev[1] + 1).rstrip(')')


SMALL_PX = 29   # letter height on the scans: body type 31-34 px, small type and notes 22-28


GAP_PX = 75     # white space above a line: 37-45 px between lines, ~110 for a blank line


def page_layout(slug, n):
    """Word paragraphs set in small type, and those printed after a blank line,
    from the scans (linesize.py). A body-size reading between two small lines is a
    mismatch. Returns (small, gap) as sets of Word paragraph indices."""
    cache = OUT / 'edition-data' / f'{slug}.layout.json'
    if not all((ROOT / 'data' / pdf / 'line_metrics.json').exists() for pdf in BOOKS[slug]['scans']):
        print(f'  {slug}: no line metrics (linesize.py): type size and blank lines not used')
        return set(), set()
    if cache.exists():
        metrics = {int(k): v for k, v in json.loads(cache.read_text()).items()}
    else:
        from linesize import paragraph_heights
        metrics = paragraph_heights(slug)
        cache.parent.mkdir(exist_ok=True)
        cache.write_text(json.dumps(metrics))
    size = [None] * n           # True small, False body, None unknown
    for i, (h, _) in metrics.items():
        size[i] = h < SMALL_PX
    known = [i for i in range(n) if size[i] is not None]
    small = set()
    for a, b, c in zip(known, known[1:], known[2:]):
        if size[b] or (size[a] and size[c]):
            small.add(b)
    if known and size[known[0]]:
        small.add(known[0])
    if len(known) > 1 and size[known[-1]]:
        small.add(known[-1])
    # Short paragraphs without a measurement take the type of the lines around them.
    for i in range(1, n - 1):
        if size[i] is None and i - 1 in small and i + 1 in small:
            small.add(i)
    gap = {i for i, (h, g) in metrics.items() if g is not None and g >= GAP_PX and h >= SMALL_PX}
    return small, gap


def build(slug):
    cfg = BOOKS[slug]
    docx, notes = load_docx(slug)
    entries = read_contents(slug)

    small, gap = page_layout(slug, len(docx))

    # Page in effect at the start of each Word paragraph, and printed page keys.
    paras, page_keys = [], Counter()
    for i, p in enumerate(docx):
        segs = segments(p)
        for s in segs:
            if s[0] == 'pg':
                page_keys[s[1]] += 1
                s.append(f'page-{s[1]}' + (f'-{page_keys[s[1]]}' if page_keys[s[1]] > 1 else ''))
        style = wstyle(p, 'p')
        if style.startswith('Heading') and i >= cfg['body_start']:
            style = ''      # Ben-Yehuda's heading styles: placed by the contents like any heading line
        paras.append(Para([i], segs, style, i in small))
        paras[-1].gap = i in gap

    # Word text of each paragraph without page-marker runs, for the builder's check.
    source = {str(i): raw(p.segs) for i, p in enumerate(paras)}
    start = cfg['body_start']
    front, body = paras[:start], paras[start:]
    # Title-page lines inside the body (volume II) keep their Word style and
    # are not joined: reflow() only joins unstyled paragraphs.
    if cfg.get('reflow', True):
        body = reflow(body)
    # "מסופקים:" run onto the end of the last sure example (chapter X): its own line.
    split_body = []
    for p in body:
        m = DOUBT_TAIL.search(p.text)
        if m and not p.style:
            before, after = split(p.segs, m.start())
            split_body += [Para(p.src, before, p.style, p.small), Para(p.src, after, p.style, p.small)]
            split_body[-2].gap = p.gap
        else:
            split_body.append(p)
    body = split_body

    def page_at_start(ps):
        pages, current = [], None
        for p in ps:
            first = next((s for s in p.segs if s[0] != 't' or s[1].strip()), None)
            if first and first[0] == 'pg':
                current = int(first[1])
            pages.append(current)
            for s in p.segs:
                if s[0] == 'pg':
                    current = int(s[1])
        return pages
    page_of = page_at_start(body)
    found, missing = match_headings(body, entries, page_of, cfg.get('page_slack', 1))

    # Split headings that run into their first paragraph.
    units = []
    head_at = {}
    absorbed = set()
    demoted = {}
    for k, (e, runs_on) in found.items():
        # The caption's second line printed as its own paragraph.
        nxt = body[k + 1] if k + 1 < len(body) else None
        if (not runs_on and nxt is not None and k + 1 not in found and 0 < len(letters(nxt.text)) < 40
                and letters(nxt.text) in letters(e['title']) and letters(nxt.text) not in letters(body[k].text)):
            absorbed.add(k + 1)
    for k, p in enumerate(body):
        if k in absorbed:
            units[-1].segs = units[-1].segs + [['t', ' ', 0]] + p.segs
            units[-1].src += p.src
            continue
        if k in found:
            e, runs_on = found[k]
            cut = heading_end(p.text, e)
            if e.get('line'):
                # The body's own wording of the heading, given in the contents file:
                # split there when it ends at a stop ("…, בבבלי; " + the discussion).
                k, seen, need = 0, 0, len(letters(e['line']))
                while k < len(p.text) and seen < need:
                    seen += bool(letters(p.text[k]))
                    k += 1
                tail = re.match(r'[^א-תA-Za-z]*?[.:;]', p.text[k:k + 4])
                if tail and len(p.text) - (k + tail.end()) > 12:
                    cut, runs_on = k + tail.end(), True
            if runs_on and cut < len(p.text) and letters(p.text[cut - 1:cut + 1]) == p.text[cut - 1:cut + 1]:
                # The caption would end inside a word: the paragraph only resembles
                # it ("משמות המסכות נזכר"). Anchor the entry here without splitting.
                demoted[len(units)] = e
                units.append(p)
                continue
            if runs_on and len(p.text) - cut > 12:
                h, rest = split(p.segs, cut)
                head_at[len(units)] = e
                units.append(Para(p.src, h, '', p.small))
                rest_p = Para(p.src, rest, '', p.small)
                units.append(rest_p)
                continue
            head_at[len(units)] = e
        units.append(p)

    # Contents entries the text lacks a heading line for: anchor them at their page.
    anchors = {k: [e] for k, e in demoted.items()}
    upages = page_at_start(units)
    placed = {e['id']: k for k, e in list(head_at.items()) + list(demoted.items())}
    floor = 0
    for e in entries:
        if e['id'] in placed:
            floor = placed[e['id']] + 1
            continue
        if e['first'] is None:
            continue
        k = next((k for k in range(floor, len(units)) if upages[k] is not None and upages[k] >= e['first']), None)
        if k is not None:
            anchors.setdefault(k, []).append(e)
            floor = k

    # Walk the body: headings, examples, paragraphs.
    out = []           # top-level units in reading order
    level = 1
    series = None      # (kind, last value) of the running example series
    example = None
    examples_in_run = []
    seen = {}
    doubtful = False   # inside the "מסופקים:" part of a list

    def close_example():
        nonlocal example
        if example is not None:
            examples_in_run.append(example)
        example = None

    def end_run():
        """After the last example of a series, a concluding paragraph is the argument again."""
        nonlocal examples_in_run
        if examples_in_run:
            last = examples_in_run[-1]
            for j, u in enumerate(last['body']):
                if j and u['type'] == 'p' and u['role'] == 'argument' and CONCLUSION.match(plain(u['parts'][0]['segs']).lstrip()):
                    moved = last['body'][j:]
                    del last['body'][j:]
                    at = next(i for i in range(len(out) - 1, -1, -1) if out[i] is last) + 1
                    out[at:at] = moved     # right after the example, before anything since
                    break
        examples_in_run = []

    def emit(u, p=None):
        # A blank line before body-size text ends the example: what follows is
        # the argument again (a remark on the series, or a new topic).
        if example is not None and p is not None and p.gap and not p.small and example['body']:
            close_example()
        box = example['body'] if example is not None else out
        # Small type running on after a variant reading is more of the apparatus.
        if (u['type'] == 'p' and u.get('small') and u['role'] == 'argument' and box
                and box[-1].get('role') == 'apparatus' and box[-1].get('small')):
            u['role'] = 'apparatus'
        box.append(u)

    for k, p in enumerate(units):
        for e in anchors.get(k, []):
            close_example(); end_run(); series = None; seen.clear()
            out.append(dict(type='heading', entry=e['id'], level=e['level'], approx=True, src=[], segs=[]))
            doubtful = False
            level = e['level']
        if p.style:
            close_example(); end_run(); series = None; seen.clear()
            if out and out[-1]['type'] == 'lines':
                out[-1]['lines'].append(dict(src=p.src, style=p.style, segs=p.segs))
            else:
                out.append(dict(type='lines', src=p.src, lines=[dict(src=p.src, style=p.style, segs=p.segs)]))
            continue
        if k in head_at:
            close_example(); end_run(); series = None; seen.clear()
            e = head_at[k]
            level = e['level']
            doubtful = False
            out.append(dict(type='heading', entry=e['id'], level=level, src=p.src, segs=p.segs))
            continue
        t = p.text.strip()
        if not t and not any(s[0] != 't' for s in p.segs):
            continue
        if (HEBREW_HEAD.match(t) and len(t) < (90 if series is None else 60) and ':' not in t[:-1]
                and not REFERENCE_HINT.search(t[3:])):
            close_example(); end_run()
            out.append(dict(type='heading', entry=None, level=level + 1, src=p.src, segs=p.segs))
            continue

        # A line that is only a tractate name heads that tractate's list (chapter X).
        if re.sub(r'^ב(?=\S{3})', '', t.rstrip(':').strip()) in TRACTATE_NAMES:
            close_example(); end_run(); series = None; seen.clear()
            doubtful = False
            out.append(dict(type='heading', entry=None, level=level + 1, src=p.src, segs=p.segs))
            continue

        # "מסופקים:" — the doubtful cases of a tractate's list follow, unnumbered,
        # each opening with its folio ("טז ב: דתנן …"); "שם:" repeats the folio.
        if DOUBT.match(t):
            close_example(); end_run(); series = None; seen.clear()
            out.append(dict(type='heading', entry=None, level=level + 2, label=True, src=p.src, segs=p.segs))
            doubtful = True
            continue
        if doubtful and (FOLIO_SOURCE.match(t) or t.startswith('שם:')) and not ENUM.match(t):
            close_example()
            example = dict(type='example', num='', src=p.src, head=example_head(p, re.match('', t)),
                           body=[], **({'small': True} if p.small else {}))
            out.append(example)
            continue

        # A short line set off by a blank line above: "ספרי זוטא", "חלוקת אותיות ותיבות מוטעית".
        if (p.gap and not p.small and len(t) < 50 and not TERMINAL.search(t) and not ENUM.match(t)
                and not t.endswith(('-', '־'))):
            close_example(); end_run(); series = None; seen.clear()
            out.append(dict(type='heading', entry=None, level=level + 1, src=p.src, segs=p.segs))
            continue

        # Example start: the next number of the running series, or a new series at 1.
        m = ENUM.match(t)
        if m and APPARATUS.match(t[m.end():]):
            m = None                              # numbered variant note: "ב) נטמאה נטמאה] …"
        if m:
            rest = t[m.end():]
            # A short numbered line without a source reference is a sub-heading
            # the contents does not list: "2. וי"ו שלפני תואר (בינוני) וסומך."
            k0, v0 = enum_value(m)
            # An uncited line that continues a ")" count is an example ("לו) צא והבא …");
            # "2." with a period is how sub-headings are numbered. A lost number on
            # a short line is a sub-heading too (". לית כאן" for "8. לית כאן").
            continues = bool(series and v0 is not None and series[0] == k0 and series[1] < v0 <= series[1] + 2
                             and k0.endswith(')'))
            short = len(t) < 70 if m['x'] is None else len(t) < 40
            implausible = v0 is not None and v0 > 150      # "711) נשים": a table row (p. 998)
            initials = re.match(r'^[א-ת]\.\s[א-ת]\.\s', t)      # "י. נ. אפשטיין, …" (a bibliography line)
            if (short and ':' not in t and not continues and not implausible and not initials
                    and not REFERENCE_HINT.search(rest)):
                close_example(); end_run(); series = None; seen.clear()
                out.append(dict(type='heading', entry=None, level=level + 1, src=p.src, segs=p.segs))
                continue
        if m:
            kind, value = enum_value(m)
            ok = False
            lost = kind == '?'
            misread = False
            head = example_head(p, m)
            cited = any(part['r'] == 'cite' for part in head)
            if lost:
                ok = series is not None           # number lost in OCR: ". אימא."
                kind = series[0] if ok else kind
                value = series[1] + 1 if ok else None
            elif value is not None:
                if series and series[0] == kind and series[1] < value <= series[1] + 3:
                    ok = True
                elif (series and series[0] == 'h)' and kind == 'd)'
                      and LOOKALIKE.get(m.group(0).strip()[:-1]) == series[1] + 1):
                    # ז) ח) ט) read as 1) 8) 0): the letter count goes on.
                    ok, misread, kind, value = True, True, series[0], series[1] + 1
                elif series and value == series[1] + 1 and kind.endswith(')') and series[0].endswith(')'):
                    ok, kind = True, series[0]    # ד) read as d) / δ) / 6) by the OCR
                elif value - 1 in seen.get(kind, ()):
                    ok = True                     # the count resumes after a nested list
                elif value == 1:
                    if series and series[0] == kind:
                        close_example(); end_run()
                    ok = True
                elif cited:
                    # "88. אימא. חולין פ"ב מ"ד: …" opens an example whatever the
                    # count says (the count drifts when OCR mangles a number), and
                    # so does "2) עירובין פ"א מ"ד: …" after a series of another kind.
                    ok = True
            if ok:
                close_example()
                series = (kind, value)
                seen.setdefault(kind, set()).add(value)
                example = dict(type='example', num=m.group(0).strip(), src=p.src,
                               head=head, body=[], **({'small': True} if p.small else {}))
                if lost or misread:   # the number the count requires, shown as supplied
                    next(x for x in example['head'] if x['r'] == 'enum')['fix'] = number_label(kind, value)
                out.append(example)
                continue
        # An example number fused onto the end of a discussion paragraph.
        if series and example is not None:
            nxt = series[1] + 1
            pattern = {'h)': r'[א-ת]{1,2}\)', 'd.': r'\d{1,3}\.', 'd)': r'\d{1,3}\)', 'l)': r'[a-e]\)'}.get(series[0])
            hit = None
            if pattern:
                for f in re.finditer(r'(?<=[.:;)\]])\s+(?=(' + pattern + r')\s)', p.text):
                    mm = ENUM.match(p.text[f.end():])
                    if mm and enum_value(mm)[1] == nxt:
                        hit = f
                        break
            if hit:
                before, after = split(p.segs, hit.start())
                bp = Para(p.src, before, p.style, p.small)
                emit(dict(type='p', src=p.src, **classify(bp)))
                ap = Para(p.src, after, p.style, p.small)
                at = ap.text
                mm = ENUM.match(at.lstrip())
                close_example()
                series = (series[0], nxt)
                example = dict(type='example', num=mm.group(0).strip(), src=p.src, split=True,
                               head=example_head(ap, mm), body=[], **({'small': True} if p.small else {}))
                out.append(example)
                continue
        emit(dict(type='p', src=p.src, **classify(p)), p)
    close_example(); end_run()

    for u in out:
        if u['type'] == 'heading':
            u['segs'] = strip_page_marker_space(u['segs'])
    supply_heading_numbers(out, {e['id']: e for e in entries})

    # Footnotes: printed number and Word segments.
    note_out = {}
    for key, n in notes.items():
        if key in ('-1', '0'):
            continue
        ps = n.findall(W + 'p')
        segs = [segments(q, skip_label=True) for q in ps]
        note_out[key] = dict(segs=segs, raw=''.join(raw(x) for x in segs))

    scans = scan_map(cfg['scans'], cfg.get('page_breaks'))
    result = dict(slug=slug, title=cfg['title'], imprint=cfg.get('imprint', ''), contents=entries,
                  front=[dict(src=p.src, style=p.style, segs=p.segs) for p in front],
                  units=out, notes=note_out, scans=scans,
                  source_text=source)
    stats = Counter(u['type'] for u in out)
    roles = Counter(u.get('role') for u in out if u['type'] == 'p')
    inner = Counter(v.get('role') for u in out if u['type'] == 'example' for v in u['body'])
    print(f'{slug}: {len(docx)} Word paragraphs -> {len(body)} after joining printed lines; {len(small)} in small type')
    print(f'  headings {stats["heading"]} ({sum(1 for u in out if u["type"]=="heading" and u.get("approx"))} anchored by page only), '
          f'examples {stats["example"]}, top-level paragraphs {stats["p"]} {dict(roles)}, inside examples {dict(inner)}')
    unplaced = [e['caption'] for e in missing if e['first'] is None]
    if missing:
        print('  contents entries without a heading line:', ', '.join(e['caption'] for e in missing))
    if unplaced:
        print('  NOT PLACED:', unplaced)
    (OUT / 'edition-data').mkdir(exist_ok=True)
    path = OUT / 'edition-data' / f'{slug}.structure.json'
    path.write_text(json.dumps(result, ensure_ascii=False), 'utf8')
    return result


def scan_map(sources, page_breaks=None):
    """Printed page -> [(scan id, PDF page index)] from the OCR page mapping."""
    pages = {}
    if page_breaks:     # a text paged against the scans: [{pdf_page, page}, …]
        for b in json.loads((OUT / page_breaks).read_text('utf8'))['page_breaks']:
            pages.setdefault(str(b['page']), []).append([sources[0], int(b['pdf_page'])])
        return pages
    for source in sources:
        data = json.loads(next(OUT.glob(source + '*_ocr.json')).read_text('utf8'))
        for i, row in sorted(data.items(), key=lambda kv: int(kv[0])):
            if row.get('page') is not None:
                pages.setdefault(str(row['page']), []).append([source, int(i)])
    return pages


if __name__ == '__main__':
    for slug in sys.argv[1:] or BOOKS:
        build(slug)
