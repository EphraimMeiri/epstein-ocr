"""Create conservative evidence-only offsets for the Epstein Amoraim DOCX.

Offsets are Python character offsets into concatenated w:t text for each
direct body w:p. The source DOCX is read only; parallel tables are untouched.
"""
import json
import re
import sys
from pathlib import Path
from zipfile import ZipFile

from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "out" / "38176_mevoot_latsifrut_haamoraim.docx"
OUTPUT = ROOT / "scripts" / "epstein_amoraim.json"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

EXAMPLE = re.compile(
    r"(?:למשל|לדוגמ(?:א|ה|ות)|כגון|דוגמת|ראיה לכך|"
    r"וכבר אמרו|כמו שאמר|כמו שנאמר|כמו שמפורש|"
    r"כך הוא אומר|נסח אותן)"
)
HEBREW = re.compile(r"[א-ת]")
REF = re.compile(r"(?:\d+\s*[אב]|ע\"[אב]|ע" + '"' + r"[אב])")
SOURCE_LINE = re.compile(
    r"^\s*(?:(?:בבלי|בירוש(?:למי)?|בירוש')\s*)?[א-ת]{1,4}\s+[אב]"
    r"(?:\s*[–—-]\s*[אב])?\s*[:.]\s*"
)
SOURCE_CONTEXT = re.compile(
    r"(?:עמ(?:'|׳|״)\s*[\dא-ת]+[^:]{0,45}|נ[\"״׳]?צ|נ[\"״׳]?ס|"
    r"(?:בירושלמי|בירוש'|במשנה|בברייתא|בתוספתא|בגמרא)[^:]{0,80}|"
    r"עי\"א|מספר\s+(?:באגרתו|במכתבו|באגרת)[^:]{0,12}|כותב\s+במכתב[^:]{0,35}|"
    r"[א-ת]{2,8}\s+[א-ת]{1,3}\s+ע\"[אב][^:]{0,35}|"
    r"[א-ת]{1,5}\s+פ[א-ט]י?\s+[א-ת]{1,4}\s+סע\"[אב][^:]{0,45})\s*:\s*"
)
SPLIT = re.compile(r"(?<=[.!?׃])\s+|(?<=;)\s+")
QUALIFICATION = re.compile(
    r"\s+(?:כלומר|משמע|זאת אומרת|וזה מורה|וא\"כ|ואם כן|ונראה|ומכאן|ולפיכך)\b"
)
ANALYSIS_TURN = re.compile(
    r"\s+(?:–\s*(?:הכל|ציטט|לקוח|הועבר)|וכך הוא סדר|וכך הדבר|"
    r"הכל לקוח|זאת אומרת|כלומר|ומשמע|מכאן|וזה מורה|ונראה|"
    r"ישיבת\s+[^ ]+\s+קמה אפוא|–\s*חוזרים|–\s*הם מקוריים|"
    r"ואומר הרמב\"ן|הרש\"ש|ובאמת הלא|אבל הספרדי|אבל בנ\"ס|אבל גם כאן|"
    r"נראה אפוא|כך הפך ושינה|"
    r"–\s*הדבר נעשה|והדבר נעשה)"
)


def paragraph_text(p):
    return "".join(t.text or "" for t in p.iter(W + "t"))


def label_evidence(value):
    value = re.sub(r"\s+", " ", value).strip(" \t\r\n:;,.–—-")
    if len(value) > 64:
        value = value[:61].rsplit(" ", 1)[0] + "…"
    return "עדות: " + value


def evidence_end(fragment, cue_end=0):
    tail = fragment[cue_end:]
    stops = [m.start() + cue_end for pattern in (QUALIFICATION, ANALYSIS_TURN) for m in pattern.finditer(tail)]
    return min(stops) if stops else len(fragment.rstrip())


def add_sentence(text, a, b, out):
    frag = text[a:b]
    left = len(frag) - len(frag.lstrip())
    right = len(frag.rstrip())
    a += left
    b = a + right - left
    frag = text[a:b]
    if len(frag) < 45 or not HEBREW.search(frag):
        return

    cue = EXAMPLE.search(frag)
    if cue:
        # Keep the author's cue and surrounding claim visible; annotate only
        # the example material that follows it.
        start = a + cue.end()
        while start < b and text[start] in " \t:־–—-":
            start += 1
        end = a + evidence_end(frag, cue.end())
        if end - start >= 7:
            out.append([start, end, label_evidence(text[start:end])])
        return

    source = SOURCE_LINE.match(frag)
    if source:
        start = a + source.start()
        end = a + evidence_end(frag)
        if end > start:
            out.append([start, end, label_evidence(text[start:end])])
        return

    # Source locators embedded in prose often introduce a block of quoted
    # evidence without words such as "for example". Keep only the text after
    # the locator colon. Ignore editorial parentheticals after an edition tag.
    contexts = list(SOURCE_CONTEXT.finditer(frag))
    if contexts:
        for match in contexts:
            start = a + match.end()
            while start < b and text[start] in " \t:־–—-":
                start += 1
            if start < b and text[start] == "(":
                # In the appendix, the editor's gloss precedes the quoted
                # witness and itself ends at a second colon.
                if not re.search(r"נ[\"״׳]?צ", frag):
                    continue
                close = re.search(r"\):|:\)", frag[match.end():])
                if close:
                    start = a + match.end() + close.end()
            end = a + evidence_end(frag, match.end())
            if end - start >= 12:
                out.append([start, end, label_evidence(text[start:end])])
        return

    # Compact enumerated parallels with multiple explicit folio references.
    if len(REF.findall(frag)) >= 2 and len(frag) < 260 and re.match(r"^\s*(?:\d+[.)]|[א-ת][.)])", frag):
        start = a + len(frag) - len(frag.lstrip())
        out.append([start, b, label_evidence(text[start:b])])


