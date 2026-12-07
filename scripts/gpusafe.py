"""GPU safety on Windows with Memory Integrity (HVCI) on.

When a CUDA process exhausts dedicated VRAM, the Windows NVIDIA driver silently spills into shared
system memory ("sysmem fallback"); with HVCI that path can end in bugcheck 0x20001 (HYPERVISOR_ERROR).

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
