# Operations, reliability and testing

[Project overview](../README.md)

## Operational Notes

- Keep uncached ASCO requests slow unless written permission or clearer API
  guidance is obtained.
- The ESMO/cslide collector enforces robots directives by default and applies
  delay plus jitter. Unknown policies defer network collection. Cache-only
  processing remains local; see [policy outcomes and explicit options](COLLECTORS.md#robots-policy-and-network-access).
- ChEMBL vocabulary building is cache-backed and can be smoke-tested with
  `--limit 10`.
- Formula cells in mail-merge workbooks should be calculated and saved in Excel
  before running the Outlook tool.
- If Outlook reports an inline-response error, close open compose panes and
  rerun `send-drafts`; already-sent rows are skipped.

## Performance evidence

The original README recorded the following observation:

Runtime rule of thumb from ASCO combined-run benchmarks: budget about
5 seconds per 100 input meeting records for `early_author_report.py`. In that
benchmark, elapsed time scaled roughly linearly, max RSS and minor page faults
per row declined slightly at larger sizes, and no major page faults were seen.

No underlying timing table, hardware description, input-size series or benchmark
script was found in the tracked repository. Treat this as a historical planning
observation, not a reproduced or independently validated benchmark. It concerns
local early-author report generation with existing inputs only, not collection,
model time/cost, commercial queries, or end-to-end throughput. No new benchmark
was run for this documentation review.

## Caching and recovery boundaries

See [Collectors](COLLECTORS.md#access-and-source-specific-collection-behavior)
for append/resume versus rebuild behavior. Stable source IDs support local
resumption and deduplication but are not cross-conference investigator IDs.
Validate each JSONL before analysis. Schema checks do not prove scientific
completeness. ESMO checks pagination counts and deduplicates catalogues; ENA
validates an atomic output replacement. These are source-specific mechanisms,
not universal transactional guarantees.

Reuse model JSON caches with `--resume` and retain the analysis SQLite database;
see [Analysis](ANALYSIS.md) for cache-key limitations. ASCO member searches have
a separate SQLite lookup cache. Browser sessions/profiles may contain active
authentication; keep them under ignored `data/` and do not share them.

[Citeline operations](CITELINE.md) describes the supervised query helper,
including spinner state checks, saved-download validation and manual recovery.
The spinner diagnostic probe has a different recovery policy: it can retry
resets on a schedule rather than requiring confirmation after every failure.
Do not confuse it with the export workflow. The workbook combiner rejects
inconsistent headers; it does not perform investigator deduplication.

## Tests

Run the full suite:

```bash
.venv/bin/python -m unittest discover tests
```

The suite uses synthetic inputs, temporary workbooks/databases, fake browser
objects and mocked network/model clients. It can run without commercial access,
Outlook, an API key or live conference collection. Two saved ASCO directory-page
tests skip when the untracked `ExampleWebPages/` files are absent. Those files
are local reference material, not public prerequisites. Unit tests do not
verify current selectors against live websites or prove Outlook delivery.

Tests cover schema/architecture boundaries, collector parsing/caching/retries,
matching/annotation logic, workbook formatting/combination, name resolution,
browser state transitions and mail tracking. They are a useful basis for future
CI; no workflow is added here. The historical [handover](../handover_multi_meeting_expansion.md)
records controlled operational trials and earlier expansion plans; it is not
a current support matrix.

No formal precision/recall study or independent analytical validation was found.
Potential future work includes reviewed deterministic-versus-LLM comparisons,
incremental true positives, unsupported extractions, classification accuracy,
identity-resolution evaluation and measured time/cost. These are proposed
studies, not existing results.

Locally retained directory HTML can become stale after public-example redaction.
The documentation review found one saved-page test failing for this reason;
a public checkout without these private pages skips the two saved-page tests.
Do not treat untracked reference pages as canonical public fixtures.

See the [public documentation review](PUBLIC_RELEASE_REVIEW.md) for the change
map, checks and public-release follow-up items.