def spans(text, in_body_range):
    if not in_body_range or len(text.strip()) < 45 or not HEBREW.search(text):
        return []
    if text.strip().startswith("[") and len(text.strip()) < 180:
        return []
    out = []
    cursor = 0
    for match in SPLIT.finditer(text):
        add_sentence(text, cursor, match.start(), out)
        cursor = match.end()
    add_sentence(text, cursor, len(text), out)
    # Recover full groups of parallel witness text that continue across
    # sentence punctuation after a source locator. Editorial turns stop the
    # interval; all intervening source text remains one evidence disclosure.
    context_ranges = []
    for match in SOURCE_CONTEXT.finditer(text):
        start = match.end()
        while start < len(text) and text[start] in " \t:־–—-":
            start += 1
        if start < len(text) and text[start] == "(":
            if not re.search(r"נ[\"״׳]?צ", text):
                continue
            close = re.search(r"\):|:\)", text[match.end():])
            if close:
                start = match.end() + close.end()
        end = evidence_end(text, match.end())
        if end - start >= 12:
            context_ranges.append([start, end, label_evidence(text[start:end])])
    if context_ranges:
        out = [item for item in out if not any(item[0] < b and item[1] > a for a, b, _ in context_ranges)]
        out.extend(context_ranges)
    return out


def resolve_overlaps(text, found):
    """Sort spans and merge only overlapping or touching evidence intervals."""
    ordered = sorted(found, key=lambda item: (item[0], item[1]))
    merged = []
    for a, b, _label in ordered:
        if a < 0 or b > len(text) or a >= b:
            raise ValueError(f"Invalid evidence interval {a}:{b} for text length {len(text)}")
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
            merged[-1][2] = label_evidence(text[merged[-1][0]:merged[-1][1]])
        else:
            merged.append([a, b, label_evidence(text[a:b])])
    for previous, current in zip(merged, merged[1:]):
        if current[0] < previous[1]:
            raise ValueError(f"Unresolved overlapping evidence intervals: {previous}, {current}")
    return merged


def main():
    if not SOURCE.exists():
        raise FileNotFoundError(SOURCE)
    with ZipFile(SOURCE) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    direct = [child for child in body if child.tag == W + "p"]
    # Analyze the continuous analytical prose in parts I–III. Part IV is a
    # textual apparatus dominated by short lemma/variant notes.
    start = next(i for i, p in enumerate(direct) if "הבבלי (פתיחת המחבר)" in paragraph_text(p))
    stop = next(i for i, p in enumerate(direct) if "חלק ד' (דקדוקי ירושלמי)" in paragraph_text(p))
    annotations = {}
    ranges = [(start, stop), (7825, 7829), (7885, 7949)]
    for range_start, range_stop in ranges:
      for i in range(range_start, range_stop):
        p = direct[i]
        style = p.find(f"{W}pPr/{W}pStyle")
        if style is not None and style.get(W + "val", "").startswith("Heading"):
            continue
        text = paragraph_text(p)
        found = spans(text, True)
        if i == 7828:
            # The first illustration is an author's generalization; leave it
            # visible. Only the following list of concrete tractate examples
            # is evidence to fold.
            found = [item for item in found if "ב\"ק פ\"ו" in text[item[0]:item[1]] or "ב" + '"' + "מ פ\"ז" in text[item[0]:item[1]]]
        # In the appendix's explicit version by version argument, a paragraph
        # immediately following a bare נ"ס/נ"צ label is the quoted witness.
        if 7885 <= i < 7949 and paragraph_text(direct[i - 1]).strip() in {'נ"ס', 'נ"צ'} and len(text.strip()) >= 45:
            found = [[0, len(text), label_evidence(text)]]
        found = resolve_overlaps(text, found)
        if found:
            annotations[str(i)] = found
    OUTPUT.write_text(json.dumps(annotations, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if "--review" in sys.argv:
        keys = sorted(map(int, annotations))
        if len(keys) > 30:
            keys = [keys[round(k * (len(keys) - 1) / 29)] for k in range(30)]
        for i in keys:
            text = paragraph_text(direct[i])
            print(i, [(text[a:b], label) for a, b, label in annotations[str(i)]])
    print(f"direct body paragraphs: {len(direct)}; evidence paragraphs: {len(annotations)}; output: {OUTPUT}")


if __name__ == "__main__":
    main()
