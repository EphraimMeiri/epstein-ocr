"""Resolve Epstein's source citations to Sefaria addresses (Mishnah and Bavli only).

    mishnah('כריתות פ"ג מ"י')          -> ('Mishnah_Keritot.3.10', 'משנה כריתות ג י')
    bavli('בבלי טז א - ב', 'כריתות')   -> ('Keritot.16a', 'בבלי כריתות טז א')

Yerushalmi (cited by Venice folio) and Tosefta (cited by Zuckermandel or
Lieberman) are not linked: Sefaria numbers them differently.
"""
import re

# Hebrew name or abbreviation -> (Sefaria name, has Bavli)
TRACTATES = {
    'ברכות': ('Berakhot', 1), 'פאה': ('Peah', 0), 'פיאה': ('Peah', 0), 'דמאי': ('Demai', 0),
    'כלאים': ('Kilayim', 0), 'שביעית': ('Sheviit', 0), 'תרומות': ('Terumot', 0), 'מעשרות': ('Maasrot', 0),
    'מעשר שני': ('Maaser_Sheni', 0), 'מע"ש': ('Maaser_Sheni', 0), 'חלה': ('Challah', 0), 'ערלה': ('Orlah', 0),
    'ביכורים': ('Bikkurim', 0), 'בכורים': ('Bikkurim', 0),
    'שבת': ('Shabbat', 1), 'עירובין': ('Eruvin', 1), 'ערובין': ('Eruvin', 1), 'פסחים': ('Pesachim', 1),
    "פסח'": ('Pesachim', 1), 'שקלים': ('Shekalim', 0), 'יומא': ('Yoma', 1), 'סוכה': ('Sukkah', 1),
    'ביצה': ('Beitzah', 1), 'ר"ה': ('Rosh_Hashanah', 1), 'ראש השנה': ('Rosh_Hashanah', 1),
    'תענית': ('Taanit', 1), 'מגילה': ('Megillah', 1), 'מועד קטן': ('Moed_Katan', 1), 'מו"ק': ('Moed_Katan', 1),
    'חגיגה': ('Chagigah', 1), 'יבמות': ('Yevamot', 1), 'כתובות': ('Ketubot', 1), 'נדרים': ('Nedarim', 1),
    'נזיר': ('Nazir', 1), 'סוטה': ('Sotah', 1), 'גיטין': ('Gittin', 1), 'גטין': ('Gittin', 1),
    'קידושין': ('Kiddushin', 1), 'ב"ק': ('Bava_Kamma', 1), 'בבא קמא': ('Bava_Kamma', 1),
    'ב"מ': ('Bava_Metzia', 1), 'בבא מציעא': ('Bava_Metzia', 1), 'ב"ב': ('Bava_Batra', 1),
    'בבא בתרא': ('Bava_Batra', 1), 'סנהדרין': ('Sanhedrin', 1), 'מכות': ('Makkot', 1),
    'שבועות': ('Shevuot', 1), 'עדיות': ('Eduyot', 0), 'ע"ז': ('Avodah_Zarah', 1),
    'עבודה זרה': ('Avodah_Zarah', 1), 'אבות': ('Pirkei_Avot', 0), 'הוריות': ('Horayot', 1),
    'זבחים': ('Zevachim', 1), 'מנחות': ('Menachot', 1), 'חולין': ('Chullin', 1), 'בכורות': ('Bekhorot', 1),
    'ערכין': ('Arakhin', 1), 'תמורה': ('Temurah', 1), 'כריתות': ('Keritot', 1), 'מעילה': ('Meilah', 1),
    'תמיד': ('Tamid', 1), 'מדות': ('Middot', 0), 'מידות': ('Middot', 0), 'קנים': ('Kinnim', 0),
    'כלים': ('Kelim', 0), 'אהלות': ('Oholot', 0), 'נגעים': ('Negaim', 0), 'פרה': ('Parah', 0),
    'טהרות': ('Tahorot', 0), 'מקואות': ('Mikvaot', 0), 'מקוואות': ('Mikvaot', 0), 'נדה': ('Niddah', 1),
    'מכשירין': ('Makhshirin', 0), 'זבים': ('Zavim', 0), 'טבול יום': ('Tevul_Yom', 0), 'טבו"י': ('Tevul_Yom', 0),
    'ידים': ('Yadayim', 0), 'עוקצים': ('Oktzin', 0), 'עוקצין': ('Oktzin', 0),
}
# Last folio of each Bavli tractate: a context tractate that is too short is the wrong one.
LAST_FOLIO = dict(Berakhot=64, Shabbat=157, Eruvin=105, Pesachim=121, Yoma=88, Sukkah=56, Beitzah=40,
                  Rosh_Hashanah=35, Taanit=31, Megillah=32, Moed_Katan=29, Chagigah=27, Yevamot=122,
                  Ketubot=112, Nedarim=91, Nazir=66, Sotah=49, Gittin=90, Kiddushin=82, Bava_Kamma=119,
                  Bava_Metzia=119, Bava_Batra=176, Sanhedrin=113, Makkot=24, Shevuot=49, Avodah_Zarah=76,
                  Horayot=14, Zevachim=120, Menachot=110, Chullin=142, Bekhorot=61, Arakhin=34, Temurah=34,
                  Keritot=28, Meilah=22, Tamid=33, Niddah=73)
