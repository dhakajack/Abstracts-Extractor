# Investigator identity resolution and contact enrichment

[Project overview](../README.md)

## Email Enrichment

Before email enrichment, filter the early-author workbook to the countries and
rows that are in scope. This saves time because each enrichment step searches
every remaining unique investigator name.

## Citeline exports and browser helper

The [Citeline guide](CITELINE.md) preserves the complete name-list, alias,
batching, export, combination and email-merge commands, along with selectors,
spinner handling, saved-download verification and recovery procedures.
Citeline/SiteTrove access is a separate commercial prerequisite for that branch.
Filter the workbook before searching and review match audit fields afterward.

## Matching decisions

[investigator_matcher.py](../tools/investigator_matcher.py) normalizes names,
countries, subdivisions and institutions. A unique strong normalized-name
candidate can be selected without a context gate. Duplicate candidates are
narrowed by country, subdivision, then institution similarity (threshold 0.76,
with at least a 0.12 margin over the next candidate). Missing source fields are
retained as warnings; unresolved candidates remain ambiguous rather than being
silently chosen.

The Citeline adapter indexes weak name variants and curated aliases as
context-required candidates, so those variants are not selected on name alone.
These safeguards are engineering heuristics, not an identity guarantee or a
substitute for reviewing contact matches. The resulting status, reason,
candidate count and source diagnostics support that review.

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
