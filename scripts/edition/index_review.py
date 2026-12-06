"""Prepare the index OCR for proofreading against the scan, one packet per page.

For every page: column images (each column cut in two halves with overlap, full resolution, so digits
stay legible), the whole page, and a draft text file listing each line as `id<TAB>text<TAB>pages`
in reading order. Proofreaders return the same lines corrected (see PROMPT in the packet README).

usage: python -P scripts/edition/index_review.py   -> out/edition-data/index/review/pXXXX/
"""
import os, re, json
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
IDX = os.path.join(ROOT, 'out', 'edition-data', 'index')
NUMS = re.compile(r'^[\d,.\-–— ]+(?:\s*הע[\'׳]\s*\d+)?$')


def split_fields(it):
    """(text, pages): the left-edge field is the page list when it is digits"""
    f = [x.strip() for x in it['fields'] if x.strip()]
    if len(f) > 1 and NUMS.match(f[-1]) and re.search(r'\d', f[-1]):
        return ' '.join(f[:-1]), f[-1]
    return ' '.join(f), ''


def main():
    pages = json.load(open(os.path.join(IDX, 'lines.json'), encoding='utf8'))
    for n, pg in pages.items():
        d = os.path.join(IDX, 'review', f'p{int(n):04d}')
        os.makedirs(d, exist_ok=True)
        im = Image.open(os.path.join(ROOT, 'data', '33110', 'pages', f'p{int(n):04d}.png')).convert('L')
        if abs(pg['angle']) > 0.05:
            im = im.rotate(pg['angle'], resample=Image.NEAREST, fillcolor=255)
        W, H = im.size
        im.resize((W // 2, H // 2)).save(os.path.join(d, 'page.png'))
        L, R = pg['text']; g1, g2 = pg['gutters']
        ys = [it['y0'] for it in pg['items']] + [it['y1'] for it in pg['items']]
        top, bot = max(0, min(ys) - 20), min(H, max(ys) + 20)
        mid = (top + bot) // 2
        names = {0: 'right', 1: 'middle', 2: 'left'}
        for c, (x0, x1) in enumerate([(g2, R), (g1, g2), (L, g1)]):
            for half, (y0, y1) in (('top', (top, mid + 60)), ('bottom', (mid - 60, bot))):
                im.crop((max(0, x0 - 15), y0, min(W, x1 + 15), y1)).save(os.path.join(d, f'col_{names[c]}_{half}.png'))
        out = [f'# page {n} (scan p{int(n):04d}); columns read right, middle, left; full-width lines marked SPAN']
        cur = None
        for i, it in enumerate(pg['items']):
            where = 'SPAN' if it['kind'] == 'span' else names[it['col']]
            if where != cur:
                out.append(f'## {where}'); cur = where
            text, nums = split_fields(it)
            out.append(f'{i}\t{text}\t{nums}')
        open(os.path.join(d, 'draft.tsv'), 'w', encoding='utf8').write('\n'.join(out) + '\n')
    print(len(pages), 'packets')


if __name__ == '__main__':
    main()
