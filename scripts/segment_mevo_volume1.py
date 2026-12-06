"""Build evidence-only editorial spans for Mevo leNusach, vol. 1.

Offsets are Python character offsets into the concatenation of direct-body w:t
nodes. Includes printed page 508 through its final body paragraph.
The rules use the volume's numbered source-example conventions, citation
openers, paragraph continuation patterns, and explicit reviewed corrections.
"""
import json
import re
from pathlib import Path
from zipfile import ZipFile

from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "out" / "33109-33110_mavo_lenusach_hamishna.new.docx"
OUTPUT = ROOT / "scripts" / "mevo_volume1.json"
FIRST, STOP = 583, 5137  # include printed page 508 through paragraph 5136
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# Hand-reviewed anchor paragraphs from the beginning, middle, and end of the
# assigned range. The first group confirms numbered citations and their
# multi-paragraph continuations; the later groups check explanatory prose,
# mixed argument/evidence paragraphs, and headings.
REVIEWED = {583, 584, 585, 595, 602, 617, 618, 619, 620, 845, 846,
            856, 857, 862, 863, 864, 1320, 1321, 1322, 1323, 1325,
            1342, 1343, 1626, 1627, 1833, 1837, 2369, 2382, 2668,
            2678, 4298, 4299, 4302, 4314, 4315, 4317, 4974, 4979,
            4981, 4993, 5124}

# Explicit overrides use absolute direct-body indexes. Values are 'heading',
# 'example', or 'argument'; inline examples are represented by [start,end,label].
OVERRIDES = {
    583: "heading", 845: "heading", 856: "heading", 1833: "heading",
    1850: "heading", 2369: "heading", 2487: "heading", 2566: "heading",
    2589: "heading", 2653: "heading", 2668: "heading", 2678: "heading",
    4298: "heading", 4314: "heading",
}

