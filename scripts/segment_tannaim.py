"""Build chapter-aware claim/evidence annotations for the Tannaim introduction.

Evidence blocks are conservative paragraph-level spans: numbered examples and
source-led citations are folded, while headings, argument, and qualifications
remain visible. Offsets address the exact concatenation of descendant w:t.
"""
from collections import Counter
import json
import re
from pathlib import Path
from zipfile import ZipFile

from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "out" / "37790_mevoot_latsifrut_hatannaim.new.docx"
OUTPUT = ROOT / "scripts" / "epstein_tannaim.json"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# Explicit source/example paragraph forms found throughout this edition.
ENUM = re.compile(r"^(?:\[?\d{1,3}\]?\s*[.)]|[א-ת]\s*[.)]|[א-ת]\))\s*")
SOURCE_LEAD = re.compile(
    r"^(?:שם\b|משנה\b|תוספתא\b|ירוש['׳״]?\b|בבלי\b|ספרי\b|ספרא\b|"
    r"מכילתא\b|ברייתא\b|ב(?:פ|מ)\s*[א-ט׳״']|פ\s*[א-ט׳״']+\s*מ\s*[א-ט׳״']|"
    r"(?:שמות|ויקרא|במדבר|דברים|בראשית)\s+[א-ת0-9])"
)
SOURCE_DENSE = re.compile(
    r"(?:פ\s*[א-ט׳״']+\s*מ\s*[א-ט׳״']|פ"  # tractate chapter/mishnah refs
    r"[א-ט׳״']+\s*מ[א-ט׳״']|\b(?:בבלי|ירושלמי|תוספתא|משנה|ספרי|ספרא|מכילתא)\b)"
)
ROMAN_HEADING = re.compile(r"^(?:\[\d+\])?\s*[IVXLC]+\.\s+.+$")
HEBREW_HEADING = re.compile(r"^[א-ת]\.\s+.{1,65}$")
QUALIFICATION = re.compile(
    r"^(?:אבל|אולם|אמנם|אף על פי|אעפ['׳]|מכל מקום|לפי שעה|אפשר ש|"
    r"ונראה ש|נראה ש|אולי|אלא ש|אין ספק ש|קרוב ל|יש לומר ש)"
)
LEAD_IN = re.compile(r"(?:דוגמאות|דוגמות|כגון|ראיות|הרי דוגמה|ונביא|נביא כמה|להלן נראה)")
CUE = re.compile(r"(?:למשל|כגון|כדוגמת|לדוגמה|דוגמת|דוגמאות?:)")
CONCLUSION = re.compile(
    r"(?:אבל|אולם|אך|אלא גם|לא הזכירוהו|נחלקו כבר|נמצא ש|נמצא אפוא|מכאן ש|מכאן|ומכאן|יוצא ש|יוצא אפוא|"
    r"ולכן|לפיכך|על כן|הרי לנו|הרי זה|כל אלה מוכיחים|כל זה מוכיח|"
    r"מוכח ש|מסתבר ש|ברור ש|למדנו ש|וא\"כ|א\"כ|אם כן|ומכיון ש|ומכיוון ש)"
)
TRACTATE = (
    r"ברכות|שבת|עירובין|פסחים|שקלים|יומא|סוכה|ביצה|ראש.?השנה|תענית|מגילה|"
    r"מועד.?קטן|חגיגה|יבמות|כתובות|נדרים|נזיר|סוטה|גיטין|קידושין|בבא.?קמא|"
    r"בבא.?מציעא|בבא.?בתרא|סנהדרין|מכות|שבועות|עבודה.?זרה|הוריות|זבחים|מנחות|"
    r"חולין|בכורות|ערכין|תמורה|כריתות|מעילה|תמיד|מדות|קנים|כלים|אהלות|נגעים|"
    r"פרה|מקואות|עוקצין|מעשר.?שני|מעשרות|תרומות|שביעית|כלאים|חלה|ערלה|ביכורים|"
    r"ידים|עדיות|אבות"
)
BAVLI_REF = re.compile(
    rf"(?:בבלי\s+)?(?:ב['\"׳״]?[קמבת]|{TRACTATE})\s+"
    r"(?:פ[א-ט׳״']{1,5}\s*מ[א-ט׳״']{1,5}|[אב](?![א-ת]))"
)
CITATION_REF = re.compile(
    rf"(?:{TRACTATE})\s+פ[א-ט׳״'\"]{{1,5}}(?:\s*מ?[א-ט׳״'\"]{{1,5}})?"
    r"|(?:נדבה|חובה|דיבורא|פרשתא|פרשה|פיס['׳])\s+[א-ת׳״']{1,8}"
)


def p_text(p):
    return "".join(t.text or "" for t in p.iter(W + "t"))


def p_style(p):
    node = p.find(f"{W}pPr/{W}pStyle")
    return node.get(W + "val", "") if node is not None else ""


