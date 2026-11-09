"""Run the ketos CLI with a hard per-process VRAM cap (avoids Windows sysmem-fallback, which crashed
this machine under HVCI) and a crash-resilient GPU-memory log line every 20 s.

usage: python -P scripts/ketos_capped.py VRAM_FRAC DEBUGLOG -- <ketos args...>
"""
import sys, os, time, threading

def main():
    frac = float(sys.argv[1]); dbg_path = sys.argv[2]
    assert sys.argv[3] == '--'
    args = sys.argv[4:]
    import torch
    torch.cuda.set_per_process_memory_fraction(frac)
    os.makedirs(os.path.dirname(dbg_path) or '.', exist_ok=True)
    f = open(dbg_path, 'a', buffering=1, encoding='utf8')
    def log(msg):
        f.write(time.strftime('%H:%M:%S') + ',' + msg + chr(10)); f.flush(); os.fsync(f.fileno())
    log(f'start,ketos {" ".join(args)},vram_frac={frac}')
    def mon():
        while True:
            try:
                log(f'mem,alloc_MB={torch.cuda.memory_allocated() >> 20},reserved_MB={torch.cuda.memory_reserved() >> 20},peak_MB={torch.cuda.max_memory_allocated() >> 20}')
            except Exception as e:
                log(f'memerr,{e}')
            time.sleep(20)
    threading.Thread(target=mon, daemon=True).start()
    # Work around kraken 7.0.0b6 bug: datasets are built with im_transforms=None, then add() sets
    # `self.transforms.valid_norm` for bbox (line-strip) arrow files -> AttributeError -> every file
    # skipped ("No training data"). setup() later replaces transforms anyway, so a placeholder is safe.
    import types
    from kraken.lib.dataset import recognition as R
    for cls in (R.ArrowIPCRecognitionDataset,):
        orig_init = cls.__init__
        def patched(self, *a, _orig=orig_init, **k):
            _orig(self, *a, **k)
            if self.transforms is None:
                self.transforms = types.SimpleNamespace()
        cls.__init__ = patched
    from kraken.ketos import cli
    sys.argv = ['ketos'] + args
    try:
        cli()
    finally:
        log('exit')

if __name__ == '__main__':
    main()
