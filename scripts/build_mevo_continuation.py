"""Render Luna's paragraph and phrase annotations against the cleaned Word edition."""
from html import escape
import json
from pathlib import Path
import re
from zipfile import ZipFile

from lxml import etree, html

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
SOURCE = OUT / "33109-33110_mavo_lenusach_hamishna.new.docx"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SECTIONS = [
    ("shimon", 374, 417, "18–25"),
    ("mishnayot", 417, 436, "25–27"),
    ("machloket", 436, 476, "27–30"),
    ("chiyya", 476, 559, "30–40"),
    ("oshaya", 559, 583, "40–43"),
]


def original(node):
    return "".join(t.text or "" for t in node.iter(W + "t"))


def fragment(p, start, end):
    out = []
    offset = 0
    for r in p.iter(W + "r"):
        s = original(r)
        left, right = max(0, start-offset), min(len(s), end-offset)
        offset += len(s)
        if left >= right:
            continue
        value = escape(s[left:right])
        ref = r.find(W + "footnoteReference")
        if ref is not None:
            key = ref.get(W + "id")
            value = f'<sup><a id="ref{key}" href="#fn{key}">{value}</a></sup>'
        elif r.find(f'{W}rPr/{W}spacing') is not None:
            value = f"<strong>{value}</strong>"
        out.append(value)
    return "".join(out)


def build(paras, notes, index):
    name, first, stop, pages = SECTIONS[index]
    spec = json.loads((Path(__file__).with_name("mevo_sections") / f"mevo_{name}.json").read_text("utf-8-sig"))
    def position(index, anchor, at_end):
        value = original(paras[index])
        if not anchor:
            return len(value) if at_end else 0
        return value.index(anchor)

    body = []
    def emit(left, right):
        for i in range(left[0], right[0]+1):
            s = original(paras[i])
            a = left[1] if i == left[0] else 0
            b = right[1] if i == right[0] else len(s)
            if b > a:
                body.append(f'<p data-source="{i}">{fragment(paras[i], a, b)}</p>')

    cursor = (first+1, 0)
    for entry in spec:
        i, j = entry["first"], entry["last"]
        left = (i, position(i, entry["start"], False))
        right = (j, position(j, entry["end"], True))
        assert cursor <= left < right and j < stop, entry
        emit(cursor, left)
        body.append(f'<details><summary>{escape(entry["label"])}</summary>')
        emit(left, right)
        body.append("</details>")
        cursor = right
    emit(cursor, (stop-1, len(original(paras[stop-1]))))
    ids = [r.get(W+"id") for p in paras[first:stop] for r in p.iter(W+"footnoteReference")]
    for key in ids:
        parts = [fragment(p, 0, len(original(p))) for p in notes[key].iter(W+"p")]
        body.append(f'<aside id="fn{key}"><span>{"<br>".join(parts)}</span> <a href="#ref{key}" aria-label="חזרה לטקסט">↩</a></aside>')
    title = re.sub(r"^[\d. ]+", "", original(paras[first]))
    prev = SECTIONS[index-1][0] if index else "rabbi"
    nav = f'<a href="mevo-{prev}.html">הפרק הקודם</a>'
    if index+1 < len(SECTIONS):
        following, next_first, _, _ = SECTIONS[index+1]
        next_title = re.sub(r"^[\d. ]+", "", original(paras[next_first]))
        nav += f' · <a href="mevo-{following}.html">{escape(next_title)} ←</a>'
    elif (OUT/'epstein-mevo.html').exists():
        nav += ' · <a href="epstein-mevo/004.html#p583">משנתנו ודבי רבי ←</a>'
    page = f'''<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)} · מבוא לנוסח המשנה</title>
<style>body{{background:#fbf8f1;color:#29251f;max-width:52rem;margin:auto;padding:2rem 1rem;font:1.2rem/1.85 David,serif}}nav,summary,small{{font:1rem/1.6 Arial,sans-serif}}a,summary{{color:#735735}}h1{{line-height:1.3}}details{{margin:.7em 0;padding:.4em 1em;background:#f3eee4;border-inline-start:3px solid #b8a789}}summary{{cursor:pointer}}aside{{margin:.6em 0;font-size:.95rem}}aside:first-of-type{{margin-top:3rem;border-top:1px solid #c6bdae}}sup{{line-height:0}}</style>
<nav>{nav}</nav><header><small>מבוא לנוסח המשנה · עמ׳ {pages}</small><h1>{escape(title)}</h1></header><main>{''.join(body)}</main><nav>{nav}</nav>
<script>function reveal(){{const el=document.getElementById(location.hash.slice(1));if(el){{const d=el.closest("details");if(d){{d.open=true;el.scrollIntoView()}}}}}}window.addEventListener("hashchange",reveal);reveal()</script></html>'''
    tree = html.fromstring(page)
    for i in range(first+1, stop):
        actual = "".join(el.text_content() for el in tree.xpath(f'//p[@data-source="{i}"]'))
        assert actual == original(paras[i]), i
    for key in ids:
        assert tree.get_element_by_id("fn"+key)[0].text_content() == original(notes[key]), key
        tree.get_element_by_id("ref"+key)
    (OUT/f"mevo-{name}.html").write_text(page, encoding="utf-8")
    print(name, len(spec), "folds,", len(ids), "notes")


def repair_early_notes(paras, notes):
    """Restore note marks verified against printed pages 20 and 29."""
    from copy import deepcopy
    for dest,src,key,old,printed,token in [
        (393,394,"112","6","6","האי תנא0)"),
        (464,471,"172","18","1a","בכמות18)"),
    ]:
        first = paras[dest].find(W+"r")
        mark = next(r for r in paras[src].iter(W+"r")
                    if any(x.get(W+"id")==key for x in r.iter(W+"footnoteReference")))
        lead,tail = original(first).split(token)
        assert original(mark)==old
        rest = deepcopy(first)
        first.find(W+"t").text = lead + token.rstrip("0123456789)")
        rest.find(W+"t").text = tail
        first.addnext(mark)
        mark.addnext(rest)
        mark.find(W+"t").text = printed
        note_number = next(notes[key].iter(W+"t"))
        assert note_number.text==old
        note_number.text = printed


if __name__ == "__main__":
    with ZipFile(SOURCE) as z:
        document = etree.fromstring(z.read("word/document.xml"))
        paragraphs = document.find(W+"body").findall(W+"p")
        notes = {n.get(W+"id"): n for n in etree.fromstring(z.read("word/footnotes.xml"))}
    repair_early_notes(paragraphs,notes)
    for i in range(len(SECTIONS)):
        build(paragraphs, notes, i)