def is_evidence(text):
    s = text.strip()
    if not s or QUALIFICATION.match(s):
        return False
    if HEBREW_HEADING.match(s) or ROMAN_HEADING.match(s):
        return False
    if CITATION_REF.match(s):
        return True
    if ENUM.match(s):
        # A numbered heading or argumentative point stays in the visible
        # claim layer; fold enumerated items only when the paragraph itself
        # contains source language or quoted primary text.
        if len(s) < 45:
            return False
        return bool(SOURCE_DENSE.search(s) or (s.count("״") >= 2 and re.search(r"\([^)]{1,90}\)\s*[.:;]?\s*$", s)))
    if SOURCE_LEAD.match(s) and len(s) >= 35:
        return True
    # Quoted primary text followed by a parenthetical location is a common
    # stand-alone evidence unit in Epstein's argument.
    return len(s) >= 55 and SOURCE_DENSE.search(s) and s.count("״") >= 2 and bool(re.search(r"\([^)]{1,90}\)\s*[.:;]?\s*$", s))


def evidence_start(text):
    """Keep a numbered claim visible when its supporting examples follow it."""
    lead = re.match(r"^\s*\d+\.\s+", text)
    if lead:
        nested = re.search(r"(?:^|\s)(?:[א-ת]\)|\d+\))\s+", text[lead.end():])
        if nested and nested.start() > 0:
            return lead.end() + nested.start() + len(nested.group(0)) - len(nested.group(0).lstrip())
    return 0


def evidence_label(text, start, end):
    excerpt = " ".join(text[start:end].split())
    full = excerpt
    if len(excerpt) > 72:
        excerpt = excerpt[:72].rsplit(" ", 1)[0].rstrip(" ,;:־—")
    if len(full) > len(excerpt):
        excerpt += "…"
    return f"עדויות: {excerpt}"


def cue_spans(text):
    """Find embedded example spans and stop before an authorial conclusion."""
    result = []
    cues = list(CUE.finditer(text))
    for cue in cues:
        start = cue.start()
        if continuation_cue(text) and cue.start() == cues[-1].start():
            continue
        around = text[max(0, start - 24):cue.end()]
        after = text[cue.end():].lstrip()
        if re.search(r"(?:על|ב)\s*$", around) and re.match(r"(?:אלו|אלה|זה|זו)\b", after):
            continue
        if re.match(r"(?:אלו|אלה)\b", after) and not SOURCE_DENSE.search(after[:100]):
            continue
        next_cue = CUE.search(text, cue.end())
        limit = next_cue.start() if next_cue else len(text)
        end = limit
        conclusion = CONCLUSION.search(text, cue.end(), limit)
        if conclusion:
            end = conclusion.start()
        else:
            # A new sentence after the cited example is a safe default boundary.
            stop = re.search(r"[.!?׃]\s+", text[cue.end():limit])
            if stop:
                end = min(end, cue.end() + stop.end() - 1)
        if end > start:
            result.append((start, end, evidence_label(text, start, end)))
    return result


def continuation_cue(text):
    """A trailing example cue introduces evidence in following paragraphs."""
    cues = list(CUE.finditer(text))
    if not cues:
        return False
    cue = cues[-1]
    tail = text[cue.end():]
    if re.fullmatch(r"\s*(?:\([^)]*\)\s*)?[:־–—]?\s*", tail):
        return True
    return bool(re.search(r"(?:הרשימה|הדוגמאות|המקבילות)\b.{0,50}:\s*$", text[cue.start():]))


def citation_run_spans(text):
    """Select consecutive Bavli/source citations while leaving conclusions out."""
    refs = list(BAVLI_REF.finditer(text))
    if len(refs) < 2:
        return []
    clusters = []
    cluster = [refs[0]]
    for ref in refs[1:]:
        conclusion_between = CONCLUSION.search(text, cluster[-1].end(), ref.start())
        if ref.start() - cluster[-1].end() <= 180 and not conclusion_between:
            cluster.append(ref)
        else:
            if len(cluster) >= 2:
                clusters.append(cluster)
            cluster = [ref]
    if len(cluster) >= 2:
        clusters.append(cluster)
    spans = []
    for cluster in clusters:
        start, end = cluster[0].start(), cluster[-1].end()
        conclusion = CONCLUSION.search(text, start, end)
        if conclusion:
            end = conclusion.start()
        spans.append((start, end, evidence_label(text, start, end)))
    return spans


def paragraph_spans(text):
    """Return reviewed-style evidence spans, preserving claim text around them."""
    spans = cue_spans(text)
    spans += citation_run_spans(text)
    if not spans and is_evidence(text):
        start = evidence_start(text)
        if start < len(text):
            spans.append((start, len(text), evidence_label(text, start, len(text))))
    # Merge overlap from the cue and citation detectors, retaining a concrete label.
    spans.sort(key=lambda item: (item[0], item[1]))
    merged = []
    for start, end, label in spans:
        if merged and start < merged[-1][1]:
            old_start, old_end, old_label = merged[-1]
            merged[-1] = (old_start, max(old_end, end), old_label)
        else:
            merged.append((start, end, label))
    return merged