NAMES = '|'.join(sorted((re.escape(k) for k in TRACTATES), key=len, reverse=True))
Q = '["״\'׳]'
NUM = r'[א-ת]{1,3}'
VALUES = dict(zip('אבגדהוזחטיכלמנסעפצקרשת', [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 200, 300, 400]))
VALUES.update({'ך': 20, 'ם': 40, 'ן': 50, 'ף': 80, 'ץ': 90})

MISHNAH = re.compile(rf'(?<![א-ת])(?P<t>{NAMES})\s+פ{Q}?(?P<c>(?:{NUM})?){Q}?(?P<c2>{NUM})\s+מ{Q}?(?P<m>(?:{NUM})?){Q}?(?P<m2>{NUM})(?![א-ת])')
FOLIO = rf'(?P<d>(?:{NUM}{Q})?{NUM})\s+(?:ע{Q})?(?P<a>[אב])(?![א-ת])'
BAVLI = re.compile(rf'(?:(?<![א-ת])(?:ב?בבלי|ב?גמרא)\s+(?:(?P<t>{NAMES})\s+)?|(?<![א-ת])(?P<t2>{NAMES})\s+){FOLIO}')


def number(s):
    s = re.sub(Q, '', s)
    return sum(VALUES.get(c, 0) for c in s) if s else 0


def tractate_in(text):
    """The first tractate named in a citation (for "שם" and bare folio references)."""
    m = re.search(rf'(?<![א-ת])(?:ו?ב?)({NAMES})(?![א-ת])', text)
    return m[1] if m else None


def mishnah(text):
    m = MISHNAH.search(text)
    if not m:
        return None
    name = TRACTATES[m['t']][0]
    ch, mi = number(m['c'] + m['c2']), number(m['m'] + m['m2'])
    if not (0 < ch < 31 and 0 < mi < 40):
        return None
    return f'Mishnah_{name}.{ch}.{mi}', f'משנה {m["t"]} {m["c"]}{m["c2"]} {m["m"]}{m["m2"]}'


def bavli(text, context=None):
    """A Bavli folio. Without "בבלי" the tractate must be named; with it, the
    tractate may come from the context (the example's Mishnah)."""
    if re.match(r'^\s*(?:ו?ב?ירוש|ו?ב?תוס|ספרי|ספרא|מכילתא|ת"כ)', text):
        return None
    m = BAVLI.search(text)
    if not m:
        return None
    t = m['t'] or m['t2'] or (context if m.group(0).lstrip().startswith(('בבלי', 'בבבלי', 'גמרא', 'בגמרא')) else None)
    if not t or not TRACTATES.get(t, (0, 0))[1]:
        return None
    daf = number(m['d'])
    if not 2 <= daf <= LAST_FOLIO[TRACTATES[t][0]]:
        return None
    side = 'a' if m['a'] == 'א' else 'b'
    return f'{TRACTATES[t][0]}.{daf}{side}', f'בבלי {t} {m["d"]} {m["a"]}'


def resolve(text, context=None):
    return mishnah(text) or bavli(text, context)


# Inside running text a citation is linked only when the tractate is named, and not when the clause
# it stands in cites the Yerushalmi, Tosefta or a midrash ("ירוש' שבת פ"א ג ע"ב", "תוס' כלים ב"מ פ"ד").
OTHER_WORK = re.compile(r"(?:ירוש|תוס|תוספתא|ספרי|ספרא|מכילתא|ת\"כ|מדר\"י|מה\"ג|מ\"ת)")


def inline(text):
    """Every explicit Mishnah or Bavli citation in a stretch of text: [(start, end, address, label)]."""
    found = []
    def clause_before(k):
        before = text[max(0, k - 40):k]
        return re.split(r'[;(.:\[]', before)[-1]
    for m in MISHNAH.finditer(text):
        if OTHER_WORK.search(clause_before(m.start())):
            continue
        hit = mishnah(m.group(0))
        if hit:
            found.append((m.start(), m.end(), *hit))
    for m in BAVLI.finditer(text):
        if not (m['t2'] or m['t']) or OTHER_WORK.search(clause_before(m.start())):
            continue
        if any(a <= m.start() < b for a, b, *_ in found):
            continue
        hit = bavli(m.group(0))
        if hit:
            found.append((m.start(), m.end(), *hit))
    return sorted(found)


if __name__ == '__main__':
    for case, ctx in [('כריתות פ"ג מ"י:', None), ('בבבלי כריתות טז א - ב:', None), ('בבלי מט ב:', 'ברכות'),
                      ('ירוש\' שם, טו ע"ב:', 'יבמות'), ('1. אימא. ברכות פ"ז מ"ג:', None), ('ב"ב פ"ה מ"ח:', None),
                      ('בבלי ד ע"א ואילך:', 'שבת'), ('תוס\' נדרים פ"ב ז (מגילה פ"א ח):', None),
                      ('חולין פ"ב מ"ד:', None), ('שבת פי"ט מ"ג:', None), ('בבלי פז א:', 'בבא בתרא')]:
        print(case, '->', resolve(case, ctx))
