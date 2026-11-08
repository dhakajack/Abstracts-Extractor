# Oncology Meeting Outreach Pipeline

This project collects oncology meeting abstract and presentation metadata,
normalizes it into a shared JSONL record shape, identifies title-level drug
mentions, builds early-development first-author outreach workbooks, enriches
email addresses, and prepares tracked Outlook mail-merge drafts.

The source-specific pieces are intentionally thin collectors and enrichment
adapters. The downstream analysis and outreach tools operate on normalized
`meeting_record.v1` records.

## Pipeline Overview

1. Collect meeting records into JSONL.
2. Normalize source records as `meeting_record.v1`.
3. Build or reuse a ChEMBL oncology drug vocabulary.
4. Run deterministic title drug matching.
5. Run LLM-assisted title drug discovery for missed title drugs.
6. Generate an early-development first-author outreach workbook.
7. Enrich email addresses from Citeline and optional meeting-specific adapters.
8. Create and send tracked Outlook drafts.

Core downstream tools:

- `tools/meeting_records.py`: normalized record reader.
- `tools/meeting_spreadsheet_export.py`: meeting-goer search workbook export.
- `tools/title_drug_report.py`: deterministic title drug report.
- `tools/title_llm_drug_discovery.py`: LLM-assisted title drug discovery and title annotations.
- `tools/early_author_report.py`: early-development first-author outreach workbook.
- `tools/citeline_query_builder.py`: helper for Citeline investigator search setup.
- `tools/citeline_browser.py`: direct SiteTrove Playwright actions used by the Citeline helper.
- `tools/citeline_merge_emails.py`: Citeline email merge using generic investigator matching.
- `tools/investigator_matcher.py`: reusable name/location/institution matcher.
- `tools/outlook_mail_merge.py`: Outlook draft/send workflow with tracking.

Source-specific tools:

- `tools/asco_collect.py`: ASCO-family GraphQL collector.
- `tools/abstractsonline_collect.py`: AbstractsOnline PP8/OE3 collector, first used for AACR.
- `tools/ash_collect.py`: ASH vmRevolution/m-anage collector.
- `tools/esmo_collect.py`: cslide collector for ESMO-family meetings.
- `tools/ena_collect.py`: EORTC cmSearchableProgramme collector for ENA.
- `tools/asco_member_lookup.py`: optional ASCO myConnection email enrichment adapter.

## Normalized Records

Collectors should write JSONL records with:

- `schema_version`: `meeting_record.v1`
- `source`: source family such as `asco` or `esmo`
- `record_id`: stable source record identifier
- `abstract_number`
- `title`
- `authors`: list of `name`, `affiliation`, `location`, `city`, `country`, `order`, and `role`
- `url`
- `doi`
- `journal_citation`
- `meeting`
- `session`
- `abstract`
- `source_metadata`: source-specific details that downstream tools should not depend on

`source_metadata` is for collector provenance, raw source identifiers, and
source-only details. Meeting-neutral downstream tools should not read it. If a
downstream step needs a value from `source_metadata`, either promote that
concept into the normalized record shape or keep the behavior in a
source-specific adapter.

ASCO records use ASCO `contentId` as `record_id`. Numbered ESMO-family records
use the configured prefix plus abstract number, for example `ESMO2026-387P`;
unnumbered programme items fall back to the cslide card ID. AbstractsOnline
records use the configured prefix plus presentation ID, for example
`AACR2026-9771`.

Validate collector output before running downstream reports:

```bash
.venv/bin/python tools/meeting_records.py validate data/meeting_records.jsonl
```

## Meeting Search Workbook

Export any normalized collector JSONL file to a one-sheet Excel workbook for
meeting-goer searching:

```bash
.venv/bin/python tools/meeting_spreadsheet_export.py \
  --input data/asco_2026_annual.jsonl \
  --out data/asco_2026_annual_meeting_search.xlsx
```

The workbook keeps one row per abstract or presentation. Search-friendly
columns such as title, session, abstract text, first author, all authors,
tracks, presentation type, poster board number, funding, and trial registry
number appear first. Complete nested collector data is preserved at the right
as JSON columns for authors, meeting, session, abstract, and source metadata.

## Setup

Create a local virtual environment and install dependencies:

```bash
.venv/bin/pip install -r requirements.txt
```

For OpenAI-backed title drug discovery, create a local `.env` file:

```bash
cp .env.example .env
# edit .env and set OPENAI_API_KEY
```

