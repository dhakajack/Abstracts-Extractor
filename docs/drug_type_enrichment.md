# Sourced drug-type enrichment

[Project overview](../README.md) · [Analysis guide](ANALYSIS.md)

`tools/enrich_drug_types.py` optionally refines the conservative
`an investigational agent` values in an early-author Excel workbook. It does
not change drug types that were already supported by an abstract title.

The tool groups repeated rows by normalized drug name and makes one GPT-6 Luna
call per unique placeholder drug. Every call requires OpenAI hosted web search.
Calls are serial by default. Set `--concurrency` to use a bounded rolling worker
pool; the first uncached call remains serial to warm the shared prompt cache,
then another call starts whenever one finishes. SQLite, JSON cache, workbook,
and progress writes remain on the main thread. The OpenAI SDK handles eligible
429 and 503 retries.

The application replaces a placeholder only when all of these checks pass:

- the exact drug identity is unambiguous;
- the model reports high confidence;
- an authoritative source returned by the web-search tool explicitly supports
  the proposed modality, mechanism, or target description;
- the evidence has no material conflict.

These gates combine model-reported identity/evidence judgments with local
checks that a claimed authoritative URL appeared in the search evidence. They
do not independently validate the source text or guarantee a correct description.
Otherwise the placeholder remains unchanged. Author and contact fields are not
sent to the model. The source workbook is never modified in place.

## Smoke run

```bash
.venv/bin/python tools/enrich_drug_types.py \
  --input data/ash_2026_early_drug_authors.xlsx \
  --out data/ash_2026_early_drug_authors_enriched_types_smoke.xlsx \
  --analysis-db data/ash_2026_drug_type_enrichment.sqlite \
  --cache-dir data/raw/openai_drug_type_enrichment/ash_2026 \
  --model gpt-6-luna \
  --limit 5 \
  --concurrency 4 \
  --resume
```

Review the enriched descriptions, statuses, reasons, and source URLs before a
complete run.

## Complete run

```bash
.venv/bin/python tools/enrich_drug_types.py \
  --input data/ash_2026_early_drug_authors.xlsx \
  --out data/ash_2026_early_drug_authors_enriched_types.xlsx \
  --analysis-db data/ash_2026_drug_type_enrichment.sqlite \
  --cache-dir data/raw/openai_drug_type_enrichment/ash_2026 \
  --model gpt-6-luna \
  --concurrency 4 \
  --resume
```

Start with `--concurrency 4`; increase it only after observing the account's
token and request limits. `--delay` sets a minimum number of seconds between
uncached request launches, including parallel launches. `--concurrency 1`
preserves serial execution.

The output adds `drug_type_original`, enrichment status, confidence, reason,
source URLs, actual web-search use, model, and timestamp columns. Full results
are stored in SQLite and as JSON cache files. `--resume` reuses an entry only
when the model, prompt version, drug name, and supplied row contexts match.

The configured model name in these examples comes from the implementation;
this documentation review did not make paid calls or verify account access.
Unlike title discovery, this stage intentionally uses outside knowledge.
It sends drug names and selected scientific row contexts (including titles,
identifiers, source URLs and prior drug annotations), not author/contact columns.
Review source permissions and the resulting evidence before using descriptions.
