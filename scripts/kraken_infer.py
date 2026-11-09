"""Recognise pre-segmented line images with a kraken 7 model -> {line_id: text}
usage: python -P scripts/kraken_infer.py MODEL.safetensors OUT.json MANIFEST   (KRAKEN_DEVICE, default cpu)"""
import sys, os, json
from PIL import Image
from kraken.tasks import RecognitionTaskModel
from kraken.configs import RecognitionInferenceConfig
from kraken.containers import Segmentation, BBoxLine

def main():
    mp, out, man = sys.argv[1:4]
    dev = os.environ.get('KRAKEN_DEVICE', 'cpu')
    model = RecognitionTaskModel.load_model(mp)
    cfg = RecognitionInferenceConfig(bidi_reordering='R', device=1 if dev == 'cpu' else [int(dev.split(':')[-1])],
                                     accelerator='cpu' if dev == 'cpu' else 'gpu',
                                     num_threads=int(os.environ.get('KRAKEN_THREADS', '6')))
    files = [l.strip() for l in open(man) if l.strip()]
    res = {}
    for i, p in enumerate(files):
        im = Image.open(p)
        lid = os.path.splitext(os.path.basename(p))[0]
        seg = Segmentation(type='bbox', imagename=p, text_direction='horizontal-rl', script_detection=False,
                           lines=[BBoxLine(id=lid, bbox=(0, 0, im.width, im.height), text_direction='horizontal-rl')])
        recs = list(model.predict(im, seg, cfg))
        res[lid] = recs[0].prediction if recs else ''
        if i % 500 == 0:
            print(i, flush=True)
    json.dump(res, open(out, 'w', encoding='utf8'), ensure_ascii=False)
    print(len(res), '->', out)

if __name__ == '__main__':
    main()