Generated data, caches, workbooks, SQLite databases, browser profiles, and raw
responses belong under `data/` and are ignored by Git.

## Collect Meeting Records

### ASCO-Family Meetings

The ASCO collector uses ASCO's public GraphQL endpoint, caches raw responses,
resumes from existing normalized JSONL output, and writes one
`meeting_record.v1` record per presentation.

Small GU smoke test:

```bash
.venv/bin/python tools/asco_collect.py \
  --year 2025 \
  --meeting "Genitourinary Cancers Symposium" \
  --limit 2 \
  --out data/test_gu_2025.jsonl
```

Annual Meeting example:

```bash
.venv/bin/python tools/asco_collect.py \
  --year 2026 \
  --meeting "ASCO Annual Meeting" \
  --out data/asco_2026_annual.jsonl \
  --delay 2 \
  --jitter 1
```

The collector preserves the full ASCO `publicationOrganization` value as author
`affiliation`. When the trailing affiliation text looks geographic, it also
adds conservative derived `location`, `city`, and `country` fields.

### ESMO-Family Meetings

The ESMO collector establishes a Chromium session to pass cslide's JavaScript
challenge, then downloads and caches the server-rendered list pages through the
same browser context. It collects Presentations, Posters, and ePosters, follows
pagination, checks the advertised result count, deduplicates across catalogues,
and writes `meeting_record.v1` JSONL. It captures title, available authors,
author place strings, presentation number, session metadata, and source
provenance. Pre-meeting oral records may expose only a speaker; those fallback
people have role `Speaker` and `source_metadata.author_source = "speakers"`.
The collector does not store full abstract body text.

Annual ESMO example:

```bash
.venv/bin/python tools/esmo_collect.py \
  --year 2026 \
  --category all \
  --out data/esmo_2026_congress.jsonl \
  --cache-dir data/raw/esmo/2026 \
  --delay 1 \
  --jitter 0.5
```

Install Chromium once with `.venv/bin/playwright install chromium` if the
Playwright browser executable is not already present. Add `--refresh-cache` to
redownload the programme after ESMO updates its metadata.

ESMO-family meeting example using TAT 2025:

```bash
.venv/bin/python tools/esmo_collect.py \
  --year 2025 \
  --meeting-slug tat2025 \
  --meeting-name "ESMO TAT" \
  --record-prefix TAT2025 \
  --category presentations \
  --limit 200 \
  --out data/tat2025_200.jsonl \
  --cache-dir data/raw/esmo/tat2025 \
  --delay 1 \
  --jitter 0.5
```

Unnumbered session/programme items are skipped by default. Add
`--include-unnumbered` only when schedule records are wanted.

ESMO membership/directory pages investigated so far do not expose recipient
email addresses client-side; visible directory messaging appears to be handled
server-side. For now, ESMO-family outreach should use Citeline enrichment rather
than a membership-directory email lookup adapter.

### AbstractsOnline Meetings

The AbstractsOnline collector uses the JSON API behind PP8 online itinerary
planners. AACR is the first supported use case, but the collector is keyed by
AbstractsOnline meeting ID so it can be reused for other meetings on the same
platform when their planner is public.

Find the meeting ID from the planner URL. For example, in
`https://www.abstractsonline.com/pp8/#!/21436`, the meeting ID is `21436`.
A quick manual check is to open the matching meeting metadata endpoint,
`https://www.abstractsonline.com/oe3/Program/21436/Meeting`; a valid public
planner ID should return meeting metadata. The collector also checks that the
planner module is active before it starts collecting records.

AACR 2026 sample:

```bash
.venv/bin/python tools/abstractsonline_collect.py \
  --meeting-id 21436 \
  --year 2026 \
  --meeting-name "AACR Annual Meeting" \
  --source aacr \
  --record-prefix AACR2026 \
  --limit 200 \
  --out data/aacr_2026_sample200.jsonl \
  --cache-dir data/raw/abstractsonline/aacr2026 \
  --delay 1 \
  --jitter 0.5
```

Author names are preserved as displayed. When AbstractsOnline author blocks
list multiple affiliation markers for an author, the collector uses the first
affiliation and keeps the raw markers in `source_metadata`.

AACR membership/directory resources have not provided displayed recipient email
addresses suitable for automated enrichment. Treat Citeline as the email source
for AACR/AbstractsOnline workflows unless a future source-specific adapter is
added.

### ASH Annual Meeting

