# Data model and searchable workbooks

[Project overview](../README.md)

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

## Validation contract

The implementation is [meeting_records.py](../tools/meeting_records.py).
Validation requires `schema_version`, `source`, `record_id`, `title`, `authors`,
`url`, `meeting`, `session`, `abstract`, and `source_metadata`. The first four
and `url` are strings; `authors` is a list; the four metadata containers are
objects. Every author object must contain all seven fields listed above;
all except `order` are checked as strings. `abstract_number`, `doi`, and
`journal_citation` are supported fields, but are not required by the validator.

This validates structure, not scientific truth, identifier uniqueness, complete
abstract availability, nested metadata completeness, or correct author identity.
The validator rejects legacy top-level `presentation_id` and `asco_url` and
source-specific author names such as `publicationOrganization`.
Empty strings and empty author lists can be valid when the source lacks data.

## Normalization and provenance

`meeting`, `session`, and `abstract` retain structured metadata available from
the source. The reader exposes meeting name/year and abstract number, DOI and
citation for reporting. Authors preserve source order; a speaker fallback is
not evidence of a complete author list.

Country normalization uses `pycountry` with explicit aliases. Geographic parsing
is conservative and source dependent; inspect uncertain values before matching
investigators. Source-specific affiliation rules and the ASH/ENA ID conventions
are documented in [Collectors](COLLECTORS.md).

The searchable workbook deliberately preserves nested `source_metadata` as JSON
for inspection. This is a provenance export, not permission for generic analysis
to depend on source-only fields. A repository guardrail test checks this boundary.
