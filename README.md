# ASCO Abstract Collection

This project collects ASCO abstract metadata using the public GraphQL endpoint
used by the ASCO website. That avoids Selenium for the main collection path and
is more courteous than driving an infinite-scroll page.

## Quick Test

The saved example search page corresponds to 2025 GU abstracts. A tiny run:

```bash
.venv/bin/python tools/asco_collect.py \
  --year 2025 \
  --meeting "Genitourinary Cancers Symposium" \
  --limit 2 \
  --out data/test_gu_2025.jsonl
```

## 2025 ASCO Annual Meeting

```bash
.venv/bin/python tools/asco_collect.py \
  --year 2025 \
  --meeting "ASCO Annual Meeting" \
  --out data/asco_2025_annual_meeting.jsonl \
  --delay 2 \
  --jitter 1
```

The collector resumes from the JSONL output file. If the run is interrupted,
run the same command again and already-written `presentation_id` values will be
skipped.

Long-running collection commands print progress to stderr, including page
number, total hits when ASCO reports it, written/skipped counts, elapsed time,
and an ETA when a target count is known.

## Outputs

- `data/*.jsonl`: one rich record per abstract, including full abstract HTML,
  plain text, DOI, ASCO URL, JCO DOI URL, meeting/session details, authors, and
  publication affiliations. ASCO author affiliations preserve the full
  `publicationOrganization` string and also include derived `location`, `city`,
  and `country` fields when the trailing text has a recognizable geographic
  suffix.
- `data/raw/asco/*.json`: cached raw ASCO GraphQL responses.
- `data/raw/jco/*.json`: optional cached DOI/JCO metadata attempts.

## Courteous Defaults

Uncached ASCO requests wait `--delay + random(0, --jitter)` seconds. Defaults
are `--delay 2` and `--jitter 1`. Search pages are paged deterministically, so
there is no browser scrolling loop.

Before scaling up, we checked the public guidance available on May 13, 2026.
ASCO's terms of use do not publish a numeric rate limit, and their automated
access language is restrictive, so the ASCO collector should stay deliberately
slow unless written permission or clearer API guidance is obtained. ChEMBL's
official web-service documentation explicitly supports paginated API retrieval,
including bulk-style access to complete resources, but also does not publish a
specific request-per-second limit. For ChEMBL, use the script defaults
(`--delay 0.25 --jitter 0.25`) for uncached rebuilds; for ASCO, keep
`--delay 2 --jitter 1`.

The optional `--include-jco` mode attempts to fetch each `ascopubs.org/doi/...`
page after a separate `--jco-delay` delay. In testing, ASCO GraphQL exposed the
author affiliations already, while the JCO DOI page returned HTTP 403 to a
simple script request, so JCO fetching is disabled by default.

## ESMO Congress Collection

The ESMO collector reads the public cslide programme list pages for numbered
presentations and posters/ePosters, follows pagination, caches HTML pages, and
writes meeting-neutral JSONL. It captures titles, authors, author place strings
as structured location fields, presentation numbers, session metadata, and
source provenance. ESMO author affiliations are left blank because the listing
does not expose institutions. Unnumbered session/programme items are skipped by
default; add `--include-unnumbered` if you need those records for schedule
analysis. The collector records whether an abstract tab exists, but
intentionally does not store full abstract body text.

```bash
.venv/bin/python tools/esmo_collect.py \
  --year 2025 \
  --category both \
  --out data/esmo_2025_congress.jsonl \
  --cache-dir data/raw/esmo/2025 \
  --delay 1 \
  --jitter 0.5
```

The collector reuses cached pages by default, so interrupted runs can be resumed
with the same command. Use `--refresh-cache` to refetch cached pages. Progress,
cache hits, fetched pages, raw counts, duplicate counts, and output path are
reported to stderr unless `--quiet` is set.

The cslide robots file currently disallows all paths. Because ESMO does not
provide an equivalent complete PDF/export source for poster listings, the ESMO
collector treats that robots rule as an advisory warning by default, uses a
browser-like user agent, and keeps uncached requests slow with delay plus
jitter. Add `--respect-robots` if you want robots disallow rules to be hard
errors.

## 2026 Annual Meeting Title Report

Install the Excel writer dependency:

```bash
.venv/bin/pip install -r requirements.txt
```

Build a cancer-focused drug vocabulary from ChEMBL:

```bash
.venv/bin/python tools/build_drug_vocabulary.py \
  --sqlite-out data/chembl_cancer.sqlite \
  --tsv-out resources/drugs_chembl_cancer.tsv \
  --delay 0.25 \
  --jitter 0.25
```

