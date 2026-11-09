"""Compile a manifest of line images (+ .gt.txt) into a kraken arrow dataset.
usage: python -P scripts/compile_arrow.py MANIFEST OUT.arrow [workers]"""
import sys
from kraken.lib.arrow_dataset import build_binary_dataset

if __name__ == '__main__':   # required on Windows (spawned worker processes re-import this module)
    files = [l.strip() for l in open(sys.argv[1]) if l.strip()]
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    build_binary_dataset(files, sys.argv[2], format_type='path', num_workers=workers)
    print('ok', len(files))
