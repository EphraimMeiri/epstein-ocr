"""Assemble OCR line hypotheses into a paged book text with printed page numbers.

usage: python -P scripts/book_text.py BOOK HYPJSON OUTPREFIX
writes OUTPREFIX.md   ('## עמ' N' per page, lines kept as printed; letter-spaced words as
                         <span class="spaced">..</span>, bold as **..**)
       OUTPREFIX.json {pdf_page: {"page": printed or null, "lines": [...], "emph": [[line, start, end, "spaced"|"bold"], ...]}}
HYPJSON may carry emphasis markers (scripts/emph.py).
Printed page numbers come from digit-only lines at the top/bottom of each page, accepted only when the
(printed - pdf index) offset agrees with a neighbouring page; gaps are interpolated when both sides agree.
"""
import sys, json, re, bisect
SP0, SP1, BO0, BO1 = '', '', '', ''

def unmark(t):
    """text with emphasis markers -> (plain text, [(start, end, kind)])"""
    out, spans, open_ = '', [], {}
    for ch in t:
        if ch in (SP0, BO0): open_[ch] = len(out)
        elif ch == SP1 and SP0 in open_: spans.append((open_.pop(SP0), len(out), 'spaced'))
        elif ch == BO1 and BO0 in open_: spans.append((open_.pop(BO0), len(out), 'bold'))
        elif ch not in (SP1, BO1): out += ch
    return out, spans

def md_(t):
    return t.replace(SP0, '<span class="spaced">').replace(SP1, '</span>').replace(BO0, '**').replace(BO1, '**')


def main(book, hj, outp):
    L = json.load(open(f'data/{book}/lines.json'))
    H = json.load(open(hj, encoding='utf8'))
    pages = sorted(L, key=int)
    raw = {}
    for pg in pages:
        ls = L[pg]['lines']
        for i, l in enumerate(ls):
            t = unmark(H.get(l['id'], ''))[0].strip()
            if re.fullmatch(r'\d{1,4}', t) and (i <= 1 or i >= len(ls) - 2):
                raw[int(pg)] = (int(t), l['id'])
    offs = {p: n - p for p, (n, _) in raw.items()}
    ks = sorted(offs)
    good = {}
    from collections import Counter as _C
    for i, p in enumerate(ks):
        # accept only if this page's offset is the majority among up to 3 detected pages on each side
        # (adjacent pairs of misreads, e.g. 935/936 read as 995/996, otherwise vouch for each other)
        nb = [offs[q] for q in ks[max(0, i - 3):i + 4] if q != p]
        c = _C(nb)                      # ties allowed: a leaf missing from the scan changes the offset
        if nb and c[offs[p]] == max(c.values()):
            good[p] = offs[p]
    # a run whose offset differs from equal offsets on both sides is a run of misread numbers (e.g. 3 read
    # as 8 page after page: 82 83 84 for 32 33 34) — printed numbers can't jump and come back — take the
    # surrounding offset
    gk = sorted(good)
    runs = []
    for p in gk:
        if runs and runs[-1][0] == good[p]: runs[-1][1].append(p)
        else: runs.append((good[p], [p]))
    for i in range(1, len(runs) - 1):
        (oa, pa), (o, ps), (ob, pb) = runs[i - 1], runs[i], runs[i + 1]
        if oa == ob != o and len(ps) <= 15 and min(len(pa), len(pb)) >= 3:
            for p in ps: good[p] = oa
    out, md, seen_nums = {}, [], set()
    for pg in pages:
        p = int(pg)
        inferred = False
        if p in good:
            num = p + good[p]
        else:
            j = bisect.bisect_left(gk, p)
            a = good[gk[j - 1]] if j > 0 else None
            b = good[gk[j]] if j < len(gk) else None
            if a is not None and b is not None:
                num = p + a if a == b else None
            else:   # before the first / after the last detected number: extrapolate (e.g. 1-digit numbers
                    # too narrow for the segmenter); flagged as inferred, front matter (<=0) left unnumbered
                # only for the known failure: 1-digit page numbers are too narrow for the segmenter.
                # Elsewhere at the edges sit title/stamp pages and errata sheets, which stay unnumbered.
                # only directly before a first detected number <= 10, never across a run of
                # unnumbered front matter (title pages, TOC, half-titles)
                o = a if a is not None else b
                ok = a is None and o is not None and gk and gk[0] + o <= 10
                num = p + o if (ok and 1 <= p + o <= 9) else None
            inferred = num is not None
        pn_line = raw.get(p, (None, None))[1] if p in good else None
        marked = [H.get(l['id'], '') for l in L[pg]['lines'] if l['id'] != pn_line and unmark(H.get(l['id'], ''))[0].strip()]
        lines, emph = [], []
        for li_, t in enumerate(marked):
            plain, sp = unmark(t); lines.append(plain)
            emph += [[li_, a, b, k] for a, b, k in sp]
        dup = num is not None and num in seen_nums      # the print itself sometimes repeats a number
        if num is not None: seen_nums.add(num)
        out[p] = dict(page=num, page_inferred=inferred, page_duplicate_in_print=dup, lines=lines)
        if emph: out[p]['emph'] = emph
        md.append((f"## עמ' {num}" + (' (מוסק)' if inferred else '') + (' [כפול במקור]' if dup else ''))
                  if num is not None else f'## [pdf {p + 1}, ללא מספר עמוד]')
        md.append(chr(10).join(md_(t) for t in marked if unmark(t)[0].strip()))
    json.dump(out, open(outp + '.json', 'w', encoding='utf8'), ensure_ascii=False, indent=0)
    open(outp + '.md', 'w', encoding='utf8').write('\n\n'.join(md) + '\n')
    nn = sum(1 for v in out.values() if v['page'] is not None)
    from collections import Counter
    print(f'{book}: {len(out)} pdf pages, {nn} with printed page numbers; offsets {sorted(Counter(good.values()).items())}')

if __name__ == '__main__':
    main(*sys.argv[1:4])