For a quick network smoke test, add `--limit 10`. The builder uses ChEMBL drug
indications, applies cancer/EFO/MeSH label matching, fetches molecule synonyms,
fetches mechanisms and molecular targets for selected cancer drugs, and writes
a SQLite database that can be used directly by the title report. If `--tsv-out`
is supplied, it also writes a human-readable TSV export. Raw API responses are
cached under `data/raw/chembl`. The builder reports each long stage to stderr:
OLS/EFO term lookup, indication scanning, molecule fetching, and
mechanism/target fetching, with elapsed time and ETA where the total is known.

Collect a small sample of 2026 ASCO Annual Meeting title records:

```bash
.venv/bin/python tools/asco_collect.py \
  --year 2026 \
  --meeting "ASCO Annual Meeting" \
  --limit 25 \
  --out data/asco_2026_annual_sample25.jsonl
```

Generate an Excel workbook from a JSONL file and the ChEMBL SQLite vocabulary:

```bash
.venv/bin/python tools/title_drug_report.py \
  --input data/asco_2026_annual_sample25.jsonl \
  --drug-db data/chembl_cancer.sqlite \
  --out data/asco_2026_annual_titles_sample25.xlsx
```

For a small user-maintained drug list, use an explicit CSV/TSV vocabulary:

```bash
.venv/bin/python tools/title_drug_report.py \
  --input data/asco_2026_annual_sample25.jsonl \
  --drugs resources/drugs_chembl_cancer.tsv \
  --out data/asco_2026_annual_titles_sample25.xlsx
```

The CSV/TSV drug list must include `name`; it may also include `aliases`, with
aliases separated by semicolons. The report supports optional case-insensitive
filters: `--first-author`, `--author`, and `--drug`.

`resources/drugs_sample.tsv` remains a small hand-edited fixture for tests and
experiments.

### LLM-Assisted Drug Discovery

The deterministic title report finds drugs that are already present in the
local ChEMBL vocabulary. To look for investigational agents or development
codes that ChEMBL matching misses, use the separate OpenAI-backed discovery
tool. Put your API key in a local `.env` file, which is ignored by git:

```bash
cp .env.example .env
# edit .env and set OPENAI_API_KEY
```

Run the LLM pass on the existing ASCO JSONL and ChEMBL SQLite vocabulary:

```bash
.venv/bin/python tools/title_llm_drug_discovery.py \
  --input data/asco_2026_annual_sample200.jsonl \
  --drug-db data/chembl_cancer.sqlite \
  --analysis-db data/asco_title_llm.sqlite \
  --out data/asco_2026_annual_titles_llm_sample200.xlsx \
  --model gpt-5-mini \
  --batch-size 20 \
  --resume
```

The tool sends only title-level public metadata to OpenAI: source record ID,
abstract number, title, and the ChEMBL drugs already found locally. It asks for
specific drug names that literally appear in the title, then marks each LLM
mention as either `chembl_matched` or `llm_only` by comparing against local
ChEMBL preferred names and aliases. `llm_only` means absent from the current
matcher, not necessarily new or investigational.

The same LLM pass also extracts title-supported `drug_type` values for each
named drug and a title-level `target_cancer`. These are conservative, literal
title extractions: the tool uses `NA` when the title does not state the drug
type or any cancer/disease mention, and it does not infer drug type from
suffixes such as `-mab` or `-nib`.

The LLM prompt and post-processing intentionally exclude classes, modalities,
and mechanisms such as `CDK4/6 inhibitors`, `PD-1 blockade`, `CAR T-cell
therapy`, `antibody-drug conjugates`, `aromatase inhibitor`, chemotherapy, and
radiotherapy. Parenthetical alternatives that look like code numbers, brand
names, INNs, or alternate drug names are retained as synonyms, for example
`tersolisib (LY4064809/STX-478)` becomes `tersolisib` with synonyms
`LY4064809` and `STX-478`. Mere abbreviations of a single drug name, such as
`BEV` for bevacizumab, are not retained as synonyms.

Raw OpenAI responses are cached under `data/raw/openai_title_drugs`, and parsed
mentions are stored in the separate analysis database. To inspect LLM-only
candidates:

```bash
sqlite3 data/asco_title_llm.sqlite \
  "select record_id, normalized_name, drug_type, confidence, reason
   from drug_mentions
   where match_category = 'llm_only'
     and is_therapeutic_agent = 1
   order by normalized_name;"
```