The ASH collector reads the public HTML program at
`onlineprogram.hematology.org`. It enumerates Oral Abstract Session and Poster
Abstract Session pages directly, follows their paper links, and writes one
`meeting_record.v1` record per paper. It does not use the keyword form,
reCAPTCHA, browser automation, or the retired vmRevolution event API.

ASH 2026 smoke test:

```bash
.venv/bin/python tools/ash_collect.py \
  --year 2026 \
  --meeting-name "ASH Annual Meeting" \
  --record-prefix ASH2026 \
  --limit 5 \
  --out data/ash_2026_smoke5.jsonl \
  --cache-dir data/raw/ash/2026 \
  --delay 1 \
  --jitter 0.5
```

Remove `--limit 5` and change `--out` to `data/ash_2026.jsonl` for the
complete collection. The collector is deliberately sequential. Before every
uncached request it waits one second plus up to half a second of random jitter
by default, retries HTTP 429 and server errors with backoff, honors
`Retry-After`, and caches raw HTML. Cache hits do not wait or make a network
request.

ASH publishes late-breaking abstracts separately. After they become available,
rerun the same complete command with `--refresh-cache`; existing record IDs are
skipped and newly listed papers are appended. A full refresh still needs to
revisit the program and session pages to discover new IDs.

Session result cards are the authoritative source for author-to-affiliation
mapping because some paper detail pages omit affiliation markers. All source
markers and affiliations are retained in `source_metadata`, while the first
listed affiliation is normalized for downstream reporting. ASH pages do not
expose recipient email addresses; use Citeline for email enrichment.

ASH covers many hematology topics that are not cancer outreach targets. Review
ASH outputs carefully to exclude non-cancer hematology abstracts; this is
usually most efficient on the early drug author report after title-drug
discovery has narrowed the record set.

### ENA Symposium

The ENA collector reads the anonymous EORTC `cmSearchableProgramme` JSON API
and writes submitted posters, poster spotlights, and proffered oral abstracts
as `meeting_record.v1` records. Invited talks, chairs, moderators, and schedule
placeholders are excluded. Before the abstract embargo lifts, records contain
the public title, presentation number, presenter, institution, country, and
session metadata; unavailable abstract text is left empty.

ENA 2026 collection:

```bash
.venv/bin/python tools/ena_collect.py \
  --year 2026 \
  --out data/ena_2026.jsonl
```

After the 4 November 2026 abstract release, bypass the cached pre-embargo
responses and rebuild the same output file:

```bash
.venv/bin/python tools/ena_collect.py \
  --year 2026 \
  --refresh-cache \
  --out data/ena_2026.jsonl
```

The refresh preserves stable record IDs while adding abstract text and any
structured co-authors that EORTC makes public. Raw JSON responses are cached
under `data/raw/ena/YEAR` by default.

## Drug Vocabulary And Title Reports

Build a cancer-focused ChEMBL vocabulary:

```bash
.venv/bin/python tools/build_drug_vocabulary.py \
  --sqlite-out data/chembl_cancer.sqlite \
  --tsv-out resources/drugs_chembl_cancer.tsv \
  --delay 0.25 \
  --jitter 0.25
```

Generate a deterministic title drug workbook:

```bash
.venv/bin/python tools/title_drug_report.py \
  --input data/asco_2026_annual.jsonl \
  --drug-db data/chembl_cancer.sqlite \
  --out data/asco_2026_annual_titles.xlsx
```

Run the LLM-assisted pass for title drugs and title annotations:

```bash
.venv/bin/python tools/title_llm_drug_discovery.py \
  --input data/asco_2026_annual.jsonl \
  --drug-db data/chembl_cancer.sqlite \
  --analysis-db data/asco_2026_annual_title_llm.sqlite \
  --out data/asco_2026_annual_titles_llm.xlsx \
  --model gpt-5-mini \
  --batch-size 20 \
  --resume
```

The LLM tool sends title-level public metadata only: `record_id`, abstract
number, title, and local ChEMBL matches. It extracts named therapeutic agents
that literally appear in the title, title-supported drug type, target cancer,
commercial-author signal, and drug use context.

## Early-Author Outreach Workbook

Build an outreach workbook from normalized meeting records, ChEMBL metadata,
and optional LLM results:

```bash
.venv/bin/python tools/early_author_report.py \
  --input data/asco_2026_annual.jsonl \
  --drug-db data/chembl_cancer.sqlite \
  --llm-db data/asco_2026_annual_title_llm.sqlite \
  --out data/asco_2026_annual_early_drug_authors.xlsx
```

