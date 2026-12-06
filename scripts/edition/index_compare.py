"""Compare the page numbers of the proofread index (review/pXXXX/proof.tsv) with a second, independent
reading of the numbers only (numbers/pXXXX.tsv). Prints every row where they differ, and writes a sheet of
those rows' images (numbers/diff_pXXXX.png) for a final look at the scan.

usage: python -P scripts/edition/index_compare.py
"""
import os, re, json
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
IDX = os.path.join(ROOT, 'out', 'edition-data', 'index')


def nums(s):
    s = re.sub(r"הע['׳]\s*\d+", '', s or '')
    return sorted(re.findall(r'\d+', s))


def read(path, col):
    out = {}
    for line in open(path, encoding='utf8'):
        if not line.strip() or line.startswith('#') and not re.match(r'#\d', line):
            continue
        c = line.rstrip('\n').split('\t') + ['', '']
        k = c[0].lstrip('#').strip()
        if c[1 if col == 1 else 2] == 'DELETE':
            continue
        out[k] = (c[1], c[col])
    return out


def main():
    lines = json.load(open(os.path.join(IDX, 'lines.json'), encoding='utf8'))
    try:
        font = ImageFont.truetype('arial.ttf', 28)
    except OSError:
        font = ImageFont.load_default()
    total = 0
    for n in sorted(lines, key=int):
        second = os.path.join(IDX, 'numbers', f'p{int(n):04d}.tsv')
        proof = os.path.join(IDX, 'review', f'p{int(n):04d}', 'proof.tsv')
        if not (os.path.exists(second) and os.path.exists(proof)):
            continue
        a = read(proof, 2)
        b = {k: v[0] for k, v in read(second, 1).items()}
        diffs = []
        for k, (text, pages) in a.items():
            if text in ('DELETE',) or not k.isdigit():
                continue
            if nums(pages) != nums(b.get(k, '')):
                diffs.append((k, text, pages, b.get(k, '')))
        total += len(diffs)
        for d in diffs:
            print(n, *d, sep='\t')
        if diffs:
            ims = [(k, Image.open(os.path.join(IDX, 'crops', lines[n]['items'][int(k)]['crops'][0] + '.png'))) for k, *_ in diffs]
            W = max(i.width for _, i in ims) + 120; H = sum(i.height + 8 for _, i in ims)
            c = Image.new('L', (W, H), 255); d = ImageDraw.Draw(c); y = 0
            for k, im in ims:
                d.text((4, y + im.height // 2 - 14), f'#{k}', fill=0, font=font)
                c.paste(im, (W - im.width, y)); y += im.height + 8
            c.save(os.path.join(IDX, 'numbers', f'diff_p{int(n):04d}.png'))
    print(total, 'rows differ')


if __name__ == '__main__':
    main()
