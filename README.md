# Abstracts-Extractor

**A modular scientific intelligence pipeline for oncology conference data**

Abstracts-Extractor is a Python framework for collecting, harmonizing and
analyzing scientific meeting information from heterogeneous oncology conference
platforms. Conference systems expose inconsistent structures, terminology,
author information and access mechanisms; a common record model makes that
information usable by shared analytical tools.

The current implementation identifies therapeutic agents in presentation titles,
generates searchable scientific workbooks, selects early-development drug/author
records, and supports investigator identification and supervised outreach.
It combines source adapters, ChEMBL-derived drug reference data, deterministic
matching, optional large language model (LLM) extraction and investigator entity
resolution. It does not perform clinical evidence synthesis or comprehensive
therapeutic landscape analysis.

## Architecture

**Keep source-specific collectors and enrichment adapters thin; run shared
analysis on normalized `meeting_record.v1` records.** Each new collector maps
its platform into this interface so existing reports can reuse it. Original
identifiers and source-specific metadata remain available for provenance.
Generic analytical tools use normalized fields rather than source internals.

Deterministic matching supplies an inspectable baseline. Model extraction
addresses vocabulary gaps under explicit evidence constraints. Conservative
matching retains ambiguous investigator identities for review; cached responses,
validation, stable IDs and supervised browser recovery support operation.
These mechanisms do not establish analytical accuracy by themselves.

```mermaid
flowchart TD
    P["ASCO GraphQL · AbstractsOnline PP8/OE3<br/>ESMO cslide · ASH HTML · EORTC programme"] --> C[Source-specific collectors]
    C --> N[Normalization and schema validation]
    N --> J["meeting_record.v1 JSONL<br/>source IDs and provenance retained"]
    J --> W[Searchable meeting workbook]
    V[ChEMBL-derived vocabulary] --> D[Deterministic title report]
    J --> D
    V --> L[Optional LLM title discovery and annotations]
    J --> L
    L --> DB[Analysis SQLite and cached responses]
    J --> E[Early-development drug and investigator report]
    V --> E
    DB --> E
    E -.-> T[Optional sourced drug-type enrichment]
    E -.-> I[Optional investigator matching and contact enrichment]
    T -.-> I
    I -.-> O[Optional supervised Outlook drafts and tracking]
```

The early-development report CLI currently **requires an existing LLM analysis
database**. Direct meeting and deterministic drug reports do not require model
processing. Citeline and Outlook are optional downstream integrations.
[Architecture and artifacts](docs/ARCHITECTURE.md) explains the dependencies.

## Supported collectors and status

This independent project has five implemented collector families and shared
reporting tools. External interfaces and metadata availability can change.

| Meeting family | Collection platform | Important limitation |
| --- | --- | --- |
| ASCO | GraphQL | Available presentation and author metadata vary |
| AACR; compatible planners | AbstractsOnline PP8/OE3 | Public planner/module required; other meetings need checking |
| ESMO family | cslide HTML through Chromium | No full abstract bodies; some oral items expose speakers only |
| ASH | Public HTML programme | Non-cancer hematology topics need filtering |
| EORTC / ENA | cmSearchableProgramme JSON | Embargoed bodies/co-authors may be unavailable |

Every collector maps available information into `meeting_record.v1`. Platform
compatibility does not mean every hosted meeting has been tested. Publication
timing, embargoes, author detail and abstract availability differ.
[Collector commands and limitations](docs/COLLECTORS.md) cover each source.

## Installation and quick start

Use Python 3.10+ for the source syntax; the local suite was checked with Python
3.10.12. There is no tested multi-version support matrix. From the repository root:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Dependencies include openpyxl for Excel, Beautiful Soup for HTML, pycountry,
wordfreq, Playwright, python-dotenv and the OpenAI SDK. The requirements file
installs browser/model libraries too, but basic collection and reporting do not
need browser binaries, an API key or a commercial subscription.

This small example collects two ASCO GU 2025 records, validates them and writes
a searchable workbook:

