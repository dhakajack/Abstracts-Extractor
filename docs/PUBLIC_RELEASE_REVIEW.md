# Public documentation review — 10 December 2026

[Project overview](../README.md)

## Result and scope

The README now introduces Abstracts-Extractor as a modular scientific intelligence
pipeline, with investigator identification and supervised outreach as implemented
downstream applications. It covers architecture and a Mermaid dependency graph,
collector status, installation and a small collection/validation/workbook quick
start, hybrid analysis, representative commands, documentation navigation,
testing, responsible use and independent development context.

Whitespace-delimited word counts (`len(text.split())`, including code and table
text): **3,251 original; 1,478 revised**. Detailed operations remain in linked
guides rather than the introductory README.

Only Markdown documentation changed. Runtime code, schemas, tests, dependencies,
configuration, templates, data, benchmark results and LICENSE remain unchanged.
The starting working tree was clean. No commits, pushes, history rewrites,
repository setting changes, live collection, directory/commercial searches,
Outlook actions or paid model calls were performed.

## Files and preservation map

Modified: `README.md`, `docs/drug_type_enrichment.md`, and
`handover_multi_meeting_expansion.md`. The latter now identifies its expansion
plans and “current” descriptions as historical; current guidance is linked.

New files and the original README sections they preserve:

