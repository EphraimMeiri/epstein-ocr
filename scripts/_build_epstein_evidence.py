"""Rebuild evidence-only annotations for the securely attributed introductions."""
import json
from pathlib import Path
from docx import Document

def joined(p):
    return ''.join(x.text for x in p._p.iter() if x.tag.endswith('}t'))

def make(docx, outname, spans):
    doc = Document(docx)
    out = {}
    for idx, needle, label in spans:
        text = joined(doc.paragraphs[idx])
        start = text.find(needle)
        if start < 0:
            raise ValueError(f'{outname}: paragraph {idx}: missing selector {needle!r}')
        out.setdefault(str(idx), []).append([start, start + len(needle), label])
    for items in out.values():
        items.sort(key=lambda x: (x[0], x[1], x[2]))
    (Path('scripts') / outname).write_text(
        json.dumps(out, ensure_ascii=True, indent=2) + '\n', encoding='utf-8')

WIT = '\u05e2\u05d3\u05d5\u05ea\u05be\u05db\u05ea\u05d1\u05be\u05d9\u05d3'
CIT = '\u05de\u05e8\u05d0\u05d4\u05be\u05de\u05e7\u05d5\u05dd'
QUOTE = '\u05e6\u05d9\u05d8\u05d5\u05d8\u05be\u05de\u05e7\u05d5\u05e8'
EX = '\u05d3\u05d5\u05d2\u05de\u05d4\u05be\u05de\u05e9\u05d5\u05d5\u05d4'

make('out/69850_perush_hageonim_tohorot.docx', 'epstein_69850.json', [
    (38, '\u05de\u05db"\u05d9 \u05d1\u05e8\u05dc\u05d9\u05df \u05e9\u05dc\u05e0\u05d5, \u05e7\u05d5\u05d1\u05e5 oRQu 685', WIT),
    (38, '\u05d7"\u05d0 \u05e2\' 45-1 (\u05d5"\u05d4\u05e2\u05e8\u05d5\u05ea \u05d5\u05ea\u05e7\u05d5\u05e0\u05d9\u05dd\' \u05e2\' 54-47)', CIT),
    (39, '\u05db"\u05d9 \u05d1\u05e8\u05dc\u05d9\u05df \u05d4\u05e0\u05d6\u05db\u05e8 \u05d5\u05db"\u05d9 \u05de\u05d9\u05db\u05dc 491 (\u05db"\u05d9 \u05d4\u05d1\u05d5\u05d3\u05dc\u05d9\u05d0\u05e0\u05d0)', WIT),
    (39, '\u05d5\u05e7\u05d8\u05e2 \u05d2\u05d3\u05d5\u05dc \u05e9\u05dc \u05d4\u05d2\u05e0\u05d9\u05d6\u05d4, \u05d4\u05e0\u05de\u05e6\u05d0 \u05d1\u05d1\u05d9\u05d4\u05de"\u05d3 \u05dc\u05e8\u05d1\u05e0\u05d9\u05dd \u05e9\u05d1\u05e0\u05d5\u05d9\u05be\u05d9\u05d5\u05e8\u05e7', WIT),
    (39, '\u05de\u05ea\u05d7\u05d9\u05dc\u05ea \u05db\u05dc\u05d9\u05dd \u05e2\u05d3 \u05e4\u05d9"\u05d0 \u05de"\u05d3 \u05e1\u05d3"\u05d4 \u05e7\u05dc\u05d5\u05e1\u05d8\u05e8\u05d0', WIT),
    (40, '\u05d1\u05d3\u05e3 \u05e0"\u05d0 \u05e2"\u05d0-\u05e2"\u05d1', WIT),
    (41, '\u05db"\u05d9 \u05d5\u05d9\u05e0\u05d0 \u05e1\u05d9\' 7 (=\u05d5\' \u05d0\') \u05d5\u05e1\u05d9\' 10 (= \u05d5\' \u05d1\')', WIT),
    (43, '\u05db"\u05d9 \u05de\u05d9\u05e0\u05db\u05df, \u05e7\u05d5\u05d1\u05e5 142', WIT),
    (43, '\u05db"\u05d9 \u05d1\u05e8\u05e1\u05dc\u05d5\u05d9', WIT),
    (44, '\u05db"\u05d9 \u05d0\u05d5\u05db\u05e1\u05e4\u05d5\u05e8\u05d3 \u05e7\u05d5\u05d1\u05e5 2688', WIT),
    (688, """ובכ"י ג': כיפה""", WIT),
    (691, """כ"י א"פ: קתדרה כרסי""", WIT),
    (697, """בכ"י ג': השיני שלחשיפה כנון הקשר השיני שלקנה.""", WIT),
    (710, """"משחילין' במשנה גם בכ"י פרמא וקויפמן.""", WIT),
    (740, """תנו לו איבר ("אבר') אחד.""", QUOTE),
    (755, """אקפח את בניי (= תוס' שבת פי"ג י"ד) אדבחהם: מקפיח שכר יצייע: מקפחו בדברים ילדעוה באלכלאם.""", QUOTE),
    (770, """קרוסטמל תופאח צניר ברי ויקאל עפצ[י אס]מוה (9) מולין.""", WIT),
])

