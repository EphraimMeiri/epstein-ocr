#!/bin/bash
# Clean-up + rebuild of מבוא לנוסח המשנה (33109 + 33110): text, json, docx.  CPU only (CTC positions on CPU).
# hyp_v1_emph.json -> clean_hyp -> foreign (Tesseract re-read of Latin/Greek) -> clean_hyp -> toc_numbers
set -e
cd "$(dirname "$0")/.."
OUT=${1:-out/33109-33110_mavo_lenusach_hamishna.docx}
for b in 33109 33110; do
  python -X utf8 -P scripts/clean_hyp.py data/$b/hyp_v1_emph.json data/$b/hyp_v1_c0.json
  python -X utf8 -P scripts/foreign.py $b data/$b/hyp_v1_c0.json data/$b/hyp_v1_fx.json
  python -X utf8 -P scripts/clean_hyp.py data/$b/hyp_v1_fx.json data/$b/hyp_v1_clean.json
done
python -X utf8 -P scripts/book_text.py 33109 data/33109/hyp_v1_clean.json out/33109_mavo_lenusach_hamishna_ocr
# contents pages are in vol. 1 (unnumbered pages, so the paged json must exist first)
python -X utf8 -P scripts/toc_numbers.py 33109 data/33109/hyp_v1_clean.json out/33109_mavo_lenusach_hamishna_ocr.json data/33109/hyp_v1_final.json
cp data/33110/hyp_v1_clean.json data/33110/hyp_v1_final.json
python -X utf8 -P scripts/book_text.py 33109 data/33109/hyp_v1_final.json out/33109_mavo_lenusach_hamishna_ocr
python -X utf8 -P scripts/book_text.py 33110 data/33110/hyp_v1_final.json out/33110_mavo_lenusach_hamishna_vol2_ocr
python -X utf8 -P scripts/docx_ocr.py "$OUT" 'מבוא לנוסח המשנה — י"נ אפשטיין' 'ירושלים תש"ח (1948), חלק א–ב. טקסט: OCR אוטומטי (מודל שאומן על מבואות לספרות התנאים), כ־0.3% שגיאות תווים במדגם; קטעים בלועזית וביוונית ומספרי העמודים שבתוכן נקראו ב־Tesseract. מילים במרווח (הדגשה בדפוס) מודפסות במרווח.|מספרי העמודים [בסוגריים] ומספרי ההערות כבדפוס (hebrewbooks 33109, 33110). הערות שלא אותר סימונן בגוף הטקסט צורפו בסוף העמוד.' \
  "33109:data/33109/hyp_v1_final.json:out/33109_mavo_lenusach_hamishna_ocr.json:חלק א" \
  "33110:data/33110/hyp_v1_final.json:out/33110_mavo_lenusach_hamishna_vol2_ocr.json:חלק ב"
