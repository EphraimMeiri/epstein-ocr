"""Sefaria complex text (Hebrew version) -> the same blocks/footnotes JSON as parse_by.py.

usage: python -P scripts/parse_sefaria.py INDEX_TITLE OUT.json [RAW_DIR]
Footnotes on Sefaria are inline: <sup class="footnote-marker">N</sup><i class="footnote">text</i>.
Their N (the printed note number) is kept as footnotes[fid]['mark'].
"""
import sys, json, os, time, urllib.parse, urllib.request, urllib.error
from html.parser import HTMLParser
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from textnorm import FN

API = 'https://www.sefaria.org/api'

def get(url, cache):
    if os.path.exists(cache):
        return json.load(open(cache, encoding='utf8'))
    for k in range(5):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'epstein-ocr-research'})
            d = json.load(urllib.request.urlopen(req, timeout=60))
            json.dump(d, open(cache, 'w', encoding='utf8'), ensure_ascii=False)
            time.sleep(0.3)
            return d
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):     # "We have no text for ..." (empty node)
                print('empty:', url); return {}
            print('retry', url, e); time.sleep(3)
        except Exception as e:
            print('retry', url, e); time.sleep(3)
    raise RuntimeError(url)

class Seg(HTMLParser):
    """one paragraph -> text with FN placeholders, emph spans, footnotes"""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text, self.emph, self.fn = '', [], []     # fn: (offset, mark, {'text','emph'})
        self.stack, self.mark, self.note = [], None, None
        self.bstart = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs); cls = a.get('class', '') or ''
        if tag == 'sup' and 'footnote-marker' in cls: self.stack.append('mark'); self.mark = ''; return
        if tag == 'i' and 'footnote' in cls: self.stack.append('note'); self.note = {'text': '', 'emph': []}; return
        if tag == 'br':
            self._add(' '); return
        if tag in ('b', 'strong'): self.bstart.append(len(self.note['text']) if self.note is not None else len(self.text))
        self.stack.append(tag)
    def handle_endtag(self, tag):
        if not self.stack: return
        t = self.stack.pop()
        if t == 'mark': return
        if t == 'note':
            self.fn.append((len(self.text), self.mark or '', self.note)); self.text += FN
            self.note = None; self.mark = None; return
        if t in ('b', 'strong') and self.bstart:
            s = self.bstart.pop()
            (self.note['emph'] if self.note is not None else self.emph).append([s, len(self.note['text']) if self.note is not None else len(self.text)])
    def _add(self, d):
        if self.stack and self.stack[-1] == 'mark' or (self.mark is not None and self.note is None and 'mark' in self.stack):
            self.mark += d
        elif self.note is not None:
            self.note['text'] += d
        else:
            self.text += d
    def handle_data(self, d): self._add(d)

def he_title(node):
    for t in node.get('titles', []):
        if t.get('lang') == 'he' and t.get('primary'): return t['text']
    return node.get('heTitle') or node.get('title') or ''

def main(title, out, raw='raw/sefaria'):
    os.makedirs(raw, exist_ok=True)
    idx = get(f'{API}/v2/raw/index/{urllib.parse.quote(title)}', f'{raw}/index.json')
    blocks, notes = [], {}
    def walk(node, path, depth):
        name = node.get('title') or next((t['text'] for t in node.get('titles', []) if t.get('lang') == 'en' and t.get('primary')), '') or node.get('key', '')
        p = path + ([name] if name and depth > 0 else [])
        hb = None
        if depth > 0:
            hb = dict(kind='h1' if depth == 1 else 'h2', text=he_title(node) if node.get('titles') else '', emph=[], fnrefs=[])
            blocks.append(hb)
        if node.get('nodes'):
            for c in node['nodes']: walk(c, p, depth + 1)
            if hb is not None and not hb['text']: hb['text'] = node.get('key', '')
            return
        ref = ', '.join([title.replace('_', ' ')] + p)
        safe = ''.join(ch if ch.isalnum() else '_' for ch in ref)[:150]
        d = get(f'{API}/v3/texts/{urllib.parse.quote(ref)}?version=hebrew', f'{raw}/{safe}.json')
        txt = d['versions'][0]['text'] if d.get('versions') else []
        if hb is not None and not txt: blocks.remove(hb)          # section empty on Sefaria
        elif hb is not None and not hb['text']: hb['text'] = d.get('heRef', '').split(', ')[-1]
        for para in txt:
            if isinstance(para, list): para = ' '.join(para)
            s = Seg(); s.feed(para); s.close()
            refs = []
            for off, mark, note in s.fn:
                fid = f'fn:{len(notes) + 1}'
                notes[fid] = dict(text=note['text'].strip(), emph=note['emph'], fnrefs=[], mark=mark.strip())
                refs.append([off, fid])
            blocks.append(dict(kind='p', text=s.text, emph=s.emph, fnrefs=refs))
    walk(idx['schema'], [], 0)
    json.dump(dict(blocks=blocks, footnotes=notes), open(out, 'w', encoding='utf8'), ensure_ascii=False)
    print(out, len(blocks), 'blocks', len(notes), 'footnotes', sum(len(b['text']) for b in blocks), 'chars')

if __name__ == '__main__':
    main(*sys.argv[1:])
