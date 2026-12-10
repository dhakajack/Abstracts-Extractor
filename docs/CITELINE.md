# Citeline browser operations

[Project overview](../README.md)

Requires authorized Citeline/SiteTrove access. See [Investigator matching](INVESTIGATOR_MATCHING.md) for identity-resolution decisions.

Build a search-name list or run the supervised Citeline browser helper:

```bash
.venv/bin/python tools/citeline_query_builder.py \
  --early-report data/asco_2026_annual_early_drug_authors.xlsx \
  --names-out data/citeline/asco_2026_annual_names.tsv \
  --dry-run
```

To drive the Citeline query page with Playwright after reviewing the dry-run
names, omit `--dry-run`. The helper keeps the existing login/query-builder flow,
adds each batch with Citeline's Investigator All Names bulk upload, filters on
Oncology, exports all columns, saves downloads, clears the name set, and starts
the next batch. Batch size defaults to 100.

```bash
.venv/bin/python tools/citeline_query_builder.py \
  --early-report data/combined/esmo_all_collected_early_drug_authors.xlsx
```

Downloads default to a `download/` child directory beside the early-report
workbook. The default export prefix is `citeline-<batch-size>`, producing files
such as `citeline-100_001.xlsx`. Existing files are not overwritten; a numeric
suffix is added if needed.
For a slower Citeline session, resume, or smoke test, use the focused overrides:

```bash
.venv/bin/python tools/citeline_query_builder.py \
  --early-report data/combined/esmo_all_collected_early_drug_authors.xlsx \
  --batch-size 50 \
  --batch-start 3 \
  --batch-limit 1 \
  --download-dir data/citeline/esmo_all_collected_downloads
```

Citeline sometimes leaves either the full filter panel or the Investigator All
Names input subpanel closed after a batch transition. If the full panel is
collapsed, the helper expands it through the scoped
`data-testid="tooltipToggleButton"` toggle, then clicks the named filter button
and verifies the bulk upload control is visible before importing names.
After a completed batch is cleared, Citeline may collapse that input subpanel
asynchronously. If the first direct click does not leave the bulk upload panel
visible, the helper retries the same named filter button once after the normal
selector timeout. This retains the useful retry from the earlier workflow
without its forced or JavaScript click fallbacks.
After selecting the Oncology filter, the helper waits for Citeline's visible
loading spinner to appear and disappear before checking the filter chip; it
also waits for the spinner after each bulk upload before exporting.
After clicking Export, it locates the All Columns input by its stable
`name="exportColumnOptions"` and `value="allColumns"` attributes. Because
Citeline visually hides that native MDL radio input, the helper clicks its
visible associated label and verifies that the input is selected before
clicking Continue.
The helper still falls back to prompts if Citeline blocks the Export, Continue,
bulk upload, or clear-set click. Browser actions use one confirmed DOM selector
and verify the resulting page state; selector failures go to supervised manual
recovery rather than forced, JavaScript, or generic fallback clicks.
An export is not considered complete until its Playwright download has been
saved successfully to `--download-dir`; save failures enter the manual export
fallback instead of clearing the current investigator set.
If the Oncology filter is already present and should not be touched, pass
`--skip-oncology-filter`.
The helper clears any stale Investigator All Names group before the first
selected batch and clears every successfully exported batch, including the
final batch. After each clear, it waits briefly for Citeline's spinner; if a
spinner is seen, it waits for it to clear.
If a detected spinner remains stuck, the helper pauses for manual recovery and
verifies that it is gone. It stops the run rather than exporting or advancing
while Citeline still reports that it is loading.
The clear-set fallback targets the set-level X at the far right of the
Investigator All Names group, not the small X on an individual investigator
chip. Citeline currently marks that control as
`button.group-remove[title="Remove group"]`.
The helper saves the download object associated with each export into
`--download-dir` before clearing the batch, which avoids losing files that
Chrome shows in the download bubble but stores in a temporary Playwright
location.
After Oncology filter setup, the helper checks for Citeline's `span.value`
filter chip with value `Oncology`. If found, it skips manual confirmation;
otherwise it pauses so you can verify the filter.

The Citeline investigator search should filter on topic area = Oncology.
If searching manually, use the Investigator All Names option and hit the
upload symbol. A file can be uploaded, but is usually more convenient just
to paste names into a text area. In the same window, select "Contains"
for name matching. When the investigator list is populated, export it with
all columns.

To measure how long Citeline's Investigator All Names loading spinner takes to
clear for a fixed 100-name upload, run the spinner probe:

```bash
.venv/bin/python tools/citeline_spinner_probe.py \
  --early-report data/combined/esmo_all_collected_early_drug_authors.xlsx
```

The probe opens the same persistent Playwright browser profile, waits for you
to confirm that the Citeline query builder is ready, applies the Oncology topic
area filter, then uploads the same 100-name batch every 15 minutes until
interrupted. Results are appended to
`data/citeline/citeline_spinner_probe.tsv`. A five-minute spinner timeout is
logged as a result; at the next scheduled upload, the script reloads if the
spinner is still visible, clears the current query groups, reapplies Oncology,
and uploads again. If Citeline logs out or the upload controls
disappear, the script logs the error, rings the terminal bell, and keeps trying
a full query reset at later scheduled uploads. If you want the earlier
supervised behavior, pass `--manual-recovery-prompt` to pause for console
confirmation after upload or clear errors. After hard reloads, the probe also
opens Citeline's collapsed filter panel by clicking the `keyboard_arrow_right`
filter-wrapper toggle before using filter buttons.

Citeline search and export names are not fully consistent with meeting author
strings. The early-author workbook includes a `paste_into_citeline` helper
column that keeps surname punctuation such as apostrophes and hyphens, removes
most accent marks, preserves German umlauts, removes periods from initials, and
uses `Last, First M` style because that has produced more specific Citeline
searches than first-name-first initials.

Curated Citeline name aliases live in `resources/citeline_name_aliases.tsv`.
Use this file only for known exceptions where a meeting author name and a
Citeline canonical name are confirmed to refer to the same person, such as a
nickname or middle-name preference. The query builder adds canonical alias names
to the Citeline search list by default. Disable this for troubleshooting with
`--no-aliases`, or provide another TSV with `--alias-file`.

Citeline manual name batches may need to be exported in chunks. Combine those
same-schema workbooks before merging emails:

```bash
.venv/bin/python tools/combine_excel_workbooks.py \
  "data/citeline/AACR_*.xlsx" \
  --out data/citeline/aacr_combined.xlsx
```

The combiner checks that the header row matches in every input workbook, keeps
the first header row only, and appends subsequent data rows. Glob patterns work
quoted as above or unquoted if your shell expands them.

After exporting investigator results from Citeline, merge email matches:

```bash
.venv/bin/python tools/citeline_merge_emails.py \
  --early-report data/asco_2026_annual_early_drug_authors.xlsx \
  --citeline-export data/citeline/sitetrove_investigator_export.xlsx \
  --out data/asco_2026_annual_early_drug_authors_with_citeline_emails.xlsx
```

The merge uses exact normalized name matching first, then conservative
country/subdivision/institution context to resolve high-confidence duplicates.
It also indexes several context-required weak name variants to handle common
Citeline/meeting differences: initials versus full names, full middle names
versus initials, compound surnames where Citeline includes an extra leading or
trailing surname token, and curated nickname or middle-name aliases. These weak
matches never select on name alone; they must pass the same context gates.
Ambiguous rows remain unresolved with audit columns for review.

