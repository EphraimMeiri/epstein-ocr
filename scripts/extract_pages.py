"""Extract the embedded 1-bit page scans from hebrewbooks PDFs, plus the existing text layer (words with boxes)."""
import fitz, json, sys, os
book = sys.argv[1]
d = fitz.open(f'raw/pdf/{book}.pdf')
out = f'data/{book}'
layer = {}
os.makedirs(f'{out}/pages', exist_ok=True)
for i, p in enumerate(d):
    x = d.extract_image(p.get_images()[0][0])
    fn = f'{out}/pages/p{i:04d}.png'
    if not os.path.exists(fn):
        if x['ext'] == 'png': open(fn, 'wb').write(x['image'])
        else: fitz.Pixmap(d, p.get_images()[0][0]).save(fn)
    sx, sy = x['width'] / p.rect.width, x['height'] / p.rect.height
    dpi = sx * 72
    if dpi > 480:                     # e.g. 600 dpi scans: the segmenter/model are tuned for ~400 dpi
        from PIL import Image
        f = 400 / dpi
        im = Image.open(fn).convert('L')
        if im.width > 0.8 * x['width']:             # not yet rescaled
            im = im.resize((round(im.width * f), round(im.height * f)), Image.LANCZOS).point(lambda v: 255 if v > 140 else 0).convert('1')
            im.save(fn)
        sx, sy = sx * f, sy * f
    layer[i] = [[round(w[0]*sx), round(w[1]*sy), round(w[2]*sx), round(w[3]*sy), w[4], w[5], w[6]] for w in p.get_text('words')]
json.dump(layer, open(f'{out}/textlayer.json', 'w', encoding='utf8'), ensure_ascii=False)
print(book, len(d))
