"""Render web-sized page images for the reader's scan panel.

    python scripts/edition/scans.py mevo        # every printed page of the book
Images go to out/edition/scans/<pdf>/<pdf page index>.png (four greys, 1100 px wide,
about 60 KB a page).
Existing images are kept, so the script can be re-run after an interruption.
"""
import json
from pathlib import Path
import sys

import fitz
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'out' / 'edition'
WIDTH = 1100


def render(slug):
    data = json.loads((ROOT / 'out' / 'edition-data' / f'{slug}.structure.json').read_text('utf8'))
    wanted = sorted({(src, i) for pages in data['scans'].values() for src, i in pages})
    docs = {}
    made = 0
    for src, i in wanted:
        target = OUT / 'scans' / src / f'{i:04d}.png'
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        doc = docs.setdefault(src, fitz.open(ROOT / 'raw' / 'pdf' / f'{src}.pdf'))
        page = doc[i]
        zoom = WIDTH / page.rect.width
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY)
        Image.frombytes('L', (pix.width, pix.height), pix.samples).quantize(4).save(target, optimize=True)
        made += 1
    print(f'{slug}: {len(wanted)} page images ({made} new)')


if __name__ == '__main__':
    for slug in sys.argv[1:]:
        render(slug)