def is_heading(text, style):
    return style.lower().startswith(("heading", "title")) or ROMAN_HEADING.match(text.strip()) or HEBREW_HEADING.match(text.strip())


def continue_evidence(texts, styles, chapters, active_flags, initial):
    """Expand a trailing example cue through the ensuing source list."""
    spans = {}
    for lead, text in enumerate(texts):
        if not active_flags[lead] or not continuation_cue(text):
            continue
        chapter = chapters[lead]
        for idx in range(lead + 1, min(len(texts), lead + 31)):
            candidate = texts[idx].strip()
            if not active_flags[idx] or chapters[idx] != chapter or is_heading(texts[idx], styles[idx]):
                break
            if not candidate or QUALIFICATION.match(candidate) or CONCLUSION.match(candidate):
                break
            if not (is_evidence(candidate) or SOURCE_DENSE.search(candidate) or BAVLI_REF.search(candidate)
                    or CITATION_REF.search(candidate)
                    or ENUM.match(candidate) or candidate.startswith(("[", "׳״"))):
                break
            span_end = len(texts[idx])
            conclusion = CONCLUSION.search(texts[idx])
            if conclusion:
                span_end = conclusion.start()
            if span_end > 0:
                label = evidence_label(texts[idx], 0, span_end)
                spans.setdefault(idx, []).append((0, span_end, label))
            if conclusion:
                break
    # Merge continuation evidence with within-paragraph evidence, preserving
    # disjoint claim text and preferring the more specific source label.
    for idx, additions in spans.items():
        combined = sorted(initial.get(idx, []) + additions, key=lambda x: (x[0], x[1]))
        merged = []
        for start, end, label in combined:
            if merged and start < merged[-1][1]:
                a, b, old = merged[-1]
                merged[-1] = (a, max(b, end), old)
            else:
                merged.append((start, end, label))
        initial[idx] = merged
    return initial


def main():
    with ZipFile(SOURCE) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    paragraphs = body.findall(W + "p")  # absolute direct w:body/w:p indices

    chapter = "מבואות לספרות התנאים"
    in_main_text = False
    texts, styles, chapters, active_flags = [], [], [], []
    for p in paragraphs:
        text, style = p_text(p), p_style(p)
        if style.lower().startswith(("heading", "title")) and text.strip():
            chapter = text.strip()
            if "מבוא למשנה" in text or "מבוא לתוספתא" in text:
                in_main_text = True
        elif ROMAN_HEADING.match(text.strip()) or HEBREW_HEADING.match(text.strip()):
            chapter = text.strip()
        texts.append(text)
        styles.append(style)
        chapters.append(chapter)
        active_flags.append(in_main_text)
    # Put paragraph-specific [start,end,label] evidence ranges in the JSON.
    spans_by_index = {}
    for idx, text in enumerate(texts):
        if not active_flags[idx]:
            continue
        if styles[idx].lower().startswith(("heading", "title")):
            continue
        spans = paragraph_spans(text)
        if spans:
            spans_by_index[idx] = spans
    spans_by_index = continue_evidence(texts, styles, chapters, active_flags, spans_by_index)
    result = {str(idx): [[a, b, label] for a, b, label in spans]
              for idx, spans in sorted(spans_by_index.items()) if spans}

    # Validate every range against the actual joined text and round-trip source.
    for key, spans in result.items():
        text = texts[int(key)]
        assert all(0 <= a < b <= len(text) for a, b, _ in spans)
        cursor, reconstructed = 0, []
        for a, b, _ in spans:
            reconstructed.extend((text[cursor:a], text[a:b]))
            cursor = b
        reconstructed.append(text[cursor:])
        assert "".join(reconstructed) == text
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"source paragraphs: {len(paragraphs)}; annotated paragraphs: {len(result)}; evidence spans: {sum(map(len, result.values()))}")
    by_section = Counter(chapters[int(i)] for i in result)
    print(f"heading contexts represented: {len(by_section)}")
    # Deterministic sample spread across the whole text, plus cue/citation cases.
    keys = sorted(map(int, result))
    sample_ids = {keys[min(len(keys)-1, (len(keys) * decile) // 10)] for decile in range(10)} if keys else set()
    cue_keys = [key for key in keys if cue_spans(texts[key])]
    citation_keys = [key for key in keys if citation_run_spans(texts[key])]
    for candidates in (cue_keys, citation_keys):
        if candidates:
            sample_ids.update(candidates[min(len(candidates)-1, (len(candidates)*d)//4)] for d in range(4))
            sample_ids.update((candidates[0], candidates[-1]))
    if keys:
        sample_ids.update((keys[0], keys[-1]))
    for idx in sorted(sample_ids):
        for a, b, label in paragraph_spans(texts[idx]):
            preview = " ".join(texts[idx][a:b].split())[:115]
            print(f"sample {idx} [{label}]: {preview}")


if __name__ == "__main__":
    main()
