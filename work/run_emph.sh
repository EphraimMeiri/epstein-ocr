#!/bin/bash
# emphasis detection (and fresh OCR text) for every OCR'd book, one GPU job at a time (capped)
cd "$(dirname "$0")/.."
EMPH_REUSE=1 python -X utf8 -P scripts/emph.py apply models/ctc_lstm_v1_final.pt 40976 data/40976/hyp_v1_emph.json
for spec in 33109:v1 33110:v1 40975:v1 14131:v1 69850:ft2 lieb_tr1:ft2 lieb_tr2:ft2 lieb_tr3:ft2 lieb_tr4:ft2 lieb_yk:ft2; do
  b=${spec%%:*}; m=${spec##*:}
  EMPH_REUSE=1 OCR_DEVICE=cuda python -X utf8 -P scripts/emph.py apply models/ctc_lstm_${m}_final.pt $b data/$b/hyp_${m}_emph.json 2>&1 | tail -n 1 || echo "$b failed"
done