The workbook puts outreach columns first, including first-author name,
country, city, affiliation, drug name, drug type, use context, target cancer,
abstract number, and title. Diagnostic columns such as `record_id`,
`source_url`, ChEMBL IDs, match reasons, and all detected drugs are grouped to
the right.

Runtime rule of thumb from ASCO combined-run benchmarks: budget about
5 seconds per 100 input meeting records for `early_author_report.py`. In that
benchmark, elapsed time scaled roughly linearly, max RSS and minor page faults
per row declined slightly at larger sizes, and no major page faults were seen.

## Email Enrichment

Before email enrichment, filter the early-author workbook to the countries and
rows that are in scope. This saves time because each enrichment step searches
every remaining unique investigator name.

### Citeline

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

### ASCO Member Lookup

For ASCO-family outreach, the optional ASCO myConnection adapter can enrich
Citeline output. It opens a persistent Chromium profile so you can log in and
complete two-factor authentication manually, then caches search results for
resume:

```bash
.venv/bin/python tools/asco_member_lookup.py \
  --input data/asco_2026_annual_early_drug_authors_with_citeline_emails.xlsx \
  --out data/asco_2026_annual_early_drug_authors_with_all_emails.xlsx \
  --profile-dir data/asco_member/playwright_profile \
  --cache-db data/asco_member/asco_member_lookup.sqlite
```

For a smoke test, add `--max-names 5`.

## Outlook Mail Merge

Outlook automation runs from Windows Python with `pywin32`, not WSL. It uses
the signed-in desktop Outlook profile and does not store mailbox credentials in
the project.

Set up Windows Python once from PowerShell:

```powershell
py -m venv "$env:USERPROFILE\venvs\meeting-mailmerge"
& "$env:USERPROFILE\venvs\meeting-mailmerge\Scripts\Activate.ps1"
python -m pip install --upgrade pip
python -m pip install openpyxl pywin32
```

Create draft messages:

```powershell
cd "\\wsl.localhost\Ubuntu\home\jwelch\Projects\Abstracts\ASCO"

& "$env:USERPROFILE\venvs\meeting-mailmerge\Scripts\python.exe" tools\outlook_mail_merge.py validate `
  --input data\asco_2026_annual_early_drug_authors_with_all_emails.xlsx `
  --template templates\asco_booth_invite_example2.html

& "$env:USERPROFILE\venvs\meeting-mailmerge\Scripts\python.exe" tools\outlook_mail_merge.py draft `
  --input data\asco_2026_annual_early_drug_authors_with_all_emails.xlsx `
  --out data\asco_2026_annual_early_drug_authors_with_email_tracking.xlsx `
  --template templates\asco_booth_invite_example2.html `
  --reply-to booth@example.com `
  --max-rows 5
```

Review drafts in Outlook, then send tracked drafts:

```powershell
& "$env:USERPROFILE\venvs\meeting-mailmerge\Scripts\python.exe" tools\outlook_mail_merge.py send-drafts `
  --input data\asco_2026_annual_early_drug_authors_with_email_tracking.xlsx `
  --out data\asco_2026_annual_early_drug_authors_with_email_tracking_sent.xlsx
```

Tracking columns include `email_sent`, `email_status`, `email_to`,
`email_reply_to`, `email_template_id`, `email_subject`,
`email_draft_created_at`, `email_sent_at`, `email_outlook_entry_id`, and
`email_error`.

Templates are HTML files with a small header block. Workbook columns can be
inserted with `{{first_author}}`, `{{abstract_number}}`, or any other exact
header name. Local images referenced from the template are embedded inline into
Outlook drafts.

The `validate` command is read-only. It checks template variables, recipient
columns, sendable/skipped/already-sent row counts, tracking column status, and
local template images without creating drafts or sending email.

## Operational Notes

- Keep uncached ASCO requests slow unless written permission or clearer API
  guidance is obtained.
- The ESMO/cslide collector treats robots disallow rules as advisory warnings
  by default and keeps requests courteous with delay plus jitter. Add
  `--respect-robots` for hard enforcement.
- ChEMBL vocabulary building is cache-backed and can be smoke-tested with
  `--limit 10`.
- Formula cells in mail-merge workbooks should be calculated and saved in Excel
  before running the Outlook tool.
- If Outlook reports an inline-response error, close open compose panes and
  rerun `send-drafts`; already-sent rows are skipped.

## Tests

Run the full suite:

```bash
.venv/bin/python -m unittest discover tests
```