| Original material | Destination |
| --- | --- |
| Pipeline overview and downstream/source tool inventory | [Architecture](ARCHITECTURE.md); README dependency graph replaces the misleading linear flow |
| Normalized records, IDs, field list, validation command | [Data model](DATA_MODEL.md) |
| Meeting search workbook command and column description | [Data model](DATA_MODEL.md#meeting-search-workbook) |
| Setup, API key and generated-file placement | README installation and data sections |
| ASCO, ESMO/TAT, AbstractsOnline/AACR, ASH and ENA commands and limitations | [Collectors](COLLECTORS.md) |
| ChEMBL build, deterministic report, LLM command and extraction description | [Analysis](ANALYSIS.md) |
| Early-author command, output columns and diagnostics | [Analysis](ANALYSIS.md#early-author-outreach-workbook) |
| Email-enrichment prefiltering and ASCO member lookup | [Investigator matching](INVESTIGATOR_MATCHING.md) |
| Citeline dry run, browser commands, defaults, batching/resume overrides, download paths | [Citeline operations](CITELINE.md) |
| Citeline selectors, spinner waits, export state, save verification, manual recovery and diagnostic probe | [Citeline operations](CITELINE.md) |
| Citeline name formatting, aliases, workbook combination and merge rules/commands | [Citeline operations](CITELINE.md); matching decision thresholds explained in Investigator matching |
| Windows setup, Outlook validate/draft/send commands, tracking columns and template behavior | [Outreach](OUTREACH.md) |
| Operational notes, runtime observation and full-suite command | [Operations](OPERATIONS.md) |
| Review results and public-release recommendations | This new document |

The original paragraphs were compared with the combined documentation. The
changed/reframed passages are the opening, overview, headings, setup presentation,
ASH inventory correction, model payload description, early-report dependency
and portable Windows path. Detailed collector, browser, alias, workbook and
tracking instructions were retained. No additional abstract bodies or investigator
contact records were copied into the documentation. Commands use repository-root
relative paths; the machine-specific Windows/WSL checkout path is now a placeholder.

## Implementation-backed corrections and caveats

- **ASH:** the active collector uses public HTML programme/session/paper pages,
  not vmRevolution/m-anage. The contradictory initial inventory is corrected.
- **Model payload:** title discovery sends first-author name and affiliation
  in addition to record ID, abstract number, title and local matches.
  Commercial-author classification uses affiliation, not title evidence alone.
  It excludes contact fields, co-author lists and abstract bodies from this request.
- **Dependencies:** `early_author_report.py` requires `--llm-db` and loads a run.
  Internal defaults for missing record annotations do not provide a CLI route
  without that database. Direct search and deterministic reports remain model-free.
- **Analysis flow:** discovery recomputes deterministic matches from JSONL and
  vocabulary SQLite; it does not consume the deterministic Excel report.
  Model mentions include known agents as well as additions. `chembl_matched`
  and `llm_only` describe vocabulary membership, not verified drug identities.
- **Reference/selection limits:** a TSV can feed deterministic reporting but
  does not replace SQLite for discovery/early reports. Molecule-level ChEMBL
  phase and vocabulary absence cannot establish the phase of a particular study.
  LLM-only early-report rows are not restricted to high confidence.
- **Two model contracts:** sourced type enrichment uses hosted web search and
  selected scientific row contexts; title discovery is constrained to supplied
  metadata. Evidence/identity judgments still depend partly on model output.
- **Refresh:** ASCO, AbstractsOnline and ASH append/skip existing IDs; a raw-cache
  refresh does not revise those existing output records. ESMO rebuilds its output;
  ENA validates and atomically replaces it. ESMO limits are per category.
- **Identity resolution:** a unique strong normalized name can be selected without
  location confirmation. Context gates apply to weak variants and duplicate
  disambiguation; documentation avoids claiming every match requires context.
- **Robots (historical review finding):** cslide then warned by default; `--respect-robots` enforced
  disallows. Historical observations about the remote robots file are labeled
  historical rather than asserted as current facts. No behavior was changed.
- **Cache limitation:** the title-discovery cache key includes affiliation but
  omits first-author name despite transmitting it. This is documented, not fixed.
- **Benchmark:** the old approximately 5 seconds/100 input records and memory/page
  fault observations are preserved. No underlying tracked measurement table,
  hardware conditions or benchmark script was found. They are historical local
  report-generation observations, not end-to-end throughput or validation results.

## Verification

- Reviewed the entire original README, existing enrichment documentation,
  handover/tasks, source adapters, schema/validator, analysis/matching/browser/
  Outlook implementation, tests, dependencies, configuration, templates and MIT
  LICENSE. Examined tracked file inventory, presentation text/media and logo images.
- All **34** executable tool invocations in current README/guides were parsed
  against their actual `build_parser()` definitions, including PowerShell command
  arguments. Historical handover ellipses are not runnable examples.
- Relative Markdown links, referenced targets and heading fragments were checked.
  Mermaid edges were reviewed against input-loading code; it has independent
  workbook/deterministic branches and shows the early-report database dependency.
  A rendered Mermaid preview was not generated.
- Python **3.10.12** local suite: **267 tests, one failure** caused by a stale
  untracked directory HTML page retaining the pre-redaction organization value.
  Runtime/test files are unchanged by this task.
- The same suite from a temporary copy containing only tracked files: **267 tests,
  OK, two skipped** because the private saved directory pages are absent. This
  verifies that commercial subscriptions and those pages are not public test
  prerequisites; it does not verify live sites or Outlook.
- No employer-name references were introduced into Markdown. This text check
  does not redact pre-existing text embedded in raster images.
- `git diff --check` passes. No new executable examples, datasets, studies or CI
  workflows were introduced. The network quick start was checked against code,
  not executed; external access, meeting availability and embargo status remain
  unverified. Model examples retain implementation model names without assuming
  account availability.

## Public-release concerns

1. **Logo and presentation follow-up.** The employer-specific template logos
   have been replaced with `templates/CompanyLogo.png`. Following the initial
   screenshot findings, the maintainer supplied the revised presentation
   [MeetingCollector.pptx](../MeetingCollector.pptx); the previous presentation
   with the misspelled filename has been removed.
2. **Personal/template content remains.** Both invitation templates retain a real
   sender reply-to setting. The second includes named staff and meeting/booth
   details; the first has an apparent stray trailing character in paragraph markup.
   The directory test contains a real author contact expectation, and the curated
   alias resource contains a real name pair. Review and replace public examples
   with synthetic identities where appropriate; no contact values are reproduced
   in this report.
3. **Credential/access artifacts:** a focused tracked-content scan found no common
   API-key, GitHub-token, AWS-access-key or private-key signatures. `.env.example`
   has a blank key. No tracked commercial exports, persistent browser profile or
   generated `data/` artifacts were identified. This is not a comprehensive secret
   audit; session/credential information can occur in unrecognized formats or images.
4. **Third-party rights:** committed ChEMBL-derived vocabulary exports need their
   own provenance, attribution and redistribution review. The MIT software license
   does not establish rights to those reference data or conference content. Local
   saved conference pages are ignored and were not republished. This review does
   not make a legal determination about redistribution rights.
5. **Unavailable local material:** `ExampleWebPages/`, `CitelineDrugs/` and generated
   `data/` are excluded from Git. Documentation now identifies saved pages as local
   references rather than setup prerequisites. There is no standalone offline
   end-to-end sample dataset. Synthetic tests provide developer examples.

The repository metadata was read without changing it: its public description is
“Analyze Scientific Meeting Abstracts” and topics are empty. This is broadly
consistent but underspecifies the implemented architecture. The configured local
remote still uses the former repository name, which GitHub redirects.

Recommended description:

> Modular oncology conference data pipeline with ChEMBL drug matching,
> LLM-assisted extraction and investigator reporting.

Recommended topics: `oncology`, `scientific-intelligence`, `clinical-research`,
`bioinformatics`, `data-engineering`, `data-integration`, `etl`, `python`, `llm`,
`information-extraction`, `entity-resolution`, `chembl`, `web-scraping`,
`research-automation`.

## Deliberately separate follow-up work

Prioritize the binary/template privacy and branding review. Consider a separate
Git-history security/privacy/third-party-content audit; none was performed here
and history rewriting is not assumed necessary. Other possible improvements
are a licensed synthetic offline dataset, CI using existing unit tests, an explicit
LLM-free early-report CLI, complete model-request cache fingerprints, a review
of cslide access defaults, dependency/version testing, and measured analytical
validation. These require separate implementation decisions or approval.

## Follow-up: robots enforcement — 10 December 2026

The former advisory default has been addressed: ESMO/cslide now enforces robots
directives before remote requests. `--respect-robots` remains accepted;
`--ignore-robots` is an explicit, warned override and cannot be combined with it.
Unknown/transiently unavailable policies defer collection; local cache processing
remains possible. Current behavior and the conservative failure policy are in
[Collectors](COLLECTORS.md#robots-policy-and-network-access). The original review
finding and access-default recommendation above are retained as historical
records, not descriptions of the new default. Broader collector access-policy
review remains separate.

Verification for this follow-up: 38 focused ESMO tests passed. The full public-file
copy, including the new tests, ran 290 tests successfully with two private-page
tests skipped (288 passed). The local working-tree run had 289 passes and the
same single stale, untracked directory-page failure recorded in the original
review. No fixtures were changed to mask it. `git diff --check` passes. These
checks used synthetic policies and mocked clients; no live conference access was
performed. Browser redirect fulfillment retains the original request URL, so
relative-resource/script behavior remains a live-integration limitation to review
only where access is permitted.
