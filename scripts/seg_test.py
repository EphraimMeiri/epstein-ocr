import time, sys
from PIL import Image, ImageDraw
from kraken import blla
from kraken.lib import vgsl
import kraken, os
m = vgsl.TorchVGSLModel.load_model(os.path.join(os.path.dirname(kraken.__file__), 'blla.mlmodel'))
im = Image.open(sys.argv[1])
t = time.time()
seg = blla.segment(im, text_direction='horizontal-rl', model=m, device='cuda:0')
print('time', time.time() - t, 'lines', len(seg.lines))
dr = Image.open(sys.argv[1]).convert('RGB'); d = ImageDraw.Draw(dr)
for l in seg.lines:
    d.line([tuple(p) for p in l.baseline], fill=(255,0,0), width=6)
    d.polygon([tuple(p) for p in l.boundary], outline=(0,0,255), width=3)
dr.resize((dr.width//3, dr.height//3)).save(sys.argv[2])
for l in seg.lines[:3]: print(l.baseline[:2], len(l.boundary))