HEADING = re.compile(r"^\s*(?:\d+(?:[\u05d0-\u05ea])?\.|[\u05d0-\u05ea](?:\d+)?\.)\s+[^:?]{1,100}$")
EXAMPLE_OPEN = re.compile(r"^\s*(?:\d{1,3}\s*[.)]|[.]\s*)\s*.{1,100}[:?]")
CITATION_OPEN = re.compile(
    r"^\s*(?:\u05d9\u05e8\u05d5\u05e9|\u05d1\u05d1\u05dc\u05d9|\u05ea\u05d5\u05e1|\u05e1\u05e4\u05e8\u05d9|\u05e1\u05e4\u05e8\u05d0|\u05de\u05db\u05d9\u05dc\u05ea\u05d0|"
    r"\u05d1\u05e8\u05db\u05d5\u05ea|\u05e9\u05d1\u05ea|\u05e2\u05d9\u05e8\u05d5\u05d1\u05d9\u05df|\u05e4\u05e1\u05d7\u05d9\u05dd|\u05d9\u05d5\u05de\u05d0|\u05e1\u05d5\u05db\u05d4|\u05db\u05dc\u05d0\u05d9\u05dd|"
    r"\u05ea\u05e8\u05d5\u05de\u05d5\u05ea|\u05e0\u05d3\u05e8\u05d9\u05dd|\u05db\u05ea\u05d5\u05d1\u05d5\u05ea|\u05d1\u05d1\u05d0|\u05e7\u05d9\u05d3\u05d5\u05e9\u05d9\u05df|\u05e0\u05d6\u05d9\u05e8|\u05de\u05d2\u05d9\u05dc\u05d4|\u05e9\u05d1\u05d5\u05e2\u05d5\u05ea|\u05d7\u05d5\u05dc\u05d9\u05df)"
)
ARGUMENT_START = re.compile(
    r"^\s*(?:\u05db\u05dc\u05d5\u05de\u05e8|\u05e4\u05d9\u05e8\u05d5\u05e9|\u05d5\u05e4\u05d9\u05e8\u05d5\u05e9\u05d5|\u05d5\u05db\u05df|\u05d0\u05d1\u05dc|\u05d5\u05d0\u05d5\u05dc\u05dd|\u05d0\u05dc\u05d0|\u05d4\u05e8\u05d9|\u05de\u05db\u05d0\u05df|\u05d1\u05de\u05e7\u05d5\u05dd|\u05d6\u05d4\u05d5|\u05db\u05da|\u05d1\u05de\u05e9\u05e0\u05d4|\u05d4\u05d1\u05e8\u05d9\u05d9\u05ea\u05d0|\u05d4\u05d9\u05e8\u05d5\u05e9|\u05d4\u05d5\u05d0 \u05de\u05e0\u05d9\u05d7|\u05e0\u05e8\u05d0\u05d4|\u05e8\u05d1\u05d9|\u05d3\u05d1\u05d9|\u05d0\u05dd \u05db\u05df|\u05d5\u05d0\u05dd|\u05d0\u05de\u05e0\u05dd|\u05d5\u05d0\u05e9\u05e8|\u05de\u05d9\u05df|\u05e8\u05d9\u05d1\u05de|\u05e8\u05e9\u05d9|\u05de\u05d0\u05d9\u05e8\u05d9)"
)
CLAIM_TAIL = re.compile(r"(?:^|[.!?;]\s+|\s+)(?:\u05db\u05dc\u05d5\u05de\u05e8|\u05d4\u05d7\u05d5\u05de\u05e9 \u05d4\u05d5\u05d0|\u05d4\u05d5\u05d0 \u05e2\u05db\u05e9\u05d9\u05d5|\u05e4\u05d9\u05e8\u05d5\u05e9 \u05d4\u05d5\u05d0|\u05d6\u05d4\u05d5 \u05e4\u05d9\u05e8\u05d5\u05e9|\u05d5\u05e2\u05dc \u05db\u05df|\u05d5\u05de\u05db\u05d0\u05df|\u05d5\u05d0\u05d9\u05df \u05e1\u05e4\u05e7|\u05d5\u05d3\u05d0\u05d9|\u05d5\u05d0\u05dd \u05db\u05df|\u05de\u05db\u05d9\u05d5\u05df|\u05d5\u05d6\u05d5|\u05d5\u05d6\u05d4|\u05d5\u05dc\u05e4\u05d9 \u05d6\u05d4|\u05d5\u05dc\u05db\u05df)")
INLINE_INTRO = re.compile(r"(?:\u05db\u05de\u05d5|\u05db\u05d2\u05d5\u05df|\u05dc\u05de\u05e9\u05dc)\s*[:?]\s*")
EMBEDDED_SOURCE = re.compile(r"([\u05d0-\u05ea]{2,15}\s+(?:[\u05d0-\u05ea]{1,3}\s+[\u05d0\u05d1]|\u05e4[\u05f4\"]\s*[\u05d0-\u05d8])[:?])")
TRACTATE = r"(?:\u05d1\u05e8\u05db\u05d5\u05ea|\u05e9\u05d1\u05ea|\u05e2\u05d9\u05e8\u05d5\u05d1\u05d9\u05df|\u05e4\u05e1\u05d7\u05d9\u05dd|\u05d9\u05d5\u05de\u05d0|\u05e1\u05d5\u05db\u05d4|\u05db\u05dc\u05d0\u05d9\u05dd|\u05ea\u05e8\u05d5\u05de\u05d5\u05ea|\u05e0\u05d3\u05e8\u05d9\u05dd|\u05db\u05ea\u05d5\u05d1\u05d5\u05ea|\u05d1\u05d1\u05d0|\u05d1[\u05f4\"]?[\u05e7\u05de\u05d1]|\u05e2[\u05f4\"]?\u05d6|\u05e7\u05d9\u05d3\u05d5\u05e9\u05d9\u05df|\u05e0\u05d6\u05d9\u05e8|\u05de\u05d2\u05d9\u05dc\u05d4|\u05e9\u05d1\u05d5\u05e2\u05d5\u05ea|\u05d7\u05d5\u05dc\u05d9\u05df|\u05d6\u05d1\u05d7\u05d9\u05dd|\u05de\u05e0\u05d7\u05d5\u05ea|\u05d1\u05db\u05d5\u05e8\u05d5\u05ea|\u05de\u05e2\u05e9\u05e8\u05d5\u05ea|\u05de\u05e2[\u05f4\"]?\u05e9|\u05e9\u05d1\u05d9\u05e2\u05d9\u05ea|\u05e4\u05d0\u05d4|\u05d3\u05de\u05d0\u05d9|\u05e2\u05e8\u05dc\u05d4|\u05d1\u05d9\u05db\u05d5\u05e8\u05d9\u05dd|\u05e0\u05d3\u05d4|\u05e1\u05e0\u05d4\u05d3\u05e8\u05d9\u05df|\u05e2\u05d3\u05d9\u05d5\u05ea|\u05d0\u05d1\u05d5\u05ea|\u05db\u05dc\u05d9\u05dd|\u05d0\u05d4\u05dc\u05d5\u05ea|\u05d8\u05d4\u05e8\u05d5\u05ea|\u05ea\u05e2\u05e0\u05d9\u05ea|\u05d2\u05d9\u05d8\u05d9\u05df|\u05d9\u05d1\u05de\u05d5\u05ea|\u05e8\u05d0\u05e9 \u05d4\u05e9\u05e0\u05d4|\u05e8[\u05f4\"]?\u05d4)"
INLINE_REF = re.compile(r"(?:(?:\u05d9\u05e8\u05d5\u05e9[\u05f3\u05f4']?\s*)?" + TRACTATE + r"\s+(?:\u05e4[\u05f4\"]?[\u05d0-\u05ea0-9]{1,3}(?:\s*\u05de[\u05f4\"]?[\u05d0-\u05ea0-9]{1,3})?|[\u05d0-\u05ea]{1,3}\s+(?:\u05e2[\u05f4\"][\u05d0-\u05d3]|[\u05d0\u05d1]))|\u05d1\u05d1\u05dc\u05d9\s+[\u05d0-\u05ea]{1,4}\s+[\u05d0\u05d1])")


