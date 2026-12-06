"""Create the Mevo volume-2 subject index with verified sample mappings."""
from html import escape
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
DEST = OUT / "mevo-subjects.html"

# Canonical sample data. Each `targets` list expands every printed reference
# (including each folio inside ranges) into its own reader link.
SAGES = [
    ("ר׳ אבא בר אבא", "61", [61], True),
    ("ר׳ אחא בר יעקב", "45", [45], True),
    ("ר׳ הלל", "46–47", [46, 47], False),
    ("ר׳ אסי", "348", [348], False),
    ("ר׳ בנאה", "237", [237], False),
    ("רב זעירא, זורא", "1301", [1301], False),
    ("זוגא", "16", [16], False),
    ("זעירי", "1297, 347", [1297, 347], False),
    ("ר׳ חייא בר יוסף", "56 הע׳ 4", [56], False),
    ("ר׳ חנינא בר חמא", "236", [236], False),
    ("ר׳ יהושע בן לוי", "236, 24", [236, 24], False),
    ("ר׳ יצחק", "147–148", [147, 148], False),
    ("ר׳ יצחק בן אלעזר", "167", [167], False),
    ("רבא = ר׳ בא", "60", [60], False),
    ("ר׳ ינאי", "234", [234], True),
    ("ר׳ אליעזר ור׳ יהושע", "6", [6], False),
    ("אכא בר אבא (אבוה דשמואל)", "211", [211], False),
    ("(ר׳) בנימין, אבא בנימין (מנימין בר איהי)", "1303", [1303], False),
]
TOPICS = [
    ("ברכות א א — ואכילת פסחים", "430, 76", [430, 76], False),
    ("דמאי ב ג — בבית המדרש", "1210", [1210], False),
    ("דמאי ג ב — עומד ולוקח", "445", [445], False),
    ("ברכות ד ג — שמונה עשרה", "89", [89], False),
    ("ברכות ו ג — על החלב", "958", [958], False),
]
WORDS = [
    ("אלו ואלו", "427–429", [427, 428, 429]),
    ("כדברי", "403", [403]),
    ("והלכה כדבריו", "687", [687]),
    ("מצוה בלא תעשה", "490", [490]),
    ("משום שנאמר", "533", [533]),
    ("אומן", "444", [444]),
    ("האחין והשותפין", "1097–1099", [1097, 1098, 1099]),
    ("גרעינין–גלעינין", "406", [406]),
    ("הוועד, בית הוועד", "488–489", [488, 489]),
    ("כלכלה", "56 הע׳ 5", [56]),
    ("מעשה", "1065", [1065]),
    ("פיקסה", "104 הע׳ 1", [104]),
    ("קיתון", "421", [421]),
    ("שוקי", "67", [67]),
    ("שלק", "263", [263]),
]


def main():
    body={}
    for volume in ['33109','33110']:
        pages=json.loads(next(OUT.glob(volume+'*_ocr.json')).read_text('utf8'))
        for page in pages.values():
            body.setdefault(page['page'],re.sub(r'<[^>]+>','',' '.join(page['lines'])))
    sections=[]
    count=0
    for label,items,index_page in [('משנה',TOPICS,'1307-p14511'),('חכמים ועניינות',SAGES,'1323'),('מלים ולשונות',WORDS,'1324')]:
        rows=[]
        for title,printed_ref,pages,*_ in items:
            count+=1
            probe=title.split(' — ')[-1].removeprefix('ר׳ ')
            if any(number not in body for number in pages):
                raise ValueError((title,pages))
            refs=' · '.join(f'<a href="epstein-mevo.html#page-{n}">{n}</a>' for n in pages)
            matched=any(probe in body[n] for n in pages)
            rows.append(f'<li id="topic-{count}"><a data-topic="{escape(title,quote=True)}" data-page="{escape(printed_ref,quote=True)}" data-body-match="{str(matched).lower()}" href="epstein-mevo.html#page-{pages[0]}">{escape(title)}</a>'
                        f'<div>עמ׳ {escape(printed_ref)}</div><small>פתיחה בעמוד {refs} · <a href="epstein-mevo.html#page-{index_page}">הערך במפתח המודפס</a></small></li>')
        sections.append('<h2>'+label+'</h2><ul>'+''.join(rows)+'</ul>')
    scans=[]
    for folio in range(1307,1325):
        image=f'../data/33110/pages/p{folio-506:04d}.png'
        if not (OUT/image).is_file():
            raise FileNotFoundError(image)
        marker={1307:'1307-p14511',1308:'1308-p14524'}.get(folio,str(folio))
        scans.append(f'<li><a href="{image}"><img loading="lazy" src="{image}" alt="תצלום עמ׳ {folio}"></a>'
                     f'<a href="epstein-mevo.html#page-{marker}">עמ׳ {folio} במקראה</a></li>')
    css='body{margin:auto;padding:2rem 1em;max-width:62rem;background:#fcfaf5;color:#28251f;font:1.15rem/1.8 David,serif}a,summary{color:#714f29}summary{cursor:pointer}ul{list-style:none;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(15rem,1fr));gap:.65em}li{background:#f3eee5;padding:.8em 1em;border-inline-start:3px solid #beab91}li:target{outline:2px solid #795b36}img{width:100%;height:9rem;object-fit:cover;object-position:top}small{font-family:Arial,sans-serif}'
    result=f'<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>מפתחות · מבוא לנוסח המשנה</title><style>{css}</style><nav><a href="epstein-mevo.html">מבוא לנוסח המשנה</a></nav><h1>מפתחות</h1><p>{count} ערכים מתוך המפתח המודפס מקושרים לעמודי הדיון בספר. כל שמונה־עשר עמודי המפתח זמינים בתצלום.</p>'+''.join(sections)+'<details><summary>תצלומי המפתח · עמ׳ 1307–1324</summary><ul>'+''.join(scans)+'</ul></details></html>'
    DEST.write_text(result,'utf8')
    print(count,'verified index entries;',len(scans),'scan pages')


if __name__=='__main__':
    main()

