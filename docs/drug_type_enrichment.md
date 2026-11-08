# Sourced drug-type enrichment

`tools/enrich_drug_types.py` optionally refines the conservative
`an investigational agent` values in an early-author Excel workbook. It does
not change drug types that were already supported by an abstract title.

The tool groups repeated rows by normalized drug name and makes one GPT-6 Luna
call per unique placeholder drug. Every call requires OpenAI hosted web search.
The application replaces a placeholder only when all of these checks pass:

- the exact drug identity is unambiguous;
- the model reports high confidence;
- an authoritative source returned by the web-search tool explicitly supports
  the proposed modality, mechanism, or target description;
- the evidence has no material conflict.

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
  --resume
```

The output adds `drug_type_original`, enrichment status, confidence, reason,
source URLs, actual web-search use, model, and timestamp columns. Full results
are stored in SQLite and as JSON cache files. `--resume` reuses an entry only
when the model, prompt version, drug name, and supplied row contexts match.