```bash
.venv/bin/python tools/asco_collect.py \
  --year 2025 --meeting "Genitourinary Cancers Symposium" \
  --limit 2 --out data/test_gu_2025.jsonl
.venv/bin/python tools/meeting_records.py validate data/test_gu_2025.jsonl
.venv/bin/python tools/meeting_spreadsheet_export.py \
  --input data/test_gu_2025.jsonl --out data/test_gu_2025_meeting_search.xlsx
```

Use a new output path for the first run: ASCO resumes existing IDs and `--limit`
counts newly written records. This requires network access and appropriate
access to the source; availability is not guaranteed. It needs no ASCO directory
membership, LLM key, Citeline access or Outlook. There is no standalone offline
sample dataset; tests contain synthetic examples.

Install Chromium with `.venv/bin/playwright install chromium` for ESMO or browser
integrations. Optional model tools require `OPENAI_API_KEY` (copy `.env.example`
to `.env` and set it) and model access. Citeline requires authorized commercial
access; ASCO directory enrichment requires a manual authenticated session.
Outlook automation requires Windows desktop Outlook and Windows Python with
`pywin32`; see [setup](docs/OUTREACH.md). Core reports can run on Linux/WSL.

## Hybrid deterministic and LLM-assisted analysis

ChEMBL supplies cancer-related drug names, synonyms and development metadata.
The vocabulary builder caches source responses, retains rich reference data and
alias-exclusion reasons in SQLite, and can export a reusable matching TSV.
Deterministic title matching uses eligible names/aliases and word boundaries.
It is local and inspectable, but can miss new investigational codes or agents
absent from the selected reference data.

An optional model pass recomputes local matches and requests literal named
agents, title-supported drug types, disease indications and drug-use context.
It sends **record ID, abstract number, title, first-author name and affiliation,
and local drug matches**. Affiliation supplies a commercial-author signal.
Abstract bodies, co-author lists, contact fields and Citeline exports are not
sent by this title-discovery tool. A separate optional sourced type-enrichment
tool uses web research; it has a different evidence contract.

Prompts request `NA` for unsupported drug types; structured output and parser
filters do not guarantee faithful extraction. Model mentions carry vocabulary
membership categories, confidence and reasons; SQLite and JSON caches preserve
results for reuse. Review errors and omissions.
[Analysis](docs/ANALYSIS.md) describes the extraction contract and cache limitations.

**Synthetic illustration:** assume ABC-123 is absent from the reference vocabulary.

> Phase I evaluation of investigational agent ABC-123 in advanced KRAS-mutant colorectal cancer

| Analytical stage or field | Illustrative result |
| --- | --- |
| Deterministic vocabulary matching | No matching therapeutic agent |
| LLM-assisted agent identification | `ABC-123` |
| Target cancer | KRAS-mutant colorectal cancer |
| Drug type | `NA` — not established by the title |
| Drug-use context | `interventional` |

