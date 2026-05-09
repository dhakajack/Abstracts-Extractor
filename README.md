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

## Outputs

- `data/*.jsonl`: one rich record per abstract, including full abstract HTML,
  plain text, DOI, ASCO URL, JCO DOI URL, meeting/session details, authors, and
  publication affiliations.
- `data/raw/asco/*.json`: cached raw ASCO GraphQL responses.
- `data/raw/jco/*.json`: optional cached DOI/JCO metadata attempts.

## Courteous Defaults

Uncached ASCO requests wait `--delay + random(0, --jitter)` seconds. Defaults
are `--delay 2` and `--jitter 1`. Search pages are paged deterministically, so
there is no browser scrolling loop.

The optional `--include-jco` mode attempts to fetch each `ascopubs.org/doi/...`
page after a separate `--jco-delay` delay. In testing, ASCO GraphQL exposed the
author affiliations already, while the JCO DOI page returned HTTP 403 to a
simple script request, so JCO fetching is disabled by default.
