#!/bin/bash
# extract + segment (CPU) then OCR one book at a time on the capped GPU
cd "$(dirname "$0")/.."
for b in "$@"; do
  { time python -P scripts/extract_pages.py $b; } > work/debug/extract_$b.log 2>&1 || { echo "extract $b failed"; continue; }
  { time python -P scripts/segment.py $b; } > work/debug/seg_$b.log 2>&1 || { echo "seg $b failed"; continue; }
  OCR_DEVICE=cuda python -P scripts/ctc_infer.py models/ctc_lstm_v0_final.pt data/$b/hyp_ctc_v0.json "data/$b/lines/*.png" > work/debug/infer_$b.log 2>&1 || { echo "infer $b failed"; continue; }
  python -P scripts/textlayer_hyp.py $b > /dev/null 2>&1
  echo "$b: $(tail -n 1 work/debug/infer_$b.log)"
done
