"""Build evidence spans for the printed 509–1306 prose in Mevo volume 2.

Offsets are Python character offsets over concatenated w:t text in each direct
w:body/w:p. Only source quotations/witness readings fold. Explicit argument
cues remain visible. INCLUDE/EXCLUDE are review hooks.
"""
from __future__ import annotations
import json, re
from pathlib import Path
from zipfile import ZipFile
from lxml import etree

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/"out/33109-33110_mavo_lenusach_hamishna.new.docx"
OUTPUT=ROOT/"scripts/mevo_volume2.json"
W="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
FIRST,STOP=5146,14511
INCLUDE=set()
EXCLUDE=set()
NAMES=['\u05d1\u05e8\u05db\u05d5\u05ea','\u05e4\u05d0\u05d4','\u05d3\u05de\u05d0\u05d9','\u05db\u05dc\u05d0\u05d9\u05dd','\u05e9\u05d1\u05d9\u05e2\u05d9\u05ea','\u05ea\u05e8\u05d5\u05de\u05d5\u05ea','\u05de\u05e2\u05e9\u05e8\u05d5\u05ea','\u05de\u05e2\u05e9\u05e8\u0020\u05e9\u05e0\u05d9','\u05d7\u05dc\u05d4','\u05e2\u05e8\u05dc\u05d4','\u05d1\u05db\u05d5\u05e8\u05d9\u05dd','\u05e9\u05d1\u05ea','\u05e2\u05d9\u05e8\u05d5\u05d1\u05d9\u05df','\u05e4\u05e1\u05d7\u05d9\u05dd','\u05e9\u05e7\u05dc\u05d9\u05dd','\u05d9\u05d5\u05de\u05d0','\u05e1\u05d5\u05db\u05d4','\u05d1\u05d9\u05e6\u05d4','\u05e8\u05d0\u05e9\u0020\u05d4\u05e9\u05e0\u05d4','\u05ea\u05e2\u05e0\u05d9\u05ea','\u05de\u05d2\u05d9\u05dc\u05d4','\u05de\u05d5\u05e2\u05d3\u0020\u05e7\u05d8\u05df','\u05d7\u05d2\u05d9\u05d2\u05d4','\u05d9\u05d1\u05de\u05d5\u05ea','\u05db\u05ea\u05d5\u05d1\u05d5\u05ea','\u05e0\u05d3\u05e8\u05d9\u05dd','\u05e0\u05d6\u05d9\u05e8','\u05e1\u05d5\u05d8\u05d4','\u05d2\u05d9\u05d8\u05d9\u05df','\u05e7\u05d9\u05d3\u05d5\u05e9\u05d9\u05df','\u05d1\u05d1\u05d0\u0020\u05e7\u05de\u05d0','\u05d1\u05d1\u05d0\u0020\u05de\u05e6\u05d9\u05e2\u05d0','\u05d1\u05d1\u05d0\u0020\u05d1\u05ea\u05e8\u05d0','\u05e1\u05e0\u05d4\u05d3\u05e8\u05d9\u05df','\u05de\u05db\u05d5\u05ea','\u05e9\u05d1\u05d5\u05e2\u05d5\u05ea','\u05e2\u05d1\u05d5\u05d3\u05d4\u0020\u05d6\u05e8\u05d4','\u05d4\u05d5\u05e8\u05d9\u05d5\u05ea','\u05e2\u05d3\u05d9\u05d5\u05ea','\u05d0\u05d1\u05d5\u05ea','\u05d6\u05d1\u05d7\u05d9\u05dd','\u05de\u05e0\u05d7\u05d5\u05ea','\u05d7\u05d5\u05dc\u05d9\u05df','\u05d1\u05db\u05d5\u05e8\u05d5\u05ea','\u05e2\u05e8\u05db\u05d9\u05df','\u05ea\u05de\u05d5\u05e8\u05d4','\u05db\u05e8\u05d9\u05ea\u05d5\u05ea','\u05de\u05e2\u05d9\u05dc\u05d4','\u05ea\u05de\u05d9\u05d3','\u05de\u05d3\u05d5\u05ea','\u05db\u05dc\u05d9\u05dd','\u05d0\u05d4\u05dc\u05d5\u05ea','\u05e0\u05d2\u05e2\u05d9\u05dd','\u05e4\u05e8\u05d4','\u05d8\u05d4\u05e8\u05d5\u05ea','\u05de\u05e7\u05d5\u05d0\u05d5\u05ea','\u05de\u05db\u05e9\u05d9\u05e8\u05d9\u05df','\u05d6\u05d1\u05d9\u05dd','\u05d9\u05d3\u05d9\u05dd','\u05e2\u05d5\u05e7\u05e6\u05d9\u05df','\u05e1\u05e4\u05e8\u05d9','\u05ea\u05d5\u05e1\u05e4\u05ea\u05d0','\u05de\u05db\u05d9\u05dc\u05ea\u05d0','\u05e1\u05e4\u05e8\u05d0']
NAMES_RE="|".join(sorted(map(re.escape,NAMES),key=len,reverse=True))
H=r"\u05d0-\u05ea"
# Chapter (including end-of-chapter), Mishnah, or printed daf locator.
CHAPTER=r"(?:(?:\u05e4|\u05e1\u05e4)[\u05f3\u05f4\x22']?\s*["+H+r"]{1,3}(?:[\u05f3\u05f4\x22']["+H+r"]{1,2})?)"
LOC=r"(?:"
LOC+=CHAPTER+r"(?:[׳״]?\s*מ[׳״\x22]?\s*["+H+r"]{1,3})?"
LOC+=r"|[0-9]{1,4}\s*["+H+r"]["+H+r"]?"
LOC+=r"|["+H+r"]{1,3}\s*["+H+r"]["+H+r"]?"
LOC+=")"
# Exact known-source citation; allow two serialized chapter references and
# parenthetical bibliography before the colon, e.g. סוטה פ"ח ופ"ט (...):
CITE=re.compile(r"(?P<name>"+NAMES_RE+r")\s*(?P<loc>"+LOC+r")(?:\s+ו"+LOC+r")?(?:\s*\([^)]{0,100}\))?\s*:")
TALMUD=re.compile(r"(?:בבלי|ירוש['׳]?)(?:\s+"+NAMES_RE+r")?\s*"+LOC+r"\s*:")
ENUM=re.compile(r"^(?:[0-9]{1,3}[.)]|["+H+r"][.)])\s*")
# Bibliographic source shorthand used in numbered notes: 39) פי' קנ"ה:
ABBREV=re.compile(r"^פי['׳]?\s*קנ[\u05f3\u05f4\x22]?ה\s*[:,]")
# Manuscript readings: preserve the label as witness-specific evidence.
MS=re.compile(r"^(?:בכ[\u05f3\u05f4\x22]?י|בכי[\u05f3\u05f4\x22]?י|בכתב\s+יד|ובכ[\u05f3\u05f4\x22]?י|בכי[\u05f3\u05f4\x22]?י\s+["+H+r"])[^:]{0,45}:")
# Thesis/inference cues terminate the fold, including explicit editorial QA cues.
CUT=re.compile(
 r"(?<!["+H+r"])(?:יוצא(?:\s+איפוא)?|נמצא|מכאן(?:\s+(?:ש|כי))?|"
 r"משמע|מוכח|לפי\s+זה|על\s+כן|א[׳״]?כ|אם\s+כן|"
 r"אבל\s+וודאי|וכן\s+נכון|העיקר\s+הוא\s+איפוא)(?!["+H+r"])"
)

