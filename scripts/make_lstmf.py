"""Create tesseract .lstmf training files from line images + .gt.txt
usage: python -P scripts/make_lstmf.py MANIFEST OUTDIR LISTFILE [scale]"""
import sys, os, subprocess, unicodedata
import shutil
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
man, outdir, listfile = sys.argv[1:4]
scale = float(sys.argv[4]) if len(sys.argv) > 4 else 0.5
TESS = os.environ.get('TESSERACT') or shutil.which('tesseract') or r'C:\Program Files\Tesseract-OCR\tesseract.exe'
os.makedirs(outdir, exist_ok=True)
files = [l.strip() for l in open(man) if l.strip()]
def run(p):
    lid = os.path.splitext(os.path.basename(p))[0]
    base = os.path.join(outdir, lid)
    if os.path.exists(base + '.lstmf'):
        return base + '.lstmf'
    gt = unicodedata.normalize('NFC', open(p[:-4] + '.gt.txt', encoding='utf8').read().strip())
    im = Image.open(p).convert('L')
    im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.LANCZOS)
    im.save(base + '.tif')
    w, h = im.size
    with open(base + '.box', 'w', encoding='utf8') as f:
        f.write(f'WordStr 0 0 {w} {h} 0 #{gt}\n\t {w} {h} {w+1} {h+1} 0\n')
    open(base + '.gt.txt', 'w', encoding='utf8').write(gt)
    subprocess.run([TESS, base + '.tif', base, '--psm', '13', '--dpi', str(int(400 * scale)), 'lstm.train'], capture_output=True)
    return base + '.lstmf' if os.path.exists(base + '.lstmf') else None
with ThreadPoolExecutor(14) as ex:
    res = [r for r in ex.map(run, files) if r]
open(listfile, 'w').write('\n'.join(os.path.abspath(r).replace(os.sep, '/') for r in res) + '\n')
print(len(res), 'of', len(files))
