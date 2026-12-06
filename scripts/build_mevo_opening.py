from pathlib import Path
from html import escape
from docx import Document
from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
DOC = Document(ROOT / "out" / "33109-33110_mavo_lenusach_hamishna.new.docx")
OUT = ROOT / "out" / "mevo-opening.html"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

def text_from_hex(s):
    return s

def refs_and_text(p):
    out = []
    for child in p._p:
        if child.tag == W + "r":
            for node in child.iter():
                if node.tag == W + "footnoteReference":
                    custom = node.get(W + "customMarkFollows") == "1"
                    out.append(("\0FN" + node.get(W + "id") + (":custom" if custom else "") + "\0", True))
                elif node.tag == W + "t" and node.text:
                    out.append((node.text, False))
    return out

def footnotes():
    part = next(p for p in DOC.part.package.parts if "footnotes" in p.partname.lower())
    root = etree.fromstring(part.blob)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    result = {}
    for node in root.xpath("//w:footnote", namespaces=ns):
        ident = node.get(W + "id")
        val = "".join(node.xpath(".//w:t/text()", namespaces=ns))
        if ident and int(ident) > 0 and val:
            result[ident] = val
    return result

def partition(parts, marker, include_marker=True):
    plain = "".join(t for t, r in parts if not r)
    at = plain.find(marker)
    if at < 0:
        raise ValueError("Could not find editorial segmentation marker")
    cut = at + (len(marker) if include_marker else 0)
    left, right, n = [], [], 0
    for item in parts:
        t, isref = item
        if isref:
            (left if n < cut else right).append(item)
        else:
            k = max(0, min(len(t), cut - n))
            if k:
                left.append((t[:k], False))
            if k < len(t):
                right.append((t[k:], False))
            n += len(t)
    return left, right

def render(parts, used):
    out = []
    i = 0
    while i < len(parts):
        t, ref = parts[i]
        if ref:
            raw = t[3:-1]
            custom = raw.endswith(":custom")
            ident = raw[:-7] if custom else raw
            used.add(ident)
            mark = ident
            if custom and i + 1 < len(parts) and not parts[i + 1][1]:
                mark = parts[i + 1][0]
                i += 1
            out.append(f'<sup><a class="fnref" id="ref{ident}" href="#fn{ident}">{escape(mark)}</a></sup>')
        else:
            out.append(escape(t))
        i += 1
    return "".join(out)

def make_para(idx, used):
    p = DOC.paragraphs[idx]
    parts = refs_and_text(p)
    # Split after the visible claim; evidence examples open in native details.
    specs = {
        283: [(text_from_hex("כחילוף למשל"), "claim", ""),
              (text_from_hex("וכשם שאין"), "evidence", "דוגמאות לחילופי לשון"),
              (None, "claim", "")],
        284: [(text_from_hex(": "), "claim", ""), (None, "evidence", "דוגמאות לחילופי לשון")],
        287: [(text_from_hex("; "), "claim", ""), (None, "evidence", "דוגמאות מן המשנה והברייתות")],
        288: [(text_from_hex("עוד: "), "claim", ""), (None, "evidence", "דוגמאות נוספות")],
        289: [(text_from_hex("למשל: "), "claim", ""), (None, "evidence", "דוגמאות מקבילות")],
        290: [(text_from_hex("(ב\"הלכה\"): "), "claim", ""), (None, "evidence", "המקורות המקבילים במידות ובשקלים")],
        291: [(text_from_hex("בענין זה."), "claim", ""), (None, "evidence", "העדויות על שערי העזרה")],
        294: [(text_from_hex("שנינו: "), "claim", ""), (None, "evidence", "עדות התוספתא על מחלוקת בית שמאי ובית הלל")],
        295: [(text_from_hex("תוס' מע\"ש פ\"ב יב"), "claim", ""), (None, "evidence", "מקורות לחילופי המסורות")],
        296: [(text_from_hex("סוכה פ\"ב מ\"ז."), "claim", ""), (None, "evidence", "דוגמאות למסורות מתחלפות")],
        297: [(text_from_hex("עד שאמרו"), "claim", ""), (None, "evidence", "מקורות לחילופי דברי התנאים")],
        298: [(text_from_hex("שביעית פ\"ח מ\"ט"), "claim", ""), (None, "evidence", "עדויות על מסורת דברי רבי אליעזר")],
        299: [(text_from_hex("שכן שנינו בתוס' כלים ב\"מ פ\"ד טו:"), "claim", ""), (None, "evidence", "דוגמאות לחילופי נוסח בדור שלפני רבי")],
    }
    pieces = []
    if idx in specs:
        rest = parts
        for marker, kind, label in specs[idx]:
            if marker is None:
                pieces.append((rest, kind, label)); rest = []; break
            try:
                a, rest = partition(rest, marker, include_marker=(idx != 283))
            except ValueError as exc:
                raise ValueError(f"Paragraph {idx}: cut marker {marker!r}") from exc
            pieces.append((a, kind, label))
        if rest:
            pieces.append((rest, "claim", ""))
    else:
        pieces = [(parts, "claim", "")]
    source_text = "".join(t for t, isref in parts if not isref)
    segmented_text = "".join(t for chunk, _, _ in pieces for t, isref in chunk if not isref)
    if source_text != segmented_text:
        raise ValueError(f"Paragraph {idx} segmentation did not roundtrip exactly")
    rendered = []
    for chunk, kind, label in pieces:
        val = render(chunk, used).strip()
        if not val:
            continue
        if kind == "evidence":
            rendered.append(f'<details class="evidence"><summary>{escape(label)}</summary><p>{val}</p></details>')
        else:
            rendered.append(f'<p class="reasoning">{val}</p>')
    return "".join(rendered)

