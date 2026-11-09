"""Train the custom CTC recogniser.
usage: python -P scripts/ctc_train.py --train data/splits/v0_train.txt --val data/splits/v0_val.txt --out models/ctc_lstm --head lstm [--epochs 20]
"""
import argparse, os, json, time, random, sys
import numpy as np, torch, torch.nn as nn
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ctc_model import CTCRec, LineDS, collate, greedy, H
from rapidfuzz.distance import Levenshtein as Lev

def read_manifest(fn):
    items = []
    for l in open(fn):
        p = l.strip()
        if p:
            items.append((p, open(p[:-4] + '.gt.txt', encoding='utf8').read().strip()))
    return items

class WidthSampler(torch.utils.data.Sampler):
    """batches of similar width, ~max_pixels per batch"""
    def __init__(self, widths, max_pixels, shuffle=True):
        self.w, self.mp, self.shuffle = np.array(widths), max_pixels, shuffle
    def batches(self):
        idx = np.argsort(self.w + (np.random.rand(len(self.w)) * 200 if self.shuffle else 0))
        out, cur, curmax = [], [], 0
        for i in idx:
            m = max(curmax, self.w[i])
            if cur and m * (len(cur) + 1) > self.mp:
                out.append(cur); cur, m = [], self.w[i]
            cur.append(int(i)); curmax = m
        if cur: out.append(cur)
        if self.shuffle: random.shuffle(out)
        return out
    def __iter__(self): return iter(self.batches())
    def __len__(self): return len(self.batches())

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--train', nargs='+'); ap.add_argument('--val'); ap.add_argument('--out')
    ap.add_argument('--head', default='lstm'); ap.add_argument('--width', type=int, default=384); ap.add_argument('--layers', type=int, default=3)
    ap.add_argument('--epochs', type=int, default=20); ap.add_argument('--lr', type=float, default=1e-3)
    ap.add_argument('--max_pixels', type=int, default=48 * 1400); ap.add_argument('--init', default=None)
    ap.add_argument('--workers', type=int, default=4); ap.add_argument('--device', default='cuda'); ap.add_argument('--threads', type=int, default=8); ap.add_argument('--resume', action='store_true'); ap.add_argument('--lite', action='store_true')
    ap.add_argument('--vram_frac', type=float, default=0.0); ap.add_argument('--amp', action='store_true'); ap.add_argument('--debug_log', default=None)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    tr = sum((read_manifest(f) for f in a.train), []); va = read_manifest(a.val)
    from ctc_model import to_visual
    charset = sorted(set(''.join(to_visual(t) for _, t in tr)))
    if a.init:
        ck = torch.load(a.init, map_location='cpu', weights_only=False)
        charset = ck['charset'] + [c for c in charset if c not in ck['charset']]
    json.dump(charset, open(f'{a.out}/charset.json', 'w', encoding='utf8'), ensure_ascii=False)
    from PIL import Image
    def est_w(p):
        im = Image.open(p); return int(im.width * H / im.height)
    wtr = [est_w(p) for p, _ in tr]; wva = [est_w(p) for p, _ in va]
    dtr = LineDS(tr, charset, aug=True); dva = LineDS(va, charset, aug=False)
    ltr = torch.utils.data.DataLoader(dtr, batch_sampler=WidthSampler(wtr, a.max_pixels), collate_fn=collate, num_workers=a.workers, persistent_workers=True)
    lva = torch.utils.data.DataLoader(dva, batch_sampler=WidthSampler(wva, a.max_pixels, shuffle=False), collate_fn=collate, num_workers=2, persistent_workers=True)
    dev = a.device
    dbg = None
    if a.debug_log:
        os.makedirs(os.path.dirname(a.debug_log) or '.', exist_ok=True)
        dbg = open(a.debug_log, 'a', buffering=1, encoding='utf8')
    def D(msg):
        # crash-resilient: flush to the OS and force to disk every line
        if dbg:
            dbg.write(time.strftime('%H:%M:%S') + f'.{int(time.time() * 1000) % 1000:03d},' + msg + chr(10)); dbg.flush(); os.fsync(dbg.fileno())
    if dev == 'cuda':
        if a.vram_frac > 0:
            torch.cuda.set_per_process_memory_fraction(a.vram_frac)
        D(f'start,torch={torch.__version__},cuda={torch.version.cuda},cudnn={torch.backends.cudnn.version()},gpu={torch.cuda.get_device_name()},vram_frac={a.vram_frac},amp={a.amp},max_pixels={a.max_pixels},workers={a.workers}')
    if dev == 'cpu':
        torch.set_num_threads(a.threads)
    ac = (lambda: torch.autocast('cuda', dtype=torch.bfloat16, enabled=a.amp)) if dev == 'cuda' else (lambda: torch.autocast('cpu', enabled=False))
    model = CTCRec(len(charset) + 1, head=a.head, width=a.width, layers=a.layers, lite=a.lite).to(dev)
    if a.init:
        sd = ck['model']; own = model.state_dict()
        for k, v in sd.items():
            if k in own and own[k].shape == v.shape: own[k] = v
            elif k.startswith('out.'):
                n = v.shape[0]; own[k][:n] = v
        model.load_state_dict(own)
    print('params', sum(p.numel() for p in model.parameters()) / 1e6, 'M; charset', len(charset), '; train', len(tr), 'val', len(va), flush=True)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.01)
    steps = int(a.epochs * len(ltr.batch_sampler) * 1.05) + 50   # sampler batch count varies per epoch (width jitter)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=steps, pct_start=0.1)
    ctc = nn.CTCLoss(zero_infinity=True)
    best = 1e9; log = []; start = 0
    if a.resume and os.path.exists(f'{a.out}/last.pt'):
        rk = torch.load(f'{a.out}/last.pt', map_location='cpu', weights_only=False)
        model.load_state_dict(rk['model']); opt.load_state_dict(rk['opt']); sched.load_state_dict(rk['sched'])
        start = rk['epoch'] + 1; best = rk.get('best', best); log = rk.get('log', [])
        print('resumed at epoch', start, 'best', best, flush=True)
    for ep in range(start, a.epochs):
        model.train(); t0 = time.time(); tl = n = 0
        for x, wl, labs, ll, _ in ltr:
            if dbg and dev == 'cuda':
                D(f'step,ep={ep},n={n},shape={tuple(x.shape)},alloc_MB={torch.cuda.memory_allocated() >> 20},reserved_MB={torch.cuda.memory_reserved() >> 20},peak_MB={torch.cuda.max_memory_allocated() >> 20}')
            x = x.to(dev, non_blocking=True)
            with ac():
                lo = model(x, wl.to(dev))
            lp = lo.float().log_softmax(-1).transpose(0, 1)
            loss = ctc(lp, labs, wl, ll)
            opt.zero_grad(set_to_none=True); loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step(); sched.step()
            tl += loss.item(); n += 1
        # validation
        model.eval(); ce = cl = 0
        with torch.no_grad():
            for x, wl, labs, ll, ids in lva:
                with ac():
                    lo = model(x.to(dev), wl.to(dev))
                hyp = greedy(lo.float(), wl, charset)
                for h, i in zip(hyp, ids):
                    g = va[i][1]; ce += Lev.distance(g, h); cl += len(g)
        cer = 100 * ce / cl
        D(f'epoch_end,ep={ep},val_cer={cer:.3f}')
        log.append(dict(epoch=ep, loss=tl / n, val_cer=cer, sec=time.time() - t0))
        print(f'epoch {ep} loss {tl / n:.4f} val CER {cer:.3f}% ({time.time() - t0:.0f}s)', flush=True)
        ck = dict(model=model.state_dict(), charset=charset, cfg=model.cfg)
        if cer < best:
            best = cer; torch.save(ck, f'{a.out}/best.pt')
        torch.save(dict(ck, opt=opt.state_dict(), sched=sched.state_dict(), epoch=ep, best=best, log=log), f'{a.out}/last.pt.tmp')
        os.replace(f'{a.out}/last.pt.tmp', f'{a.out}/last.pt')
    json.dump(log, open(f'{a.out}/log.json', 'w'))
    print('best val CER', best)

if __name__ == '__main__':
    main()
