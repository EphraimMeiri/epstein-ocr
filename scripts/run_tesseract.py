"""Run tesseract on a manifest of line images -> {line_id: text}
usage: python -P scripts/run_tesseract.py MANIFEST OUT.json TESSDATA LANG [scale]"""
import sys, os, json, subprocess, tempfile
import shutil
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
man, out, tdir, lang = sys.argv[1:5]
scale = float(sys.argv[5]) if len(sys.argv) > 5 else 1.0
TESS = os.environ.get('TESSERACT') or shutil.which('tesseract') or r'C:\Program Files\Tesseract-OCR\tesseract.exe'
files = [l.strip() for l in open(man) if l.strip()]
tmp = tempfile.mkdtemp()
def run(p):
    lid = os.path.splitext(os.path.basename(p))[0]
    src = p
    if scale != 1.0:
        im = Image.open(p).convert('L'); im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
        src = os.path.join(tmp, lid + '.png'); im.save(src)
    r = subprocess.run([TESS, src, 'stdout', '--tessdata-dir', tdir, '-l', lang, '--psm', '7', '--dpi', str(int(400 * scale))],
                       capture_output=True)
    return lid, r.stdout.decode('utf8', 'replace').strip()
with ThreadPoolExecutor(14) as ex:
    res = dict(ex.map(run, files))
json.dump(res, open(out, 'w', encoding='utf8'), ensure_ascii=False)
print(len(res))