### Drug Vocabulary Inputs

`tools/title_drug_report.py` requires exactly one explicit vocabulary source:
`--drug-db` for SQLite, or `--drugs` for CSV/TSV. It does not silently choose
whichever vocabulary artifact happens to exist, because a stale TSV should not
override a newer database.

SQLite is the canonical store for the ChEMBL vocabulary because it can represent
one-to-many relationships such as aliases, indications, mechanisms, and
molecular targets. The TSV is retained because it is easy to inspect, review,
and edit by hand; it works well for quick experiments and tests; it is portable
to tools such as Excel and R; and it gives us a simple fallback export that is
independent of future database schema changes.

Some ChEMBL trade names are ordinary English words. Those aliases are preserved
in SQLite for auditability, but excluded from title matching when they are
likely to create false positives. The builder keeps drug-like aliases such as
research codes, aliases with digits or code-like punctuation, regulatory names,
and recognizable drug suffixes. Plain single-word aliases are checked with
`wordfreq`; by default, aliases with English Zipf frequency `>= 3.5` are
excluded. For `syn_type = OTHER`, broad biology phrases containing terms like
`growth factor`, `receptor`, `ligand`, `protein`, `antigen`, `cytokine`,
`interleukin`, `hormone`, `enzyme`, `fusion protein`, or `glycoprotein` are
also excluded because they are prone to describing biomarkers or disease
biology rather than drug mentions. Specific biology-target prefixes and exact
terms that should be suppressed for both canonical names and aliases belong in
`resources/biology_target_blocklist.txt`; this is the right place to add
experience-based false positives such as receptor-family terms. The file uses
line-oriented `prefix:` and `exact:` entries.

Some ChEMBL compounds have cancer indications but are not intended anti-cancer
drug title matches, such as anticoagulants or endogenous metabolic compounds.
Those belong in `resources/drug_blocklist.tsv`, which suppresses the canonical
drug name and all aliases from matching while preserving the full ChEMBL record
in SQLite. Both blocklists are matching filters, not deletion filters.

Excluded aliases have `include_for_matching = 0`, an `exclusion_reason`, and,
when available, `english_zipf`; TSV exports include only match-enabled drugs
and aliases. To inspect excluded aliases:

```bash
sqlite3 data/chembl_cancer.sqlite \
  "select d.name, a.alias, a.syn_type, a.english_zipf, a.exclusion_reason
   from drug_aliases a
   join drugs d on d.chembl_id = a.chembl_id
   where a.include_for_matching = 0
   order by lower(a.alias), d.name;"
```

To inspect excluded compounds:

```bash
sqlite3 data/chembl_cancer.sqlite \
  "select chembl_id, name, exclusion_reason
   from drugs
   where include_for_matching = 0
   order by lower(name);"
```

### Early-Development First-Author Report

For outreach-style review, build a separate expanded ChEMBL database that keeps
cancer-related records even when phase metadata is unknown or missing:

```bash
.venv/bin/python tools/build_drug_vocabulary.py \
  --sqlite-out data/chembl_cancer_all_phases.sqlite \
  --tsv-out resources/drugs_chembl_cancer_all_phases.tsv \
  --include-all-phases \
  --delay 0.25 \
  --jitter 0.25
```

Then generate an Excel workbook with one row per first author and qualifying
drug:

```bash
.venv/bin/python tools/early_author_report.py \
  --input data/asco_2026_annual_all.jsonl \
  --drug-db data/chembl_cancer_all_phases.sqlite \
  --llm-db data/asco_title_llm_2026_annual.sqlite \
  --out data/asco_2026_annual_early_drug_authors.xlsx
```

The report includes ChEMBL-matched title drugs with `max_phase <= 1`, phase 2
or mixed phase 2 records, unknown phase (`-1`), missing/preclinical phase, and
therapeutic `llm_only` title mentions. These are labeled separately in
`early_development_tier` so the workbook can be filtered before outreach.

The ASCO collector is resumable from the JSONL output file, and the LLM title
analysis is resumable with `--resume` through cached raw OpenAI responses. The
LLM tool prints batch progress, cache/OpenAI source, and cumulative mention
counts during long runs, plus elapsed time and ETA by batch.

### Citeline Investigator Email Backup Workflow

If Citeline cannot provide bulk investigator matching or API access, use the
supervised Playwright assistant to build a SiteTrove investigator query from
the early-author workbook. Install the browser dependency once:

