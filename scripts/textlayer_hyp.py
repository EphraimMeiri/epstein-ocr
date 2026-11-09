"""Assign the PDF's existing text-layer words to our segmented lines -> data/BOOK/hyp_textlayer.json {line_id: text}"""
import json, sys, math
import numpy as np

book = sys.argv[1]
L = json.load(open(f'data/{book}/lines.json'))
T = json.load(open(f'data/{book}/textlayer.json', encoding='utf8'))
from PIL import Image
W, H = Image.open(f'data/{book}/pages/p0000.png').size
out = {}
for pg, v in L.items():
    words = T.get(str(int(pg)), [])
    lines = v['lines']
    if not lines:
        continue
    best = None
    for sign in (1, -1):
        a = math.radians(v['angle']) * sign
        assign = {}
        hit = 0
        for w in words:
            cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
            # rotate around image centre
            dx, dy = cx - W / 2, cy - H / 2
            rx = W / 2 + dx * math.cos(a) - dy * math.sin(a)
            ry = H / 2 + dx * math.sin(a) + dy * math.cos(a)
            for i, l in enumerate(lines):
                if l['y0'] - 4 <= ry <= l['y1'] + 4 and l['x0'] - 25 <= rx <= l['x1'] + 25:
                    assign.setdefault(i, []).append((rx, w[4])); hit += 1
                    break
        if best is None or hit > best[0]:
            best = (hit, assign)
    for i, l in enumerate(lines):
        ws = sorted(best[1].get(i, []), key=lambda t: -t[0])  # RTL visual order
        out[l['id']] = ' '.join(t[1] for t in ws)
json.dump(out, open(f'data/{book}/hyp_textlayer.json', 'w', encoding='utf8'), ensure_ascii=False)
print(book, len(out), 'lines;', sum(1 for t in out.values() if t), 'non-empty')
