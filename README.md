# Epstein OCR — training OCR from Ben-Yehuda texts + hebrewbooks scans

Goal: use the digitised text of J. N. Epstein's *מבואות לספרות התנאים* (Ben-Yehuda
[/read/37790](https://benyehuda.org/read/37790)) paired with its scan (hebrewbooks
[40976](https://hebrewbooks.org/40976)) to train an OCR model for the same press/era, apply it to
*מבוא לנוסח המשנה* (hebrewbooks [33109](https://hebrewbooks.org/33109), Jerusalem 1948), and give the
digital text exact printed page numbers.

## Results

Held-out test pages of 40976 (every 25th page, never trained on). CER/WER after label normalisation
(nikud stripped, quote/dash styles unified). "v0 labels" were built from the old text layer, so they are
unbiased with respect to the trained models.

| System | CER (v0 labels, 968 lines) | WER | CER (v1 labels, 1083 lines) |
|---|---|---|---|
| hebrewbooks existing text layer | 16.01% | 82.1% | 17.57% |
| Tesseract 5.4 `heb` (tessdata_best), stock | 4.80% | 19.6% | 5.30% |
| kraken 7 default CNN-BiLSTM (best = epoch 18, early-stopped) | 0.64% | 2.00% | 0.72% |
| **Custom CNN + 3×BiLSTM CTC (9.4M params), `models/ctc_lstm_v0_final.pt`** | **0.62%** | **1.99%** | **0.64%** |
| Custom, fine-tuned on v1 labels (`ctc_lstm_v1_final.pt`) | 0.62% | 1.97% | 0.57%* |
| Custom + kraken, Tesseract tie-break | 0.62% | 1.98% | – |

\* the v1-label gain is mostly the model learning v1 labelling conventions; on the unbiased v0 labels it is
unchanged, and on the target book hand checks favoured v0 (10 vs 5 adjudicated disagreements), so the
final 33109 text uses the v0 model. Ensembling did not help (Tesseract is too noisy on the fine
punctuation/digits where the strong models differ: 9/15 correct picks vs 10/15 for v0 alone).

Architecture verdict: both CTC line recognisers (kraken's default and the deeper custom CNN-BiLSTM) are
an order of magnitude better than stock Tesseract and ~25× better than the existing layer; they are
statistically tied with each other. The custom one trains faster on Windows (multi-worker loading; kraken
7 beta needs `--workers 0` there) and is what produced the outputs.

Target book 33109 (no ground truth): a hand check of 30 random lines against the scan gave
**~0.2–0.45% CER** (4–8 errors / 1826 chars; mostly tiny superscript digits, Latin sigla, `;` vs `:`).
Stock Tesseract disagrees with our model on 3.9% of characters there, consistent with the 40976 profile.

Roughly half of the remaining "errors" on 40976 are label noise (BY text differs from print, list
enumerators that BY stores as HTML numbering, line-boundary ambiguities).

Not completed: Tesseract fine-tuning (every attempt sat at 82–92% train BCER from the first iterations,
even with `--lang_is_rtl`; something in the Windows lstm.train data path disagrees with the trainer).

## Outputs (`out/`)

* `37790_mevoot_paged.md` / `.json` — the Ben-Yehuda text with printed page breaks `{{33}}` inline
  (727 page breaks) and every footnote with its printed page and printed note number
  (BY renumbers notes globally 1–4547; the print numbers them per chapter — 4531 recovered).
* `33109_mavo_lenusach_hamishna_ocr.md` / `.json` — OCR of מבוא לנוסח המשנה, one section per printed page
  (`## עמ' N`), lines as printed. 508/520 pages carry printed numbers (pages 1–9 are inferred: single-digit
  page numbers are too narrow for the segmenter; flagged `page_inferred` / `(מוסק)`). Front matter
  (title page with library stamp, TOC) is noisy. The segmenter splits touching lines (this 1948 print is
  set tighter than the training book; before the fix 4% of segments were merged line pairs).
* `33110_mavo_lenusach_hamishna_vol2_ocr.md` / `.json` — volume 2 (hebrewbooks
  [33110](https://hebrewbooks.org/33110), same 1948 printing), printed pages 509–1325 (818/821 pages
  numbered; the scan lacks p. 508; the stamp page, index title and errata sheet are unnumbered). The print
  itself repeats "1307"–"1308" (end of corrections / start of index); the repeats are marked `[כפול במקור]` /
  `page_duplicate_in_print`. The indexes (מפתחות) are multi-column tables: words are read well but the
  column structure is not preserved.
* Page-number rules (`book_text.py`): digit-only line at a page's top/bottom, accepted only if its offset
  from the pdf index matches the majority of up to 3 detected pages each side (an adjacent pair of misreads,
  935/936→995/996, used to vouch for itself); gaps filled only when both sides agree; ties allowed (a leaf missing from the scan shifts the offset); extrapolation only for printed numbers 1–9
  directly before a first detected number ≤ 10 (too narrow for the segmenter), flagged `page_inferred` / `(מוסק)`.
* `40975_mevoot_latsifrut_haamoraim_ocr.md` / `.json` — OCR of מבואות לספרות האמוראים (hebrewbooks
  [40975](https://hebrewbooks.org/40975), 1962), not hand-checked; 604/615 pages numbered (front matter left
  unnumbered; the scan lacks pp. 312–313). Ben-Yehuda has only its 4k-char *השלמות* (41022), which does not
  occur in the printed volume (supplementary material; only its section title matches p. 272), so it has no
  printed pages to map.
* Intermediate versions are in `work/out_intermediate/`.

### Word exports (real footnotes, printed page markers)

* `37790_mevoot_latsifrut_hatannaim.docx` — BY text, 4,548 Word footnotes carrying the *printed* note numbers
  (custom marks, so Word does not renumber), 723 inline page markers `[N]`, BY headings as Word headings.
* `33109-33110_mavo_lenusach_hamishna.docx` — both volumes; 4,190 footnotes, 95% linked to their marker in
  the text (the rest are attached at the end of their page), notes continuing onto the next page are merged
  (with the page marker inside the note), paragraphs rebuilt from line geometry, side-by-side parallel texts
  read column by column. Clean-up (data/3310x/hyp_v1_clean.json = `clean_hyp.py` → `foreign.py` →
  `clean_hyp.py` on hyp_v1_emph.json): library-stamp, watermark and picture garbage dropped; 312 German/
  Latin/English/Greek passages re-read by Tesseract; front-matter pages (title, dedication, contents)
  keep their printed lines, contents entries get a dot-leader tab before the page numbers, which are
  re-read by `toc_numbers.py` (169/173 by Tesseract + sequence check, 3 by hand: `data/33109/toc_fix.json`).
  In the .docx each Latin/Greek passage is wrapped in LRE…PDF so it shows as one left-to-right block, as
  printed (`docx_ocr.ltr`). Whole rebuild: `bash work/run_mlnm_clean.sh [OUT.docx]`.
* `38176_mevoot_latsifrut_haamoraim.docx` — מבואות לספרות האמוראים: Sefaria's text
  ([Introductions_to_Amoraic_Literature](https://www.sefaria.org.il/Introductions_to_Amoraic_Literature), sourced
  from Ben-Yehuda 38176, which is not public on BY) fetched by `scripts/parse_sefaria.py`, aligned to the 40975
  scan (16,771 lines) → `out/38176_mevoot_amoraim_paged.{md,json}` and the .docx with page markers and the
  printed note numbers (Sefaria renumbers some notes; ours are taken from the scan). Sefaria lacks part ד
  (דקדוקי ירושלמי, pp. 337–522, tables): those pages are spliced in from our OCR
  (`data/splice_38176.json`). On the 15,970 aligned lines our OCR differs from Sefaria by 1.37% CER
  (content 1.32%, incl. Sefaria-vs-print differences); the PDF layer by 15.1% (content 4.4%).
  The OCR-only version is in `work/out_intermediate/`.
* Built by `scripts/docx_by.py` / `scripts/docx_ocr.py` on `scripts/docxw.py` (raw OOXML, RTL). LibreOffice
  shows custom-mark footnote numbers twice in the note area; Word shows them once.

### Existing PDF text layer vs. our OCR

| | hebrewbooks text layer | ours |
|---|---|---|
| 40976 test pages, CER vs ground truth | 16.0% (6.2% ignoring spacing/bracket direction/quote style) | 0.62% (0.65%) |
| 33109, whole book, difference from our text* | 13.3% (3.5% ignoring spacing etc.), WER 78% | ~0.2–0.45% (hand check) |
| 33110, whole book, difference from our text* | 12.9% (4.3%) | – |

\* our text is ~0.3% off, so the difference ≈ the text layer's own error. Its typical faults: a space
before every punctuation mark, mirrored parentheses, letter-spaced emphasis read as separate letters,
`:`→`»`/`־`, plus genuine letter confusions.

### Emphasis (letter-spacing) — `scripts/emph.py`, `scripts/emph_by.py`

The print emphasises by letter-spacing (ש פ ו ר). Detection per word: the CTC model gives each letter's
position; the widest blank between adjacent letters (median over the word) relative to x-height is
bimodal — plain < 0.18, spaced 0.36–0.57 — threshold 0.25 (0.40 for the loosely set 300-dpi Mekhilta,
`data/14131/edition.json`). Against BY's bold on the Tannaim volume: 97.5% of the characters detected as
spaced are bold in BY; 80% of BY's bold is spacing (the rest: headings, lemmas, real bold — kept bold).
Output: `out/*_ocr.md` marks spaced words `<span class="spaced">…</span>`, `*_ocr.json` has
`emph: [[line, start, end, "spaced"], …]`; the .docx files print them letter-spaced. For BY/Sefaria texts
(`37790`, `38176`) `emph_by.py` carries the detection over via the alignment, so BY's bold splits into
spaced (as printed) and bold.
**Bold type is not marked in OCR'd text**: stroke-weight measurement can't separate it reliably here —
the Tannaim volume sets quoted lemmas in a lighter face, Tosefet Rishonim's body face is heavy and its
lemmas light, and single words vary by letter shape (`EMPH_BOLD=1` turns the experimental marking on).

### Fine-tuned model for new typefaces — `models/ctc_lstm_ft2_final.pt`

`scripts/pseudo_gt.py`: training lines without any digital text — lines where our OCR and the PDF's own
text layer agree; disagreements settled by a lexicon (BY, Sefaria, Tosefta Ki-Fshuta .docx, our Epstein
OCR) or by per-book letter-pair priors learned from the settled cases (e.g. our ח vs text layer ה:
text layer right 549/583 in 69850). 38k lines (Tosefet Rishonim 1–4, 69850 ×3, 4k Yerushalmi Kifshuto,
6k original Epstein lines), 4 epochs from v1. Hand-checked lines: Tosefet Rishonim 1.01% → 0.43% CER,
69850 2.63% → 0.73% (~700 chars each, indicative). On the Epstein test set it is slightly worse
(0.56% → 0.62%: missing spaces — pseudo labels don't verify spacing), so the Epstein books keep v1.

### Reading edition with structure — `out/edition/` (`scripts/edition/`)

A browsable edition built from the Word export, so far for מבוא לנוסח המשנה (`mevo`) and מבואות לספרות
התנאים (`tannaim`) (`out/edition/<slug>/index.html`; serve the project folder over HTTP to use the scan panel and contents
panel, e.g. `python -m http.server`, then open `/out/edition/`).

```
python scripts/edition/linesize.py         # letter height and line gaps from the scans, once (~1 min)
python scripts/edition/structure.py mevo   # Word → out/edition-data/mevo.structure.json
python scripts/edition/scans.py mevo       # page images, once (~90 MB, four-grey PNG)
python scripts/edition/build.py mevo       # → out/edition/mevo/*.html
```

`out/edition/` is the whole site (landing page, 404, `_headers`; ~106 MB with the scans) and is what gets
published, at epstein.editions.emeiri.org: `netlify deploy --prod --dir out/edition`. Working files stay
in `out/edition-data/`. Lost section numbers (". מר זוטרא" between 2. and 4.) are supplied from the
contents or the neighbours and shown as the edition's; "מסופקים:" in chapter X is a label over the
doubtful cases.

- **Structure** (`structure.py`): joins paragraphs that are single printed lines (14,768 Word paragraphs →
  12,470); places the printed contents (`scripts/edition/mevo_contents.txt`, transcribed and corrected
  against the scan, levels by indentation) on the body headings; then marks numbered examples (the series
  must count on: א) → ב), 1. → 2.; OCR'd look-alikes d)/δ)/6) for ד)/ו) and lost numbers are accepted when
  the count requires them; numbered variant notes `ב) lemma] …` are apparatus, not examples), and within
  examples and sections the source paragraphs (citation : quotation, comment), apparatus and argument.
  Contents entries with no heading line in the text (run-in terms in X, XIII) are placed at their page
  and shown in grey; where the body words a heading differently from the contents (or the OCR garbled
  it), a second tab in the contents file gives the start of the body's heading line.
- **Tannaim** (`BOOKS['tannaim']` in `structure.py`): the Word file is Ben-Yehuda's text with the print's
  page markers and note numbers (`docx_by.py`), so its paragraphs are real paragraphs: no line joining, its
  Heading styles are placed by the contents like any heading line, and the scan map comes from
  `out/37790_mevoot_paged.json`. Contents: `scripts/edition/tannaim_contents.txt` (parts at the top level,
  from the contents page of each part). The part title pages (pp. 263–268, 495–500) have no page marker, so
  headings may sit up to 7 pages before their printed page. No type size or blank lines yet (no
  `line_metrics.json` for 40976); the indexes, abbreviations and errata (pp. 747 ff.) are not in the text.
- **Citations in the running text** (`refs.inline`): besides the ↗ after a source paragraph's citation,
  every explicit Mishnah citation (tractate פ"x מ"y) and Bavli citation (tractate + folio and side) in the
  text links to Sefaria, unless its clause cites the Yerushalmi, Tosefta or a midrash (Mevo 6,897,
  Tannaim 2,252; a sample of 45 was all correct).
- **Layout from the scans** (`linesize.py`): the Word file keeps no type size or spacing, so each Word
  paragraph is aligned to its printed line (`data/<pdf>/lines.json`, `hyp_v1_final.json`) and measured:
  letters under 29 px are small type (apparatus, excursuses, evidence lists — shown small, hidden in
  "טיעון"), and a blank line above body text (≥75 px) ends a paragraph and the running example, or makes a
  short line a sub-heading. Cached in `out/edition-data/mevo.layout.json` (delete it after re-running linesize).
- **Index** (מפתחות, pp. 1307–1324): the general OCR read its three-column tables straight across, so the
  index is read again from the scans and replaces the Word text on its page. `index_seg.py` splits each page
  into full-width bands and table regions, a region into its columns, each line into text and page-number
  fields, and OCRs every field (`out/edition-data/index/lines.json`). `index_review.py` makes per-page
  packets (column images + draft); the drafts were proofread against the images into `review/pXXXX/proof.tsv`,
  and the page numbers were read a second time on their own (`numbers/pXXXX.tsv`); `index_compare.py` lists
  the rows where the two readings differ (all settled against the scan). The proofread transcriptions, the
  second reading and `lines.json` are kept in `data/33110/index/`, which `index_parse.py` falls back to. `index_parse.py` puts the rows in
  reading order (a section title or a blank band across all columns starts a region), fills the "—" dittos,
  makes Sefaria addresses for Mishnah and Bavli rows, checks page ranges and order, and checks that each
  row's opening words occur on the page it cites (93%; the misses are abbreviations) →
  `out/edition-data/mevo.index.json`. In the reader every page number links to its page.
- **Errata** (תיקוני טעויות, pp. 1325–1326): transcribed by hand from the scans into
  `data/33110/index/errata.tsv` (dittos written out; each "wrong" reading was checked to occur on the page it
  cites, 71 of 73, the other two by eye) and shown as a table in place of the scrambled Word text.
- **Reader** (`build.py`): one page per chapter / numbered section; contents panel; modes "מלא" and
  "טיעון" (examples folded to one line: number, source, start of quotation); footnotes as pop-ups and
  listed per printed page; scan panel following the scroll; jump to a printed page (`?p=54`, `#page-54`);
  "לעיל/להלן עמ' N" linked. The build fails unless the text of all pages equals the Word text and every
  footnote is complete.
- Glosses from the earlier hand annotation (`scripts/mevo_sections/`) label the examples they belong to.

## Other works the model should serve

Same author/press/era on hebrewbooks (found via its author/title search):

| hebrewbooks | Work | Notes |
|---|---|---|
| 33110 | מבוא לנוסח המשנה ח"ב (1948) | **done** (above) |
| 40975 | מבואות לספרות האמוראים (Magnes/Dvir 1962, 615 pp.) | **done** (above) |
| 14131 | מכילתא דרבי שמעון בן יוחאי, ed. Epstein–Melamed (1955, 366 pp.) | **done**: `out/14131_mekhilta_derashbi.docx` (`scripts/docx_edition.py`: printed lines with margin numbers + apparatus per page; pdf 308–312 handwritten notes and 359–362 photos marked, not OCR'd). 300 dpi scan. Sefaria's Mekhilta deRashbi is Hoffmann's 1905 text, not this edition |
| 69850 | פירוש הגאונים לסדר טהרות, ed. Epstein (Berlin 1921) | **done** with the fine-tuned model (~0.7% CER by hand sample): `out/69850_perush_hageonim_tohorot.docx` + `_ocr.{md,json}`. Run-in footnotes (`DOCX_NOTES=sup`: notes found by their smaller line height, split on the expected 1, 2, 3… sequence tolerating 3/8 misreads): 2,866 notes, 74% linked. Page numbers: 3 often read as 8, fixed by the run rule in book_text.py |
| (local) | Lieberman, הירושלמי כפשוטו (1934) | **done** (fine-tuned model): `out/lieb_hayerushalmi_kifshuto.docx` + `_ocr.{md,json}`; raised dot `·` output as `.` |
| (local) | Lieberman, תוספת ראשונים א–ד (1937–39) | **done** (fine-tuned model, ~0.4% CER by hand sample): `out/lieb_tosefet_rishonim.docx` (vols 1–4) + `out/lieb_tosefet_rishonim_{1..4}_ocr.{md,json}` |
| 38508 | דקדוק ארמית בבלית — *by K. Levias* (NY 1930) | not Epstein's; different press — not a good fit |

Running the pipeline on a new hebrewbooks scan: download via a real browser (Cloudflare), then
`extract_pages.py ID` → `segment.py ID` → `ctc_infer.py models/ctc_lstm_v0_final.pt …` (with
`OCR_DEVICE=cuda`, capped) → `book_text.py ID …`.

## Pipeline (`scripts/`)

1. `extract_pages.py` — pull the embedded 1-bit page images (~400 dpi) + existing text layer from the PDFs.
2. `segment.py` — fast projection-profile line segmenter (deskew, merge diacritic rows, split column
   gutters, split touching lines). kraken's `blla` took minutes per page here.
3. `parse_by.py` — Ben-Yehuda HTML → blocks/footnotes JSON with footnote-reference placeholders.
4. `align.py` — line ↔ BY alignment: k-mer diagonal voting, monotone page trajectory per stream
   (body / footnotes), semi-global DP refinement with wildcard slots for printed footnote numbers,
   book-wide boundary repair on word (and maqaf) boundaries, gap filling for short lines, printed
   footnote numbers by per-page sequence voting, printed page numbers by neighbour-consistent offsets.
   Run once with the old text layer (v0), then re-run with the trained model's readings (v1):
   v1 aligns 28,742 / 29,639 lines (the rest is mostly front/back matter absent from BY).
5. `export_gt.py` — page-level train/val/test splits (`idx%25==13` test, `==6` val).
6. `ctc_model.py`, `ctc_train.py`, `ctc_infer.py` — the custom recogniser (labels in bidi visual order,
   converted back with python-bidi, as kraken does).
7. `compile_arrow.py`, `ketos_capped.py`, `kraken_infer.py` — kraken 7 training/inference.
8. `evaluate.py`, `pagemap.py`, `book_text.py`.
9. `clean_hyp.py` — drop non-text lines from a hypothesis: hebrewbooks watermark, the Lubavitch library
   stamp, garbage read off pictures (Arabic/Cyrillic letters, stray | = < > /, scripts mixed in a word).
10. `foreign.py` — re-read non-Hebrew passages with Tesseract (`tessdata/`: deu, lat, eng, fra, grc, ell
   from tessdata_best). Positions from our model's CTC frames (the PDF text layer misplaces Latin words in
   RTL lines); the crop is read left to right as printed (Hebrew books set Latin chunks right-to-left, so
   e.g. `Oxon. 1705, De bibliorum textibus, Hody` is kept in print order); both language sets are tried
   and the more confident wins; < 55% confidence keeps our reading. Report: `*_foreign_report.json`.
   Arabic is not handled (no reliable model here).
11. `toc_numbers.py` — re-read a table of contents' page numbers (Tesseract, digits only, on the
   separate number pieces, dot leaders removed); a reading is kept if the entry starts at or after the
   previous one; written in reading order FIRST–LAST (shows as printed in RTL).

## GPU memory on Windows — important

On Windows the NVIDIA driver does not raise an out-of-memory error when CUDA work fills the GPU's
dedicated memory: it silently spills into shared system memory, and with Memory Integrity (HVCI) on,
that path can crash the whole machine (bugcheck 0x20001 HYPERVISOR_ERROR). Training and also uncapped
*inference* have done this.

**Rule: every CUDA process must call `scripts/gpusafe.py: cap_vram()` before allocating.** Recommended
system-wide guard: NVIDIA Control Panel → Manage 3D settings → *CUDA – Sysmem Fallback Policy* =
*Prefer No Sysmem Fallback* (turns the spill into an ordinary OOM error for every program).

Mitigations built in:

* hard VRAM cap: `cap_vram()` (inference), `--vram_frac 0.5` (custom trainer), `scripts/ketos_capped.py 0.5 …` (kraken);
* inference batched by total width (`OCR_MAX_COLS`, peak < 1 GB for a whole book);
* moderate batches (`--max_pixels 22000` ≈ 16 full-width lines ≈ 4–5 GB);
* fp32 (bf16 autocast was 3.4× slower);
* crash-resilient logs: `scripts/sysmon.ps1` → `work/debug/sysmon.csv` (dedicated vs shared GPU memory,
  temps, clocks, throttle reasons, RAM; WriteThrough), per-step `work/debug/train_steps.log` (fsync).

kraken 7.0.0b6 on Windows also needed: arrow datasets built via the Python API (CLI dropped `path`
format), a monkeypatch for `im_transforms=None` (bbox datasets otherwise all skipped), and
`--workers 0` (its resize transform is an unpicklable closure under spawn).

## License

Code and model: MIT. Texts, data and the published edition: CC BY 4.0. See [LICENSE](LICENSE).
