# Drug analysis and early-development reports

[Project overview](../README.md)

## Quick-start analytical workflow

The commands below continue the [collection-to-workbook quick start](../README.md#installation-and-quick-start).
Run them from the repository root after collecting `data/test_gu_2025.jsonl`.
The deterministic report and model discovery are separate paths: the model tool
recomputes local matching from JSONL and SQLite, not the deterministic workbook.
The early-author CLI requires the model analysis database, whether newly created
or reused from a matching run.

```bash
# Network-backed reference build; reuse the SQLite database on later runs.
.venv/bin/python tools/build_drug_vocabulary.py \
  --sqlite-out data/chembl_cancer.sqlite --tsv-out data/drugs_chembl_cancer.tsv
.venv/bin/python tools/title_drug_report.py \
  --input data/test_gu_2025.jsonl --drug-db data/chembl_cancer.sqlite \
  --out data/test_gu_2025_titles.xlsx
# Optional model branch: API key and model access required.
.venv/bin/python tools/title_llm_drug_discovery.py \
  --input data/test_gu_2025.jsonl --drug-db data/chembl_cancer.sqlite \
  --analysis-db data/test_gu_2025_title_llm.sqlite \
  --out data/test_gu_2025_titles_llm.xlsx --resume
# Requires the analysis database produced above (or an existing matching run).
.venv/bin/python tools/early_author_report.py \
  --input data/test_gu_2025.jsonl --drug-db data/chembl_cancer.sqlite \
  --llm-db data/test_gu_2025_title_llm.sqlite \
  --out data/test_gu_2025_early_drug_authors.xlsx
```

The reference build may take substantial time; reuse the SQLite database on
later runs. The small dataset may yield no early-development candidates. The
optional model step requires an API key and model access. For deterministic
reporting without SQLite construction, use the [committed TSV](#reference-data-and-deterministic-matching).
The following sections retain larger-meeting command variants and explicit
model, batch-size, delay and jitter options.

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

The LLM request includes `record_id`, abstract number, title, first-author name,
first-author affiliation, and local ChEMBL matches. It is prompted to extract named therapeutic agents
that literally appear in the title, title-supported drug type, target cancer,
commercial-author signal, and drug use context.

## Early-Author Outreach Workbook

Build an outreach workbook from normalized meeting records, ChEMBL metadata,
and an existing LLM analysis database:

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

For the historical runtime observation and its limits, see [Operations](OPERATIONS.md#performance-evidence).

## Reference data and deterministic matching

[build_drug_vocabulary.py](../tools/build_drug_vocabulary.py) selects cancer
indications using ontology identifiers (including OLS descendant seeding) and
keyword matching, then retrieves ChEMBL molecules, synonyms, mechanisms and
targets. By default, indications lacking development-phase metadata are excluded;
`--include-all-phases` retains them. `--skip-ols` and `--skip-mechanisms` reduce
those respective lookups. Raw responses are cached under `data/raw/chembl`;
`--refresh-cache` bypasses them and `--limit 10` limits scanned indication
records for a smoke run, not the number of final drugs.

SQLite retains one-to-many indications, aliases, mechanisms and targets.
Drug and biology-target blocklists, short/ambiguous alias filters, and common
English word frequencies control matching eligibility. Excluded aliases and
reasons remain inspectable in SQLite; TSV exports include matching vocabulary.
Defaults use [drug_blocklist.tsv](../resources/drug_blocklist.tsv) and
[biology_target_blocklist.txt](../resources/biology_target_blocklist.txt).
Rebuilds replace the vocabulary tables, so use a separate output for comparisons.

[title_drug_report.py](../tools/title_drug_report.py) matches canonical names and
eligible aliases case-insensitively with alphanumeric/hyphen boundaries. Longer
spans suppress contained matches; canonical names are deduplicated. It does not
infer agents from classes or perform semantic classification. Optional
`--first-author`, `--author`, and `--drug` filters are substring filters.

To reuse a committed vocabulary without building SQLite or accessing ChEMBL:

```bash
.venv/bin/python tools/title_drug_report.py \
  --input data/test_gu_2025.jsonl \
  --drugs resources/drugs_chembl_cancer.tsv \
  --out data/test_gu_2025_titles.xlsx
```

A TSV is sufficient for this report. The LLM and early-author CLIs require the
richer SQLite database; a committed TSV is not a replacement for it.

## Title-constrained model extraction

[title_llm_drug_discovery.py](../tools/title_llm_drug_discovery.py) recomputes
local matches from JSONL and SQLite. It does **not** read the deterministic
workbook. All selected titles are submitted, including those with known matches.
The prompt requests known and new named agents; the parser labels mentions
`chembl_matched` or `llm_only` using normalized names against vocabulary terms.
These labels describe vocabulary membership, not independently verified truth.

The request includes the first-author name and affiliation as well as title,
abstract number, record ID and local drug matches. It does not include abstract
bodies, co-author lists, contact fields or commercial investigator exports.
Affiliation supplies the `author_is_commercial` signal; this is not inferred
from title text. `target_cancer` and `drug_use_context` are title-level fields.
Use context is `interventional`, `other`, or `ambiguous`. Mention fields include
`span_text`, `normalized_name`, `synonyms`, `drug_type`, `confidence`, `reason`,
and `is_therapeutic_agent`.

Prompts request literal named agents and title-supported drug types, using `NA`
for unsupported type information. Class-only language and regimen acronyms are
excluded. The parser filters generic modalities, some study-name artifacts,
unexpected record IDs and duplicates; it does not comprehensively verify every
returned span against the title. Structured output and prompt constraints do
not guarantee factual accuracy. Review both false positives and omissions.

Results persist in `llm_runs`, `drug_mentions`, `title_annotations` and batch
status tables in SQLite, plus JSON responses under `data/raw/openai_title_drugs`.
`--resume` reuses response files keyed by model, prompt version and batch inputs.
The current cache key includes affiliation but omits first-author name despite
sending it; it is not a complete fingerprint of the outbound request. Each
invocation creates a run; reporting defaults to the latest run. Use `--run-id`
for a specific existing run and keep inputs consistent when reusing results.

## Synthetic illustration (not a benchmark)

Title: “Phase I evaluation of investigational agent ABC-123 in advanced
KRAS-mutant colorectal cancer”. Assume ABC-123 is absent from the vocabulary.

| Stage or field | Illustrative result |
| --- | --- |
| Deterministic matches | None |
| `span_text`, `normalized_name` | `ABC-123` |
| `match_category` (assigned locally) | `llm_only` |
| `drug_type` | `NA`, since no modality/mechanism is stated |
| `target_cancer` | `KRAS-mutant colorectal cancer` |
| `drug_use_context` | `interventional` |

The model also returns confidence, reason and therapeutic-agent status; these
need review. Commercial-author classification requires the separately supplied
affiliation. The table illustrates the contract, not an actual response or
accuracy claim. The early-author workbook displays an unsupported type as
`an investigational agent` rather than inventing a classification.

## Early-development selection and dependencies

[early_author_report.py](../tools/early_author_report.py) requires `--llm-db` and
loads its latest run even when individual records have no model annotations.
Its internal row builder has defaults for missing annotations, but the CLI
cannot run with no analysis database. Direct meeting search and deterministic
title reports remain available without model processing. Reusing an existing
analysis database avoids new API calls.

The report excludes titles detected as late phase, selects ChEMBL compounds by
molecule-level `max_phase` (missing/preclinical, unknown, up to phase 1, or phase
2/mixed), and includes reportable LLM-only therapeutic mentions. Vocabulary
absence is not proof of early development. ChEMBL phase is not necessarily the
phase of the particular study. LLM-only mentions are not filtered to high
confidence alone. Equivalent ChEMBL entries and LLM synonyms are collapsed;
blocklists and compound-name handling suppress some unwanted rows.

Each qualifying drug produces an author/report row, rather than one row per
abstract. `drug_source`, development tier/reason, ChEMBL identifiers, model
confidence/reason and source URL provide review context. Country and affiliation
quality depend on available source metadata. An ESMO speaker fallback may be
reported in the first-author position; inspect roles in normalized records.

## Separate, sourced drug-type enrichment

[Drug-type enrichment](drug_type_enrichment.md) documents the optional
`enrich_drug_types.py` stage. Unlike title discovery, it requires hosted web
search and uses external evidence to refine placeholder drug types. It sends
drug names and selected scientific row contexts, excluding author/contact
fields. It writes a new workbook with source URLs and audit fields, retaining
SQLite and JSON caches. This is an additional model/service dependency and is
not needed for the core collection or deterministic reporting workflow.
