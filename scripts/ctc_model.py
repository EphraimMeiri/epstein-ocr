"""Custom CTC line recogniser: ResNet-style CNN backbone + (BiLSTM | Transformer) sequence head.

Labels are trained in bidi *visual* order (python-bidi, base dir R) so the model reads the image
left->right; output is converted back to logical order with the same algorithm (as kraken does).
"""
import math, random, io
import numpy as np
import torch, torch.nn as nn, torch.nn.functional as F
from PIL import Image, ImageFilter
from bidi import get_display

import os
H = int(os.environ.get('OCR_H', '64'))

def to_visual(s):
    return get_display(s, base_dir='R')

def to_logical(v):
    return get_display(v, base_dir='R')

class Res(nn.Module):
    def __init__(self, cin, cout):
        super().__init__()
        self.c1 = nn.Conv2d(cin, cout, 3, padding=1, bias=False); self.b1 = nn.BatchNorm2d(cout)
        self.c2 = nn.Conv2d(cout, cout, 3, padding=1, bias=False); self.b2 = nn.BatchNorm2d(cout)
        self.sc = nn.Sequential() if cin == cout else nn.Sequential(nn.Conv2d(cin, cout, 1, bias=False), nn.BatchNorm2d(cout))
    def forward(self, x):
        y = F.relu(self.b1(self.c1(x)))
        y = self.b2(self.c2(y))
        return F.relu(y + self.sc(x))

class PosEnc(nn.Module):
    def __init__(self, d, maxlen=4096):
        super().__init__()
        pe = torch.zeros(maxlen, d)
        pos = torch.arange(maxlen).unsqueeze(1)
        div = torch.exp(torch.arange(0, d, 2) * (-math.log(10000.0) / d))
        pe[:, 0::2] = torch.sin(pos * div); pe[:, 1::2] = torch.cos(pos * div)
        self.register_buffer('pe', pe)
    def forward(self, x):  # B,T,D
        return x + self.pe[:x.size(1)]

class CTCRec(nn.Module):
    def __init__(self, nclass, head='lstm', width=384, layers=3, lite=False):
        super().__init__()
        self.cfg = dict(nclass=nclass, head=head, width=width, layers=layers, lite=lite, H=H)
        if lite:   # CPU-friendly: input height 40 -> 20 -> 10 -> 5 -> 1
            assert H == 40, 'lite model expects OCR_H=40'
            self.cnn = nn.Sequential(
                nn.Conv2d(1, 32, 3, padding=1, bias=False), nn.BatchNorm2d(32), nn.ReLU(), nn.MaxPool2d(2, 2),   # 20, W/2
                Res(32, 64), nn.MaxPool2d(2, 2),                                                                # 10, W/4
                Res(64, 96), nn.MaxPool2d((2, 1)),                                                              # 5
                Res(96, 128), nn.Conv2d(128, width, (5, 1), bias=False), nn.BatchNorm2d(width), nn.ReLU(),     # 1
            )
        else:
          self.cnn = nn.Sequential(
            nn.Conv2d(1, 64, 3, padding=1, bias=False), nn.BatchNorm2d(64), nn.ReLU(), nn.MaxPool2d(2, 2),      # 32
            Res(64, 128), nn.MaxPool2d(2, 2),                                                                  # 16, W/4
            Res(128, 192), Res(192, 192), nn.MaxPool2d((2, 1)),                                                 # 8
            Res(192, 256), Res(256, 256), nn.MaxPool2d((2, 1)),                                                 # 4
            Res(256, width), nn.Conv2d(width, width, (4, 1), bias=False), nn.BatchNorm2d(width), nn.ReLU(),   # 1
        )
        self.drop = nn.Dropout(0.15)
        if head == 'lstm':
            self.seq = nn.LSTM(width, width // 2, num_layers=layers, bidirectional=True, batch_first=True, dropout=0.15)
        else:
            self.pos = PosEnc(width)
            el = nn.TransformerEncoderLayer(width, 8, width * 4, dropout=0.1, batch_first=True, norm_first=True, activation='gelu')
            self.seq = nn.TransformerEncoder(el, layers)
        self.out = nn.Linear(width, nclass)

    def forward(self, x, wlen=None):
        f = self.cnn(x).squeeze(2).transpose(1, 2)  # B,T,C
        f = self.drop(f)
        if self.cfg['head'] == 'lstm':
            f, _ = self.seq(f)
        else:
            mask = None
            if wlen is not None:
                T = f.size(1)
                mask = torch.arange(T, device=f.device)[None] >= wlen[:, None]
            f = self.seq(self.pos(f), src_key_padding_mask=mask)
        return self.out(self.drop(f))  # B,T,nclass

def load_line(path, aug=False):
    im = Image.open(path).convert('L')
    if aug:
        # thickness / blur / scale / shear jitter
        r = random.random()
        if r < 0.2: im = im.filter(ImageFilter.MinFilter(3))       # thicker strokes
        elif r < 0.35: im = im.filter(ImageFilter.MaxFilter(3))    # thinner strokes
        if random.random() < 0.3: im = im.filter(ImageFilter.GaussianBlur(random.uniform(0.3, 1.2)))
        if random.random() < 0.3:
            sh = random.uniform(-0.08, 0.08)
            im = im.transform(im.size, Image.AFFINE, (1, sh, -sh * im.height / 2, 0, 1, 0), resample=Image.BILINEAR, fillcolor=255)
        # random crop jitter of vertical padding
        if random.random() < 0.5:
            dy0 = random.randint(0, max(1, im.height // 12)); dy1 = random.randint(0, max(1, im.height // 12))
            im = im.crop((0, dy0, im.width, im.height - dy1))
    h = H
    w = max(8, int(round(im.width * h / im.height * (random.uniform(0.85, 1.15) if aug else 1.0))))
    w = min(w, 2400)
    im = im.resize((w, h), Image.BILINEAR)
    a = 1.0 - np.asarray(im, dtype=np.float32) / 255.0   # ink = 1
    if aug and random.random() < 0.3:
        a = np.clip(a + np.random.normal(0, 0.08, a.shape).astype(np.float32), 0, 1)
    return a

class LineDS(torch.utils.data.Dataset):
    def __init__(self, items, charset, aug):
        self.items, self.aug = items, aug
        self.c2i = {c: i + 1 for i, c in enumerate(charset)}
    def __len__(self): return len(self.items)
    def __getitem__(self, i):
        path, text = self.items[i]
        a = load_line(path, self.aug)
        vis = to_visual(text)
        lab = [self.c2i[c] for c in vis if c in self.c2i]
        return torch.from_numpy(a), torch.tensor(lab, dtype=torch.long), i

def collate(batch):
    W = max(b[0].shape[1] for b in batch)
    W = (W + 63) // 64 * 64      # bucket widths: fewer distinct shapes -> less allocator churn
    x = torch.zeros(len(batch), 1, H, W)
    for k, b in enumerate(batch):
        x[k, 0, :, :b[0].shape[1]] = b[0]
    wl = torch.tensor([b[0].shape[1] // 4 for b in batch])
    labs = torch.cat([b[1] for b in batch]); ll = torch.tensor([len(b[1]) for b in batch])
    return x, wl, labs, ll, [b[2] for b in batch]

def greedy(logits, wlen, charset):
    p = logits.argmax(-1).cpu().numpy()
    out = []
    for k in range(p.shape[0]):
        seq = p[k, :int(wlen[k])]
        s, prev = [], 0
        for c in seq:
            if c != prev and c != 0:
                s.append(charset[c - 1])
            prev = c
        out.append(to_logical(''.join(s)))
    return out