This illustrates recognition of an explicitly named agent beyond the vocabulary
while leaving unsupported type information unknown. It is not an actual model
response, validation result or measured performance claim. The
[detailed example](docs/ANALYSIS.md#synthetic-illustration-not-a-benchmark)
explains schema fields, locally assigned classifications and limitations.

The analytical workflow is:

1. Build or reuse the ChEMBL-derived oncology drug vocabulary.
2. Generate a model-free deterministic title drug report from normalized records.
3. Optionally run LLM-assisted title discovery and annotation. This is a separate
   analytical path that recomputes local matching rather than consuming the
   deterministic Excel workbook.
4. Generate the early-development drug and investigator report using normalized
   records, vocabulary SQLite and the **required existing LLM analysis database**.

See the [complete runnable analytical workflow](docs/ANALYSIS.md#quick-start-analytical-workflow)
for commands, configuration options and limitations.

The reference build may take substantial time; the small dataset may yield no
early-development candidates. For a model-free drug report, use the committed
TSV with `--drugs resources/drugs_chembl_cancer.tsv` instead of `--drug-db`.
Early-development selection is heuristic, combining ChEMBL phase metadata,
title filters and reportable model-only mentions; vocabulary absence does not
establish development phase.

## Applications, data and documentation

Implemented workflows include searchable workbooks, title drug reports,
model-assisted annotations, early-development investigator reports, contact
matching, and personalized Outlook drafts with separate tracked sending.
Potential extensions include cross-conference databases, therapeutic and
institutional landscapes, competitive intelligence and collaboration planning;
these require additional analytical methods and validation.

Normalized records contain source/record IDs, title, ordered author objects,
meeting/session/abstract metadata, URLs and provenance. Missing values reflect
source availability. `source_metadata` holds source-only details; shared analysis
should not depend on it. JSONL is the primary analytical input; raw caches,
vocabulary/model SQLite databases and final workbooks have separate roles.
Generated datasets, caches and profiles belong under ignored `data/`.

| Guide | Contents |
| --- | --- |
| [Architecture](docs/ARCHITECTURE.md) | Components, dependencies and output artifacts |
| [Data model](docs/DATA_MODEL.md) | Schema, provenance, validation and workbook export |
| [Collectors](docs/COLLECTORS.md) | Source-specific commands, refresh behavior and limitations |
| [Analysis](docs/ANALYSIS.md) | Reference building, matching, model contracts and early reports |
| [Sourced drug types](docs/drug_type_enrichment.md) | Optional web-assisted enrichment |
| [Investigator matching](docs/INVESTIGATOR_MATCHING.md) | Identity decisions and ASCO directory adapter |
| [Citeline operations](docs/CITELINE.md) | Commercial export/merge, selectors, batches and recovery |
| [Outreach](docs/OUTREACH.md) | Windows setup, templates, validation, drafts and tracking |
| [Operations](docs/OPERATIONS.md) | Caching, tests, performance evidence and troubleshooting |

## Testing and reliability

```bash
.venv/bin/python -m unittest discover tests
```

The automated suite covers collector parsing, schema validation, architectural
boundaries, deterministic drug matching, model annotation handling, investigator
entity resolution, workbook generation, browser state transitions and email
tracking.

In the December 2026 tracked-files-only verification using Python 3.10.12,
**265 of 267 tests passed, with two skipped and no failures**. The skipped tests
depend on untracked local ASCO directory reference pages, which are not public
repository prerequisites. This is a dated verification result, not a continuously
maintained test count; see the [verification record](docs/PUBLIC_RELEASE_REVIEW.md#verification).

Tests use synthetic data and mocked integrations and require no commercial
database access, OpenAI API key or Outlook. They establish software behavior
under tested conditions, not live third-party platform availability or formal
analytical precision and recall. [Testing details](docs/OPERATIONS.md#tests)
include local reference-page limitations. The historical local report-generation
timing observation and its missing benchmark conditions are preserved in
[Operations](docs/OPERATIONS.md#performance-evidence).

## Data access and responsible use

The software is distributed under the [MIT license](LICENSE). The bundled
ChEMBL-derived reference vocabularies are distributed separately under
[CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/); see
[third-party notices](THIRD_PARTY_NOTICES.md) for attribution, provenance and
input-specific licensing terms. MIT does not grant rights to third-party content,
databases or services. Public technical access does not establish permission to
collect, process or redistribute data. Users must assess applicable access,
licensing, privacy and communication conditions. Commercial integrations require
appropriate access and confer no independent data rights.

The ESMO/cslide collector respects applicable robots.txt directives by default.
Collection remains subject to source access conditions and licensing requirements;
see [access policy details](docs/COLLECTORS.md#robots-policy-and-network-access).
Keep credentials, profiles, generated data and contact information
outside version control. Review recipients and content before drafting/sending;
human review alone does not establish permission for outreach.

## Development context

Abstracts-Extractor is an independent project developed by Jack Welch, MD, PhD, a physician-scientist with a background in oncology clinical development, experimental therapeutics and computational biology.

The project combines domain-informed architectural design, conventional programming and AI-assisted software development, with an emphasis on reusable scientific infrastructure, evidence-grounded analysis and practical research workflows.
