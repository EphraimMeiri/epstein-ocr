"""Parse a Ben-Yehuda /read/ page into structured JSON:
  blocks: [{kind, text, emph:[[s,e],...], fnrefs:[[offset, fnid],...]}]
  footnotes: {fnid: {text, emph, fnrefs}}
Footnote reference positions in text are marked with the placeholder char FN (U+E000).
usage: python -P scripts/parse_by.py raw/by_37790.html data/by_37790.json
"""
import sys, json, re
import lxml.html

FN = ''

def flatten(el, out, emph, fnrefs, in_strong=False):
    """append text of el into out (list of chars-strings); track emph spans and footnote refs"""
    tag = el.tag if isinstance(el.tag, str) else ''
    href = el.get('href', '') if tag == 'a' else ''
    if tag == 'a' and href.startswith('#fn') and not href.startswith('#fnref') and 'back' not in (el.get('class') or ''):
        fid = href[1:]
        fnrefs.append([sum(map(len, out)), fid])
        out.append(FN)
        if el.tail: out.append(el.tail)
        return
    if tag == 'a' and ('reversefootnote' in (el.get('class') or '') or 'footnote-back' in (el.get('class') or '') or href.startswith('#fnref')):
        if el.tail: out.append(el.tail)
        return
    if tag == 'span' and '🔗' in (el.text_content() or ''):
        if el.tail: out.append(el.tail)
        return
    if tag == 'br':
        out.append(' ')
        if el.tail: out.append(el.tail)
        return
    strong = in_strong or tag in ('strong', 'b')
    start = sum(map(len, out))
    if el.text: out.append(el.text)
    for c in el:
        flatten(c, out, emph, fnrefs, strong)
    if strong and not in_strong:
        emph.append([start, sum(map(len, out))])
    if el.tail: out.append(el.tail)

def norm_ws(s):
    return re.sub(r'\s+', ' ', s.replace('\xa0', ' '))

def block_of(el):
    out, emph, fnrefs = [], [], []
    tail = el.tail; el.tail = None
    flatten(el, out, emph, fnrefs)
    el.tail = tail
    raw = ''.join(out)
    # normalise whitespace while remapping offsets
    newtxt, mp = [], []
    prev_space = True
    for ch in raw:
        if ch.isspace() or ch == '\xa0':
            if not prev_space:
                newtxt.append(' ')
            mp.append(len(newtxt) - (0 if not prev_space else 0))
            prev_space = True
        else:
            mp.append(len(newtxt)); newtxt.append(ch); prev_space = False
    mp.append(len(newtxt))
    text = ''.join(newtxt)
    rs = len(text) - len(text.rstrip())
    text = text.strip()
    remap = lambda o: max(0, min(len(text), mp[o]))
    return dict(text=text, emph=[[remap(a), remap(b)] for a, b in emph if remap(b) > remap(a)],
                fnrefs=[[remap(o), f] for o, f in fnrefs])

def main(src, dst):
    doc = lxml.html.fromstring(open(src, encoding='utf8').read())
    root = doc.get_element_by_id('actualtext')
    footnotes = {}
    for fdiv in doc.find_class('footnotes'):
        for li in fdiv.iter('li'):
            fid = li.get('id') or ''
            if not fid.startswith('fn'): continue
            footnotes[fid] = block_of(li)
        fdiv.getparent().remove(fdiv)
    blocks = []
    BLOCK = {'p', 'h1', 'h2', 'h3', 'h4', 'li', 'td', 'th', 'pre'}
    def walk(el):
        for c in el:
            if not isinstance(c.tag, str): continue
            if c.tag in BLOCK and not any(isinstance(x.tag, str) and x.tag in BLOCK for x in c.iterdescendants()):
                b = block_of(c)
                if b['text']:
                    b['kind'] = c.tag
                    blocks.append(b)
            else:
                walk(c)
    walk(root)
    json.dump(dict(blocks=blocks, footnotes=footnotes), open(dst, 'w', encoding='utf8'), ensure_ascii=False)
    nch = sum(len(b['text']) for b in blocks); nf = sum(len(b['text']) for b in footnotes.values())
    print(f'{len(blocks)} blocks ({nch} chars), {len(footnotes)} footnotes ({nf} chars)')

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
