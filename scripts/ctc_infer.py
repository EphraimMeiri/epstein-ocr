"""Run a trained CTC model over a manifest (or a glob of line images) -> {line_id: text}
usage: python -P scripts/ctc_infer.py MODEL.pt OUT.json MANIFEST_or_GLOB
env: OCR_DEVICE (cpu|cuda, default cpu), OCR_THREADS, OCR_MAX_COLS (batch budget: max_width*count, default 16000),
     OCR_VRAM_FRAC (default 0.5; see gpusafe.py — uncapped CUDA use has crashed this machine)"""
import sys, os, json, glob
import numpy as np, torch
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ctc_model import CTCRec, load_line, greedy, H
from gpusafe import cap_vram

def main():
    mp, out, src = sys.argv[1:4]
    if os.path.isfile(src) and src.endswith('.txt'):
        files = [l.strip() for l in open(src) if l.strip()]
    else:
        files = sorted(glob.glob(src))
    dev = os.environ.get('OCR_DEVICE', 'cpu')
    if dev.startswith('cuda'):
        cap_vram()                                   # must happen before any CUDA allocation
    ck = torch.load(mp, map_location='cpu', weights_only=False)
    cfg = ck['cfg']; charset = ck['charset']
    assert cfg.get('H', 64) == H, f"set OCR_H={cfg.get('H', 64)}"
    model = CTCRec(cfg['nclass'], head=cfg['head'], width=cfg['width'], layers=cfg['layers'], lite=cfg.get('lite', False))
    model.load_state_dict(ck['model'])
    if dev == 'cpu':
        torch.set_num_threads(int(os.environ.get('OCR_THREADS', '8')))
    model = model.to(dev).eval()
    # batch by total width (max_width * count), sorted by the width the model will actually see
    def scaled_w(p):
        with Image.open(p) as im:
            return int(im.width * H / im.height)
    widths = [scaled_w(p) for p in files]
    order = sorted(range(len(files)), key=lambda i: widths[i])
    budget = int(os.environ.get('OCR_MAX_COLS', '16000'))
    batches, cur = [], []
    for i in order:
        if cur and max(widths[j] for j in cur + [i]) * (len(cur) + 1) > budget:
            batches.append(cur); cur = []
        cur.append(i)
    if cur: batches.append(cur)
    res = {}
    from concurrent.futures import ThreadPoolExecutor
    ex = ThreadPoolExecutor(8)
    with torch.inference_mode():
        for idx in batches:
            arrs = list(ex.map(lambda i: load_line(files[i]), idx))
            W = (max(a.shape[1] for a in arrs) + 3) // 4 * 4
            x = torch.zeros(len(arrs), 1, H, W)
            for k, a in enumerate(arrs): x[k, 0, :, :a.shape[1]] = torch.from_numpy(a)
            wl = torch.tensor([a.shape[1] // 4 for a in arrs])
            lo = model(x.to(dev), wl.to(dev))
            for i, h in zip(idx, greedy(lo.float(), wl, charset)):
                res[os.path.splitext(os.path.basename(files[i]))[0]] = h
    json.dump(res, open(out, 'w', encoding='utf8'), ensure_ascii=False)
    peak = f', peak VRAM {torch.cuda.max_memory_allocated() >> 20} MB' if dev.startswith('cuda') else ''
    print(f'{len(res)} lines -> {out} ({len(batches)} batches{peak})')

if __name__ == '__main__':
    main()