def text(p):
    return "".join(t.text or "" for t in p.iter(W + "t"))


def make_spans(s, label):
    return [[0, len(s), label]] if s else []


def hebrew_label(s):
    head = s.lstrip()
    head = re.sub(r"^\s*\[\d+\]\s*", "", head)
    if "\u05d9\u05e8\u05d5\u05e9" in head[:45]: return "\u05d9\u05e8\u05d5\u05e9\u05dc\u05de\u05d9"
    if "\u05ea\u05d5\u05e1" in head[:45]: return "\u05ea\u05d5\u05e1\u05e4\u05ea\u05d0"
    if any(x in head[:45] for x in ("\u05e1\u05e4\u05e8\u05d9", "\u05e1\u05e4\u05e8\u05d0", "\u05de\u05db\u05d9\u05dc\u05ea\u05d0")): return "\u05de\u05d3\u05e8\u05e9 \u05d4\u05dc\u05db\u05d4"
    if "\u05d1\u05d1\u05dc\u05d9" in head[:45] or re.search(r"\u05d2\u05de\u05e8\u05d0", head[:100]) or re.search(r"[\u05d0-\u05ea]{2,15}\s+[\u05d0-\u05ea]{1,3}\s+[\u05d0\u05d1]:", head[:100]): return "\u05d1\u05d1\u05dc\u05d9"
    if re.search(r"[\u05d0-\u05ea\u05f4\"]{2,15}\s+\u05e4[\u05f4\"]?\s*[\u05d0-\u05ea]{1,2}\s+\u05de[\u05f4\"]?\s*[\u05d0-\u05ea]{1,2}", head[:100]): return "\u05de\u05e9\u05e0\u05d4"
    if "\u05de\u05e9\u05e0\u05d4" in head[:45]: return "\u05de\u05e9\u05e0\u05d4"
    return "\u05de\u05e7\u05d1\u05d9\u05dc\u05d4"