def main():
    notes = footnotes()
    used, body = set(), []
    # Verify source-text preservation across paragraph extraction and every applied cut.
    for idx in range(280, 300):
        p = DOC.paragraphs[idx]
        original = "".join(n.text or "" for n in p._p.iter() if n.tag == W + "t")
        parts = refs_and_text(p)
        recovered = "".join(t for t, isref in parts if not isref)
        if original != recovered:
            raise ValueError(f"Paragraph {idx} text roundtrip mismatch")
        probe_markers = {
            283: ["כחילוף למשל", "וכשם שאין"], 288: ["עוד: "],
            289: ["למשל: "], 291: ["בענין זה."], 294: ["שנינו: "],
            295: ["תוס' מע\"ש פ\"ב יב"], 297: ["עד שאמרו"],
        299: ["שכן שנינו בתוס' כלים ב\"מ פ\"ד טו:"],
        }.get(idx, [])
        if probe_markers:
            remaining, pieces = parts, []
            for marker in probe_markers:
                left, remaining = partition(remaining, marker)
                pieces.append(left)
            pieces.append(remaining)
            actual = "".join(t for piece in pieces for t, isref in piece if not isref)
            if actual != original:
                raise ValueError(f"Paragraph {idx} segmentation roundtrip mismatch")
    # This source range is the complete opening unit; paragraph 300 begins the next section.
    for i in range(280, 300):
        if i == 280:
            title = DOC.paragraphs[i].text.replace("[1]", "").strip()
            body.append('<div class="folio">עמ׳ 1</div><h2>' + escape(title) + "</h2>")
        else:
            body.append('<article class="unit">' + make_para(i, used) + "</article>")
    if len(used) != 28:
        raise ValueError(f"Expected 28 linked notes, got {len(used)}")
    notes_html = "".join(
        f'<li id="fn{i}">{escape(notes[i])} <a href="#ref{i}" aria-label="Return to note reference">↩</a></li>'
        for i in sorted(used, key=int)
    )
    ui_next = "רבי ומשנתו"
    html = '''<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>''' + escape(DOC.paragraphs[280].text.replace("[1]", "").strip()) + '''</title><style>
:root{--ink:#29251f;--muted:#746b5f;--line:#d9d0c2;--paper:#fbf9f4;--wash:#f2ede4;--accent:#74563a}*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:19px/1.95 "Noto Serif Hebrew","David Libre",David,serif}.wrap{max-width:900px;margin:auto;padding:3rem 2rem 5rem}header{border-bottom:1px solid var(--line);padding-bottom:1.5rem;margin-bottom:2rem}.eyebrow,.meta{font:14px/1.7 sans-serif;color:var(--muted)}h1{font-size:2.1rem;line-height:1.4;font-weight:500;margin:.5rem 0}.unit{margin:1.3rem 0 1.8rem}p.reasoning{text-align:justify;margin:.65rem 0;text-indent:1.2em}h2{font-size:1.25rem;font-weight:600;margin:2rem 0 .8rem;border-bottom:1px solid var(--line);padding-bottom:.4rem}details.evidence{margin:.8rem 0;padding:.5rem 1rem;background:var(--wash);border-right:3px solid #b8a58c}summary{cursor:pointer;color:var(--accent);font:600 .94rem/1.8 sans-serif}.fnref{font:600 .72em sans-serif;color:var(--accent);text-decoration:none;padding:0 .12em}#notes{border-top:1px solid var(--line);margin-top:3rem;padding-top:1rem}#notes ol{padding-right:1.5rem}#notes li{padding:.3rem 0;color:#4c463e;font-size:.89em}#notes a,.related{color:var(--accent);text-decoration:none}.related{display:inline-block;margin-top:1rem;text-decoration:underline}@media(max-width:600px){.wrap{padding:1.4rem 1rem 3rem}body{font-size:17px}h1{font-size:1.8rem}}
</style></head><body><main class="wrap"><header><div class="eyebrow">יעקב נחום הלוי אפשטיין · מבוא לנוסח המשנה</div><h1>חילופי לשונות</h1><div class="meta">מהדורת קריאה · עמ׳ 1–7</div><a class="related" href="mevo-rabbi.html">המשך הקריאה: ''' + ui_next + ''' ←</a></header>''' + "".join(body) + '<section id="notes"><h2>הערות</h2><ol>' + notes_html + '</ol></section></main></body></html>'
    OUT.write_text(html, encoding="utf-8")
    print(f"generated {OUT}; units={len(body)-1}; linked_notes={len(used)}")

if __name__ == "__main__":
    main()
