"""Write .gt.txt files next to line images and train/val/test manifests.

usage: python -P scripts/export_gt.py BOOK ALIGNJSON TAG [maxerr]
  -> data/BOOK/lines/<id>.gt.txt ; data/splits/TAG_{train,val,test}.txt (absolute image paths)
split by pdf page index: idx%25==13 -> test, idx%25==6 -> val, else train
"""
import json, sys, os
book, aj, tag = sys.argv[1:4]
maxerr = float(sys.argv[4]) if len(sys.argv) > 4 else 0.25
A = json.load(open(aj, encoding='utf8'))['lines']
os.makedirs('data/splits', exist_ok=True)
root = os.path.abspath(f'data/{book}/lines')
# remove stale gt files
for f in os.listdir(root):
    if f.endswith('.gt.txt'):
        os.remove(os.path.join(root, f))
sp = {'train': [], 'val': [], 'test': []}
for lid, a in A.items():
    pg = int(lid[1:5])
    s = 'test' if pg % 25 == 13 else 'val' if pg % 25 == 6 else 'train'
    lim = 0.4 if s == 'test' else maxerr      # looser for test: less selection bias toward easy lines
    if not a.get('gt') or (a['stream'] != 'pn' and (a['err'] > lim or not a.get('fnok', True))):
        continue
    open(f'{root}/{lid}.gt.txt', 'w', encoding='utf8').write(a['gt'])
    sp[s].append(f'{root}/{lid}.png'.replace('\\', '/'))
for s, v in sp.items():
    open(f'data/splits/{tag}_{s}.txt', 'w').write('\n'.join(sorted(v)) + '\n')
    print(s, len(v))
