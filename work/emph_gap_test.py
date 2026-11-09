import sys, json, numpy as np
sys.path.insert(0, 'scripts')
from emph import load
from ctc_model import load_line, H, to_logical
import torch
from PIL import Image
from scipy import ndimage
m, cs = load('models/ctc_lstm_v1_final.pt')
import random
L=json.load(open('data/40976/lines.json'))
allids=[l['id'] for pg in L.values() for l in pg['lines']]
random.seed(0)
ids=random.sample(allids,int(sys.argv[1])) if sys.argv[1].isdigit() else sys.argv[1:]
SW=[];GP=[]
for i in ids:
    p = f'data/40976/lines/{i}.png'; a = load_line(p)
    x = torch.zeros(1, 1, H, (a.shape[1] + 3) // 4 * 4); x[0, 0, :, :a.shape[1]] = torch.from_numpy(a)
    with torch.inference_mode(): seq = m(x, torch.tensor([a.shape[1] // 4])).argmax(-1)[0].numpy()
    chars = []; prev = 0
    for f, c in enumerate(seq):
        if c != prev and c != 0: chars.append((cs[c - 1], f))
        prev = c
    im = np.asarray(Image.open(p).convert('L')) < 128; h = im.shape[0]; sc = h / H
    dt = ndimage.distance_transform_edt(im); ridge = (dt == ndimage.maximum_filter(dt, size=3)) & (dt > 0)
    core = im[h // 4: 3 * h // 4]
    vw = []; cur = []
    for ch, f in chars:
        if ch == ' ':
            if cur: vw.append(cur); cur = []
        else: cur.append((ch, f))
    if cur: vw.append(cur)
    prof = core.sum(1); xh = (im.sum(1) > 0.35 * im.sum(1).max()).sum()   # x-height ~ rows of dense ink
    out = []
    for w in vw[::-1]:
        x0 = max(0, int((w[0][1]) * 4 * sc)); x1 = min(im.shape[1], int((w[-1][1] + 1) * 4 * sc))
        pg = []
        for j in range(len(w) - 1):
            if 'א' <= w[j][0] <= 'ת' and 'א' <= w[j + 1][0] <= 'ת':
                a0, a1 = int((w[j][1] + .5) * 4 * sc), int((w[j + 1][1] + .5) * 4 * sc)
                col = core[:, a0:a1].any(0); r = best = 0
                for c in col:
                    r = 0 if c else r + 1; best = max(best, r)
                pg.append(best)
        gap = float(np.median(pg)) / xh if pg else None
        d = dt[:, x0:x1]; rr = ridge[:, x0:x1]
        sw = 2 * d[rr].mean() / xh if rr.any() else 0
        nl=sum(1 for ch,_ in w if 'א'<=ch<='ת')
        if nl>=3: SW.append(sw); GP.append(gap)
        out.append(f"{to_logical(''.join(c for c, _ in w))}:{gap if gap is None else round(gap*100)}/{sw*100:.0f}")
    if not sys.argv[1].isdigit(): print(i, h, xh, ' '.join(out))
if sys.argv[1].isdigit():
    for name,v in (('stroke/xh',SW),('gap/xh',[g for g in GP if g is not None])):
        h_,e=np.histogram(v,bins=25,range=(0,0.5 if name[0]=='s' else 0.75))
        print(name)
        for c,a in zip(h_,e): print(f'{a:.2f} '+'#'*(c//15))
