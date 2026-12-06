"""Letter height of every printed line, to tell body type from small print.

The Word export keeps no type size, so it is measured on the page images: the
median height of the connected components (letters) in each line box of
data/<pdf>/lines.json. The white space above a line shows paragraph and section
breaks the Word file lost. Writes data/<pdf>/line_metrics.json:
{line id: [letter height px, gap above px or null]}.

usage: python scripts/edition/linesize.py 33109 33110
"""
import json
import re
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image
from rapidfuzz import fuzz
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]


def page_heights(args):
    """Letter height and the white space above each line (core to core)."""
    pdf, key, page = args
    ink = np.array(Image.open(ROOT / 'data' / pdf / 'pages' / f'p{key}.png').convert('L')) < 128
    if abs(page['angle']) > 0.05:
        ink = ndimage.rotate(ink.astype(np.uint8), page['angle'], reshape=False, order=0) > 0
    out, prev_bottom = {}, None
    for line in page['lines']:
        crop = ink[line['y0']:line['y1'], line['x0']:line['x1']]
        lab, n = ndimage.label(crop)
        if not n:
            continue
        boxes = ndimage.find_objects(lab)
        hs = np.array([b[0].stop - b[0].start for b in boxes])
        ws = np.array([b[1].stop - b[1].start for b in boxes])
        ok = (hs > 8) & (ws > 4)
        if ok.sum() < 3:
            continue
        # The letters' core: rows with a good share of the line's ink (no ascenders, dots).
        rows = crop.sum(1)
        core = np.where(rows > rows.max() * 0.25)[0]
        top, bottom = line['y0'] + core[0], line['y0'] + core[-1]
        gap = None if prev_bottom is None else int(top - prev_bottom)
        out[line['id']] = [float(np.median(hs[ok])), gap]
        prev_bottom = bottom
    return out


def key(text, n=40):
    return re.sub(r'[^א-תA-Za-z]', '', re.sub(r'\[\d+\]', '', text))[:n]


def paragraph_heights(slug):
    """[letter height, gap above] of the first printed line of each Word paragraph.

    Word paragraphs and OCR lines are aligned in reading order by their first
    letters: the OCR lines include footnotes and page numbers, which the Word body
    lacks, so the search looks a little way ahead and skips what does not match."""
    sys.path.insert(0, str(Path(__file__).parent))
    from structure import BOOKS, load_docx, wtext
    lines = []
    for pdf in BOOKS[slug]['scans']:
        hyp = json.load(open(ROOT / 'data' / pdf / 'hyp_v1_final.json', encoding='utf8'))
        heights = json.load(open(ROOT / 'data' / pdf / 'line_metrics.json'))
        for lid in sorted(hyp):
            if lid in heights and len(key(hyp[lid])) >= 3:   # not page numbers
                lines.append((key(hyp[lid]), heights[lid]))
    paras, _ = load_docx(slug)
    out, j, misses = {}, 0, 0
    for i, p in enumerate(paras):
        k = key(wtext(p))
        if len(k) < 6:
            continue
        # A Word paragraph may hold many printed lines, so look far ahead, but
        # take the nearest line that matches well rather than the best far away.
        best, at = 0, None
        for jj in range(j, min(j + 400, len(lines))):
            s = fuzz.ratio(k[:len(lines[jj][0])], lines[jj][0][:len(k)])
            if s > best:
                best, at = s, jj
            if s >= 90 or (best >= 80 and jj - at > 40):
                break
        if best >= 80:
            out[i] = lines[at][1]
            j = at + 1
        else:
            misses += 1
    print(f'{slug}: {len(out)} of {len(paras)} Word paragraphs matched to a printed line ({misses} not)')
    return out


def main(pdfs):
    for pdf in pdfs:
        pages = json.load(open(ROOT / 'data' / pdf / 'lines.json'))
        with Pool(6) as pool:
            parts = pool.map(page_heights, [(pdf, k, p) for k, p in sorted(pages.items())])
        heights = {k: v for part in parts for k, v in part.items()}
        json.dump(heights, open(ROOT / 'data' / pdf / 'line_metrics.json', 'w'))
        print(pdf, len(heights), 'lines')


if __name__ == '__main__':
    main(sys.argv[1:] or ['33109', '33110'])
