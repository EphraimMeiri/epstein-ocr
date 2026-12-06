"""Resolve citations, continuation lines, and returns to argument in the analytical works."""
import re

TRACTATES = (
    'ברכות|פיאה|פאה|דמאי|כלאים|שביעית|תרומות|מעשרות|מעשר שני|חלה|ערלה|ביכורים|'
    'שבת|עירובין|פסחים|פסח\'|שקלים|יומא|סוכה|ביצה|ר"ה|ראש השנה|תענית|מגילה|'
    'מועד קטן|מו"ק|חגיגה|יבמות|כתובות|נדרים|נזיר|סוטה|גיטין|גטין|קידושין|'
    'ב"ק|ב"מ|ב"ב|סנהדרין|מכות|שבועות|עדיות|ע"ז|אבות|הוריות|זבחים|מנחות|'
    'חולין|בכורות|ערכין|תמורה|כריתות|מעילה|תמיד|מדות|מידות|קנים|כלים|אהלות|'
    'נגעים|פרה|טהרות|מקואות|מקוואות|נדה|מכשירין|זבים|טבול יום|ידים|עוקצים|עוקצין'
)
PREFIX = r"""^\s*(?:\[\d+\]\s*)?(?:(?:\d{1,3}|[א-ת])[.)]\s*)?"""
REFERENCE = re.compile(
    PREFIX + r"""(?:ו?ב?(?:ירוש(?:למי|')|בבלי|תוס(?:פתא|')|ספרי|ספרא|מכילתא)\s+)?"""
    + r'(?:'+TRACTATES+r"""|שם)\s+(?:ס?ר?פ["׳״']?[א-ת]{1,4}|[א-ת]{1,3}\s+[אב](?=[\s:,()–-]))[^:\n]{0,65}:"""
)
WITNESS = re.compile(PREFIX + r"""(?:ו?ב?כ"י|ו?ב?כי"י|מב"ב|מי"ר|ד"נ|ד"ו|דפו'|דפוי"י|בכי"ק|בכת"י|בכתב[־ ]יד)\s*[^:.]{0,40}:""")
SERIES = re.compile(r"""^\s*(?:\[\d+\]\s*)?\d{1,3}[.)]\s*(?:פי'|סי'|שם|שם בסוף|בכי"י|דף|פ["'״׳]|שם פי'|תניא|תנן)[^:]{0,60}:""")
SOURCE_OPEN = re.compile(PREFIX + r"""(?:ו?ב?(?:ירוש(?:למי|'|׳)|בבלי|תוס(?:פתא|'|׳)|ספרא|ספרי|מכילתא)|""" + TRACTATES + r"""|שם|ד"[נו]|רי"ף|רש"י)(?=[\s,:])[^:.]{0,68}:\s*\S""")
ILLUSTRATION = re.compile(r"""(?<![א-ת])(?:וכגון|כגון|למשל|לדוגמא|לדוגמה|לדוגמות|דוגמאות לכך|לדוגמאות)(?![א-ת])\s*[:,־–-]?\s*""")
RETURN = re.compile(r"""(?<![א-ת])(?:וכן נכון|העיקר הוא|מה שאין כן|נמצאנו למדים|ומכאן|ומסתבר|ומשמע|משמע אפוא|משמע איפוא|לפי זה|לפי"ז|יוצא איפוא|יוצא אפוא|ועל כן|ולפיכך|אך נראה|אמנם|ואמנם|אבל|אלא ש|ואילו|ומכיון|ונראה|הרי ש|כלומר)(?![א-ת])""")
PROSE = re.compile(r"""^\s*(?:\[\d+\]\s*)?(?:וכך|וכשם|כי |נראה|אפשר|בוודאי|ואפשר|ויש |ואין |הנה |אף על פי|לפיכך|לכן|אין |יש |ברור|אמנם|מכאן|הדבר|העיקר|החלוקה|והחלוקה|וכיוצא|ואע"פ|לפי |מכיון|אנו |מעכשיו|אבל|והנה|נמצא|הרי |מעתה)""")


def incipit(s):
    start=' '.join(s.split()).strip()
    if not start:
        return 'דוגמה'
    if ':' in start[:72]:
        start=start.split(':',1)[0]
    words=start.split()
    if not re.search('[א-ת]',start):
        return 'דוגמה'
    return ' '.join(words[:8])+('…' if len(words)>8 else '')


def refine(slug, paragraphs, spans):
    if slug not in ('mevo','tannaim','amoraim'):
        return spans
    limits={'mevo':[(583,5136),(5146,14511)],'tannaim':[(30,len(paragraphs))],
            'amoraim':[(30,3775),(7877,7965)]}
    for lo,hi in limits[slug]:
        previous=''
        continuation=0
        last_label=''
        for i in range(lo,hi):
            value=paragraphs[i]
            old=spans.get(i,[])
            citation=REFERENCE.match(value) or WITNESS.match(value) or SERIES.match(value)
            follow=(continuation and len(previous.rstrip())>25 and
                    not re.search(r'[.!?:]\s*["\])]?$',previous.rstrip()) and
                    not PROSE.match(value) and 10<len(value)<145)
            cue=ILLUSTRATION.search(value)
            if citation and len(value)-citation.end()>=10:
                proposed=[[0,len(value),incipit(value[:citation.end()])]]
                continuation=4
            elif follow:
                proposed=[[0,len(value),last_label]]
                continuation-=1
            else:
                continuation=0
                proposed=old
                # Volume I's original context flag can extend into unmarked prose.
                if slug=='mevo' and i<5136:
                    # Bare reference tokens are part of the sentence; a fold needs
                    # enough accompanying evidence to justify interrupting it.
                    proposed=[[a,b,label] for a,b,label in old if
                              (a==0 and SOURCE_OPEN.match(value) and not PROSE.match(value)) or
                              (a>0 and b-a>=50 and cue and a>=cue.start())]
                if not proposed and cue and cue.end()<len(value)-20:
                    end=re.search(r'[.!?](?:\s|$)',value[cue.end():])
                    right=cue.end()+end.end() if end else len(value)
                    proposed=[[cue.end(),right,incipit(value[cue.end():right])]]
            revised=[]
            for a,b,label in proposed:
                turn=RETURN.search(value,a,b)
                if turn:
                    b=turn.start()
                    continuation=0
                if b-a<10:
                    continue
                if label in ('ראיה','בבלי','ירושלמי','משנה','מדרש הלכה','תוספתא','מראה מקום','ציטוט מקור','נוסח כתב יד'):
                    label=incipit(value if a==0 else value[:a] or value[a:b])
                revised.append([a,b,label])
            if revised:
                spans[i]=revised
                last_label=revised[-1][2]
            else:
                spans.pop(i,None)
                continuation=0
            previous=value
    return spans
