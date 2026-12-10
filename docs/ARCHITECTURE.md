# Architecture

[Project overview](../README.md)

## Component boundaries

Meeting-specific collectors translate external JSON/GraphQL or HTML into the
versioned [data model](DATA_MODEL.md). Keep them and source-specific enrichment
adapters thin: platform navigation, parsing and mapping belong there; reusable
analysis belongs downstream. New collectors can feed existing reports once they
emit valid `meeting_record.v1` JSONL, without reimplementing drug matching or
investigator resolution. Missing metadata still limits what reports can infer.

Normalized author fields, meeting/session/abstract containers and stable source
IDs form the interface. `source_metadata` retains provenance and raw identifiers;
shared analysis must not read it. The meeting workbook exports it for inspection.
If reusable analysis needs a source-only concept, promote it into the normalized
model or keep the behavior in an adapter. An architecture guardrail test checks
that generic tools do not reference `source_metadata`.

## Actual data dependencies

The [README diagram](../README.md#architecture) summarizes the following paths:

- JSONL alone feeds the searchable meeting workbook.
- JSONL plus a vocabulary (SQLite or TSV) feeds deterministic title reporting.
- JSONL plus vocabulary SQLite feeds title discovery, which performs local
  matching itself and writes model analysis SQLite and optional Excel output.
  The deterministic workbook is not its input.
- JSONL, vocabulary SQLite and an existing model analysis database feed the
  early-author CLI. That database is currently required even though row-building
  functions accept missing per-record annotations.
- Early-author workbooks optionally feed sourced type enrichment, Citeline
  export/merge and the ASCO-specific directory adapter. Matching is a separate
  name/location/institution decision, not a drug-extraction model action.
- Enriched workbooks and templates feed Windows Outlook validation/drafts;
  tracked workbooks feed the separately invoked send operation.

This design combines inspectable reference matching with selective model use.
Novel codes and incomplete vocabulary coverage motivate discovery; deterministic
matching remains available for local, repeatable reports without model calls.
Prompts constrain extraction but cannot establish scientific truth. Ambiguous
investigator matches and uncertain browser states require review/recovery.

## Tool inventory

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
- `tools/ash_collect.py`: ASH public HTML programme collector.
- `tools/esmo_collect.py`: cslide collector for ESMO-family meetings.
- `tools/ena_collect.py`: EORTC cmSearchableProgramme collector for ENA.
- `tools/asco_member_lookup.py`: optional ASCO myConnection email enrichment adapter.

## Outputs and artifacts

| Artifact | Role |
| --- | --- |
| `data/*.jsonl` | Normalized collection; primary input for analysis |
| Raw JSON/HTML caches | Reusable source responses; refresh semantics depend on collector |
| Search workbook | One row per presentation, including nested provenance for inspection |
| ChEMBL SQLite and TSV | Reusable derived reference data; SQLite retains richer metadata/exclusion reasons |
| Deterministic title workbook | Local vocabulary matches and presentation metadata |
| Model SQLite, cached responses and title workbook | Run/mention/annotation provenance and reusable model results |
| Early-author workbook | Drug/author rows with development-selection reasons and diagnostics |
| Enriched workbooks and lookup SQLite | Contact candidates, match audit fields and cached directory results |
| Outlook tracking workbook | Draft/send state, timestamps, EntryIDs and errors |

Generated outputs and caches belong under ignored `data/`; resources contain
committed reference vocabularies and curated rules. Neither cache retention nor
an MIT software license grants rights to redistribute source content.
