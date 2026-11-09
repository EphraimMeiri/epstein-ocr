"""Shared text normalisation.

Two levels:
  label_norm(s): transcription convention used for OCR ground truth / output
      - strip Hebrew points & cantillation (print nikud is sparse/inconsistent), bidi marks
      - unify quotes:  ״ “ ” „ ″ -> "     ׳ ‘ ’ ʼ ′ ` -> '
      - dashes – — ‐ ‑ -> -   (Hebrew maqaf ־ kept)
      - Hebrew presentation forms -> base letters
  key_norm(ch): aggressive per-char key for alignment (no spaces, brackets unified, etc.)
"""
import unicodedata, re

FN = ''          # footnote-reference placeholder in BY-derived text
POINTS = set(chr(c) for c in range(0x0591, 0x05C8)) - {'־', '׀', '׃', '׆'}
DROP = POINTS | {'‎', '‏', '‍', '‌', '﻿', '­', 'ﬞ', '̇', '̭'}
QD = {c: '"' for c in '״“”„″‟«»'}
QS = {c: "'" for c in "׳‘’ʼ′`‚"}
DASH = {c: '-' for c in '–—‐‑‒―'}
MAP = {**QD, **QS, **DASH, '׀': '|', '׃': ':'}

def label_char(ch):
    if ch in DROP:
        return ''
    if ch in MAP:
        return MAP[ch]
    o = ord(ch)
    if 0xFB1D <= o <= 0xFB4F:  # Hebrew presentation forms
        base = unicodedata.normalize('NFKD', ch)
        return ''.join(c for c in base if c not in DROP)
    return ch

def label_norm(s):
    s = ''.join(label_char(c) for c in s)
    return re.sub(r'\s+', ' ', s).strip()

BRK = {c: '(' for c in '()[]{}<>'}
FINALS = {}  # keep finals distinct
KEYMAP = {**BRK, '.': '.', ',': ',', ';': ',', ':': ',', '!': ',', '?': '?', '"': '"', "'": "'", '-': '-', '־': '-'}

def key_char(ch):
    """map a (label-normalised) char to its alignment key; '' to drop"""
    if ch.isspace():
        return ''
    ch = label_char(ch)
    if not ch:
        return ''
    if ch in KEYMAP:
        return KEYMAP[ch]
    return ch.lower()

def keyed(s):
    """return (keystring, idx) where idx[i] = index in s of key char i"""
    ks, idx = [], []
    for i, ch in enumerate(s):
        for k in key_char(ch):
            ks.append(k); idx.append(i)
    return ''.join(ks), idx