def text_of(p):
    return "".join(t.text or "" for t in p.iter(W+"t"))

def classify(source):
    leading=len(source)-len(source.lstrip())
    s=source[leading:]
    if not s or len(s)<18: return []
    # Thesis or interpretive prose at paragraph start is left visible.
    start_cues=(
      "אבל","אמנם","אולם","לפי זה","נמצא","יוצא","הרי","כלומר",
      "זהו","מכאן","על כן","ומכיון","ואפשר","ונראה","הבבלי","המשנה",
      "העיקר הוא איפוא","וכן נכון")
    if any(s.startswith(c) for c in start_cues): return []
    prefix=ENUM.match(s)
    shift=prefix.end() if prefix else 0
    m=MS.match(s[shift:])
    label="נוסח כתב יד"
    if m:
        end=shift+m.end()
    else:
        # Numbered examples often introduce the source with a short topic
        # label first (e.g. "1. אימא. ברכות פ...:"). Search only the opening
        # citation window; the fold still begins strictly after its colon.
        c=CITE.search(s[shift:120]) or TALMUD.search(s[shift:120])
        if c:
            end=shift+c.end()
            label="ציטוט מקור"
        else:
            a=ABBREV.match(s[shift:])
            if not a: return []
            end=shift+a.end()
            label="מראה מקום"
    start=leading+end
    while start<len(source) and source[start].isspace(): start+=1
    tail=source[start:]
    if len(tail)<12: return []
    cut=CUT.search(tail)
    if cut: end=start+cut.start()
    else: end=len(source)
    # Also stop at editorial em-dash transitions from quotation to analysis.
    dash=re.search(r"\s[-\u2013\u2014]\s*(?:אינו|אבל|אולם|אלא|וזהו)",source[start:end])
    if dash: end=min(end,start+dash.start())
    if end-start<12: return []
    return [[start,end,label]]

def main():
    with ZipFile(SOURCE) as z:
        root=etree.fromstring(z.read("word/document.xml"))
    paragraphs=root.find(W+"body").findall(W+"p")
    if len(paragraphs)!=14768: raise ValueError(f"Unexpected direct body paragraph count: {len(paragraphs)}")
    result={}
    for i in range(FIRST,STOP):
        s=text_of(paragraphs[i])
        spans=[] if i in EXCLUDE else classify(s)
        if i in INCLUDE and not spans and s:
            spans=[[0,len(s),"ציטוט מקור"]]
        if spans: result[str(i)]=spans
    OUTPUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    sizes=[len(text_of(paragraphs[i])) for i in range(FIRST,STOP)]
    covered=sum(b-a for spans in result.values() for a,b,_ in spans)
    total=sum(sizes)
    print(f"body={len(paragraphs)} range={FIRST}:{STOP} selected={len(result)} spans={sum(map(len,result.values()))} evidence_chars={covered}/{total} ({covered/total:.1%})")
    # Chapter/sequence coverage helps expose a rule that only catches one region.
    for lo,hi in [(5146,6000),(6000,7000),(7000,8000),(8000,9000),(9000,10000),(10000,11000),(11000,12000),(12000,13000),(13000,14511)]:
        n=sum(1 for k in result if lo<=int(k)<hi)
        print(f"{lo}:{hi}={n}")
if __name__=="__main__": main()