def main():
    with ZipFile(SOURCE) as docx:
        root = etree.fromstring(docx.read("word/document.xml"))
    paragraphs = root.find(W + "body").findall(W + "p")
    result = {}
    example_context = False
    context_label = None
    for i in range(FIRST, STOP):
        p = paragraphs[i]
        s = text(p)
        if not s.strip():
            continue
        style_node = p.find(W + "pPr/" + W + "pStyle")
        style = style_node.get(W + "val", "") if style_node is not None else ""
        if i in OVERRIDES and OVERRIDES[i] == "heading":
            example_context = False
            continue
        if style.lower().startswith("heading") or HEADING.match(s):
            example_context = False
            continue

        # Numbered citations and formal source openings start evidence entries.
        probe = re.sub(r"^\s*\[\d+\]\s*", "", s)
        numbered = bool(EXAMPLE_OPEN.match(probe)) or bool(re.match(r"^\s*[.]?\s*[\u05d0-\u05ea]{1,15}\s+\u05e4[\u05f4\"]", s))
        citation = bool(CITATION_OPEN.match(probe)) and ":" in probe[:120] and bool(re.search(r"\u05e4|\u05e2|\u05e9\u05dd", probe[:120]))
        evidence = numbered or citation
        if evidence:
            context_label = hebrew_label(s)
        if not evidence and example_context:
            # Continuation lines of a multi-paragraph source quotation continue
            # until a clear prose transition; printed-page markers are harmless.
            evidence = not ARGUMENT_START.match(s) and not re.match(
                r"^\s*[\"\u05f4].{1,40}[\"\u05f4]\s*(?:\u05e4\u05d9\u05e8\u05d5\u05e9\u05d4|\u05d4\u05d5\u05d0)", s) and not re.match(
                r"^\s*(?:\u05db\u05da \u05d1\u05de\u05e9\u05e0\u05d9\u05d5\u05ea|\u05d0\u05de\u05e0\u05dd|\u05d0\u05da \u05d1\u05e8\u05d5\u05e8|\u05d5\u05d4\u05e0\u05d4)", s)
        example_context = evidence

        spans = []
        if evidence:
            label = context_label or hebrew_label(s)
            # When a paragraph begins with a source citation, trim any following
            # authorial explanation at a reviewed discourse transition.
            colon = s.find(":")
            if colon >= 0 and colon < 120:
                tail = s[colon + 1:]
                m = CLAIM_TAIL.search(tail)
                end = colon + 1 + m.start() if m and m.start() > 25 else len(s)
                if end > 0:
                    spans = [[0, end, label]]
            else:
                spans = [[0, len(s), label]]
        else:
            # Capture clearly introduced embedded evidence after the lead-in;
            # prose preceding it remains unannotated.
            m = INLINE_INTRO.search(s)
            source_match = EMBEDDED_SOURCE.search(s)
            if m and source_match and source_match.start() >= m.end():
                start = source_match.start()
                quote = s[source_match.end():]
                if re.match(r"\s*(?:\u05d3\u05db\u05ea\u05d9\u05d1|\u05d0\u05de\u05e8|\u05ea\u05e0\u05d9|\u05db\u05d9ני)", quote):
                    end = min([n for n in (s.find(";", start), s.find(".", start)) if n > start] or [len(s)])
                    spans = [[start, end, hebrew_label(s[start:end])]]
            elif source_match:
                start = source_match.start()
                quote = s[source_match.end():]
                if re.match(r"\s*(?:\u05d3\u05db\u05ea\u05d9\u05d1|\u05d0\u05de\u05e8|\u05ea\u05e0\u05d9)", quote):
                    end = min([n for n in (s.find(";", start), s.find(".", start)) if n > start] or [len(s)])
                    spans = [[start, end, hebrew_label(s[start:end])]]
            if not spans:
                spans = [[m.start(), m.end(), hebrew_label(m.group())] for m in INLINE_REF.finditer(s)]
        # Only positive, in-bounds spans are emitted.
        spans = [x for x in spans if 0 <= x[0] < x[1] <= len(s)]
        if spans:
            result[str(i)] = spans

    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    labeled = sum(len(v) for v in result.values())
    reviewed_emitted = sum(int(k) in REVIEWED for k in result)
    print(f"wrote {OUTPUT.relative_to(ROOT)}: {len(result)} paragraphs, {labeled} spans")
    print(f"reviewed sample: {len(REVIEWED)} representative paragraphs; "
          f"automated scope: {STOP-FIRST} paragraphs; emitted evidence in {len(result)} paragraphs")


if __name__ == "__main__":
    main()