make('out/14131_mekhilta_derashbi.docx', 'epstein_14131.json', [
    (207, '\u05ea\u05d4"\u05d2 \u05d4\u05e8\u05db\u05d1\u05d9 \u05e1\u05d9\' \u05e8\u05db"\u05d8', CIT),
    (207, '\u05e1\u05e4\u05e8\u05d9 \u05d3\u05d1\u05d9 \u05e8\u05d1', QUOTE),
    (213, '\u05d5\u05d1\u05de\u05db\u05d9\u05dc\u05ea\u05d0 \u05d3\u05d0\u05e8\u05e5 \u05d9\u05e9\u05e8\u05d0\u05dc88', CIT),
    (217, '\u05db"\u05d9 \u05e4\u05d9\u05e8\u05e7\u05d5\u05d1\u05d9\u05e5 [\u05dc\u05d4\u05dc\u05df \u05e2\u05de\' 206]', WIT),
    (218, '\u05d1\u05d1\u05dc\u05d910 \u05d1"\u05d3\u05ea\u05e0\u05d9\u05d0"', CIT),
    (224, '\u05d1\u05d0\u05e9\u05db\u05d5\u05dc \u05d4\u05db\u05e4\u05e8 \u05dc\u05d4\u05d3\u05e1\u05d9 (\u05dc"\u05d5 \u05e2"\u05d0)', CIT),
    (226, '\u05dc\u05e1\u05dc\u05de\u05d5\u05df \u05d1\u05df \u05d9\u05e8\u05d5\u05d7\u05dd (\u05e2\u05de\' 75)', CIT),
    (230, '\u05de\u05db\u05ea\u05d1\u05be\u05d9\u05d3 \u05e8\' \u05d0\u05d1\u05e8\u05d4\u05dd \u05d4\u05dc\u05d7\u05de\u05d9', WIT),
    (237, '\u05d1\u05d9\u05df \u05d4\u05e2\u05ea\u05e7\u05d5\u05ea \u05db"\u05e7 \u05d4\u05d2\u05e8"\u05d0', QUOTE),
    (254, '\u05d1\u05e6\u05d9\u05dc\u05d5\u05de\u05d9\u05dd \u05de\u05dc\u05e0\u05d9\u05e0\u05d2\u05e8\u05d3 \u05e9\u05e0\u05d9 \u05e7\u05d8\u05e2\u05d9\u05dd \u05d2\u05d3\u05d5\u05dc\u05d9\u05dd', WIT),
    (255, '\u05d0\u05e0\u05d8\u05d5\u05e0\u05d9\u05df 236] - \u05d0\u05e8\u05d1\u05e2\u05d4 \u05d3\u05e4\u05d9\u05dd', WIT),
    (259, '\u05e8\u05de\u05d1"\u05df \u05d5\u05d9\u05e7\u05e8\u05d0 \u05db\u05d2 \u05db\u05d3', CIT),
    (261, '\u05db"\u05d9 \u05d0"\u05e4 \u05e2\u05d8 \u05d4\u05e7\u05d8\u05e2 \u05d4\u05e8\u05d0\u05e9\u05d5\u05df (\u05d0\u05e0\u05d8\u05d5\u05e0\u05d9\u05df 236)', WIT),
    (267, '\u05d3"\u05e8 \u05d1"\u05de \u05dc\u05d5\u05d9\u05df \u05d6"\u05dc \u05e2\u05d5\u05d3 \u05e9\u05e0\u05d9 \u05e7\u05d8\u05e2\u05d9\u05dd', WIT),
    (270, '\u05d1\u05e0\u05d9\u05d5\u05be\u05d9\u05d5\u05e8\u05e7, \u05d4\u05e8\u05d0\u05e9\u05d5\u05df \u05e9\u05de\u05d5\u05e0\u05d4 \u05d3\u05e4\u05d9\u05dd, \u05d5\u05d4\u05e9\u05e0\u05d9 \u05e9\u05d1\u05e2\u05d4 \u05d3\u05e4\u05d9\u05dd', WIT),
    (281, '\u05d1\u05d2\u05d9\u05d8\u05d9\u05df (\u05e2\u05d6 \u05d0)', CIT),
    (286, '\u05d5\u05d2\u05dd \u05d1\u05db"\u05d9 \u05e9\u05d1\u05d9\u05d3\u05d9 \u05d7\u05e1\u05e8', WIT),
])

# Full lines here are the quoted comparative source passages; the adjacent
# conclusions (notably 454, 495-497, 502-509, and 595-608) stay unannotated.
path = Path('scripts/epstein_14131.json')
evidence = json.loads(path.read_text(encoding='utf-8'))
doc = Document('out/14131_mekhilta_derashbi.docx')
for idx in list(range(450, 454)) + list(range(459, 463)) + list(range(471, 476)) + \
            list(range(482, 488)) + list(range(491, 495)) + list(range(498, 502)) + \
            list(range(522, 525)) + list(range(529, 541)) + list(range(543, 561)) + [563, 564]:
    source = joined(doc.paragraphs[idx])
    if source.strip():
        evidence.setdefault(str(idx), []).append([0, len(source), EX])
for spans in evidence.values():
    spans[:] = sorted({tuple(s) for s in spans}, key=lambda s: (s[0], s[1], s[2]))
    spans[:] = [list(s) for s in spans]
path.write_text(json.dumps(evidence, ensure_ascii=True, indent=2) + '\n', encoding='utf-8')