```bash
.venv/bin/python -m playwright install chromium
```

Before hardening Citeline UI selectors, capture the live workflow with
Playwright codegen from an authenticated browser session:

```bash
.venv/bin/python -m playwright codegen https://clinicalintelligence.citeline.com/investigators/results
```

In the codegen browser, log in, add `TA/Disease/Patient Segment = Oncology`,
add two or three `Investigator All Names` terms, and stop before export. Do
not save or share credentials, cookies, tokens, or sensitive account details.
The assistant currently uses role/name selectors captured from this workflow;
rerun codegen if Citeline changes the UI.

First, smoke-test the extracted search names without opening Citeline:

```bash
.venv/bin/python tools/citeline_query_builder.py \
  --early-report data/asco_2026_annual_early_drug_authors_v5.xlsx \
  --names-out data/citeline/asco_2026_early_author_search_names.tsv \
  --dry-run
```

Before running Citeline or ASCO member-directory lookups, filter the
early-author workbook to remove authors from countries that are out of scope.
This saves time later because both lookup steps search every remaining unique
investigator name.

Then run the supervised browser assistant. It opens a persistent local Chromium
profile, lets you log in interactively, attempts to add
`TA/Disease/Patient Segment = Oncology`, adds full first-author names to
`Investigator All Names`, and stops before export. The launched Chromium
browser uses `--disable-gpu` to avoid graphics instability on WSL/Linux setups
where hardware acceleration is unreliable:

```bash
.venv/bin/python tools/citeline_query_builder.py \
  --early-report data/asco_2026_annual_early_drug_authors_v5.xlsx \
  --profile-dir data/citeline/playwright_profile \
  --names-out data/citeline/asco_2026_early_author_search_names.tsv
```

If using Citeline manually instead of the supervised browser assistant:

1. In the early-author report, delete or filter out investigators from
   countries that are out of scope.
2. Copy the remaining investigator names from the early-author report.
3. In Citeline SiteTrove, open the investigator search and select all
   investigator names in the `Investigator All Names` input.
4. Click the upload icon on that input field.
5. Paste the copied investigator names.
6. Run the search, then use Citeline's native Export workflow and select all
   columns.

Save the export under `data/citeline/`, then merge only perfect unique name
matches back into the ASCO workbook:

```bash
.venv/bin/python tools/citeline_merge_emails.py \
  --early-report data/asco_2026_annual_early_drug_authors_v5.xlsx \
  --citeline-export data/citeline/sitetrove_investigator_export_v5.xlsx \
  --out data/asco_2026_annual_early_drug_authors_v5_with_citeline_emails.xlsx
```

The merge adds audit columns including `citeline_match_status`,
`citeline_candidate_count`, candidate names/organizations, selected
name/organization/location, `citeline_match_reason`, and
`citeline_match_warnings`. Exact normalized name matching is still the first
gate. When one name maps to multiple Citeline records, the merge can select a
single high-confidence candidate using country, US state or Canadian
province/territory, and conservative institution matching. If the Citeline
export is missing optional location or organization fields, the merge does not
crash; it records warnings and leaves unresolved ambiguous rows for manual
review.

To look up ASCO member-directory emails after Citeline matching, use the
supervised ASCO myConnection workflow. It opens a persistent browser profile so
you can log in and complete email-based two-factor authentication manually,
then searches each unique first-author name, caches result HTML for resume, and
uses the same high-precision name/location/institution matcher:

```bash
.venv/bin/python tools/asco_member_lookup.py \
  --input data/asco_2026_annual_early_drug_authors_v5_with_citeline_emails.xlsx \
  --out data/asco_2026_annual_early_drug_authors_v5_with_all_emails.xlsx \
  --profile-dir data/asco_member/playwright_profile \
  --cache-db data/asco_member/asco_member_lookup.sqlite
```

For a smoke test, add `--max-names 5`. The output preserves the Citeline
columns and appends ASCO member-directory audit columns including
`asco_member_email`, match status, candidate names/organizations, selected
profile URL, reason, and warnings. It also adds `all_email_addresses`, which
combines ASCO and Citeline email addresses, deduplicates them
case-insensitively, and joins them with semicolons. ASCO addresses are listed
first because they are expected to be fresher than Citeline emails.

### Outlook Booth Invitation Mail Merge

After building the all-emails workbook, create booth-invitation drafts from a
Windows Python environment. Outlook automation uses Windows COM, so this step
must run on Windows rather than inside WSL. It uses your already signed-in
desktop Outlook profile and does not require storing mailbox credentials in the
project.

