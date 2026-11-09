"""GPU safety for this machine (Windows + HVCI + RTX laptop GPU).

When a CUDA process exhausts dedicated VRAM, the Windows NVIDIA driver silently spills into shared
system memory ("sysmem fallback"); on this machine that path ends in bugcheck 0x20001 (HYPERVISOR_ERROR).
Four crashes so far, each with dedicated VRAM at ~11.9/12.2 GB right before the end.

Every script that touches CUDA must call cap_vram() before allocating anything. With the cap, overflow
becomes an ordinary torch.OutOfMemoryError instead of a machine crash.
"""
import os

DEFAULT_FRAC = float(os.environ.get('OCR_VRAM_FRAC', '0.5'))

def cap_vram(frac: float = DEFAULT_FRAC):
    import torch
    if torch.cuda.is_available():
        torch.cuda.set_per_process_memory_fraction(frac)
        return True
    return False