Set up Windows Python once from PowerShell:

```powershell
py -m venv "$env:USERPROFILE\venvs\asco-mailmerge"
& "$env:USERPROFILE\venvs\asco-mailmerge\Scripts\Activate.ps1"
python -m pip install --upgrade pip
python -m pip install openpyxl pywin32
```

The quoted `"$env:USERPROFILE\..."` form is intentional PowerShell syntax: it
expands to your Windows home directory and handles paths safely. The leading
`&` is PowerShell's call operator; it tells PowerShell to run the quoted
activation script or Python executable as a command. After activation, your
prompt should show something like `(asco-mailmerge)`. If PowerShell blocks the
activation script with an execution-policy message, allow it for just the
current shell and try activation again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
& "$env:USERPROFILE\venvs\asco-mailmerge\Scripts\Activate.ps1"
```

Run the draft workflow from Windows PowerShell against the WSL checkout. Adjust
the WSL distribution name if needed:

```powershell
cd "\\wsl.localhost\Ubuntu\home\jwelch\Projects\Abstracts\ASCO"

& "$env:USERPROFILE\venvs\asco-mailmerge\Scripts\python.exe" tools\outlook_mail_merge.py draft `
  --input data\asco_2026_annual_early_drug_authors_v5_with_all_emails.xlsx `
  --out data\asco_2026_annual_early_drug_authors_v5_with_email_tracking.xlsx `
  --template templates\asco_booth_invite_example.html `
  --reply-to booth@example.com `
  --max-rows 5
```

The `draft` action creates Outlook drafts only. It does not mark rows as sent.
Review the drafts in Outlook, then send tracked drafts explicitly. Before
sending, close open Outlook compose windows and avoid selecting/editing the
draft being sent. By default, `send-drafts` sends one message at a time with a
30-second delay plus up to 5 seconds of jitter between eligible drafts:

```powershell
& "$env:USERPROFILE\venvs\asco-mailmerge\Scripts\python.exe" tools\outlook_mail_merge.py send-drafts `
  --input data\asco_2026_annual_early_drug_authors_v5_with_email_tracking.xlsx `
  --out data\asco_2026_annual_early_drug_authors_v5_with_email_tracking_sent.xlsx
```

For a small test batch, add `--max-rows 5`. For a tiny controlled test where
you do not want to wait between messages, add `--no-delay`. If Outlook reports
an inline-response error for one row, close any open/selected draft compose
pane and rerun `send-drafts`; rows already marked `email_sent` are skipped, and
unsent rows with `send_error` are retried.

If `--input` and `--out` point to the same workbook, `send-drafts` does not
overwrite it in place. It writes a versioned output beside it instead, such as
`*_v1.xlsx`; if the input already ends in `_v1.xlsx`, the next output becomes
`*_v2.xlsx`.

Templates use a header block and HTML body. Workbook columns can be inserted
with `{{first_author}}`, `{{abstract_number}}`, or any other exact header name.
Optional blocks are included only when the referenced value is present:

```html
Subject: Visit us at ASCO
Template-Id: asco-booth-2026-v1
Reply-To: booth@example.com

<p>Dear {{first_author}},</p>
{{#if abstract_number}}<p>We saw abstract {{abstract_number}}.</p>{{/if}}
```

Local images in template HTML are embedded into Outlook drafts as inline
attachments. Relative image paths are resolved relative to the template file,
so `templates/asco_booth_invite_example2.html` can reference the logo beside it
with:

```html
<img src="thx_logo.png" alt="Theradex Oncology" />
```

The draft tool rewrites local image references to `cid:` URLs internally.
Existing `cid:`, `http:`, `https:`, and `data:` image sources are left as-is.

Template variables are read from Excel's cached cell values. If a referenced
cell contains a formula, open the workbook in Excel, let it calculate, and save
it before running the draft tool. The tool can read Excel's saved formula
result, but it cannot calculate formulas itself. For maximum predictability,
populate template-variable columns with literal values before a large send.

The tool adds tracking columns such as `email_sent`, `email_status`,
`email_to`, `email_reply_to`, `email_template_id`, `email_subject`,
`email_draft_created_at`, `email_sent_at`, `email_outlook_entry_id`, and
`email_error`. It sends or drafts at most one message per normalized recipient
email address per run, skips blank email rows, and skips rows already marked
sent. If an address bounces, edit `all_email_addresses`, clear the sent/status
tracking fields for that row, and rerun `draft`.
