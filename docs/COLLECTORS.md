# Collectors

[Project overview](../README.md)


### ASCO-Family Meetings

The ASCO collector uses ASCO's public GraphQL endpoint, caches raw responses,
resumes from existing normalized JSONL output, and writes one
`meeting_record.v1` record per presentation.

Small GU smoke test:

```bash
.venv/bin/python tools/asco_collect.py \
  --year 2025 \
  --meeting "Genitourinary Cancers Symposium" \
  --limit 2 \
  --out data/test_gu_2025.jsonl
```

Annual Meeting example:

```bash
.venv/bin/python tools/asco_collect.py \
  --year 2026 \
  --meeting "ASCO Annual Meeting" \
  --out data/asco_2026_annual.jsonl \
  --delay 2 \
  --jitter 1
```

The collector preserves the full ASCO `publicationOrganization` value as author
`affiliation`. When the trailing affiliation text looks geographic, it also
adds conservative derived `location`, `city`, and `country` fields.

### ESMO-Family Meetings

The ESMO collector establishes a Chromium session to pass cslide's JavaScript
challenge, then downloads and caches the server-rendered list pages through the
same browser context. It collects Presentations, Posters, and ePosters, follows
pagination, checks the advertised result count, deduplicates across catalogues,
and writes `meeting_record.v1` JSONL. It captures title, available authors,
author place strings, presentation number, session metadata, and source
provenance. Pre-meeting oral records may expose only a speaker; those fallback
people have role `Speaker` and `source_metadata.author_source = "speakers"`.
The collector does not store full abstract body text.

Annual ESMO example:

```bash
.venv/bin/python tools/esmo_collect.py \
  --year 2026 \
  --category all \
  --out data/esmo_2026_congress.jsonl \
  --cache-dir data/raw/esmo/2026 \
  --delay 1 \
  --jitter 0.5
```

Install Chromium once with `.venv/bin/playwright install chromium` if the
Playwright browser executable is not already present. Add `--refresh-cache` to
redownload the programme after ESMO updates its metadata.

ESMO-family meeting example using TAT 2025:

```bash
.venv/bin/python tools/esmo_collect.py \
  --year 2025 \
  --meeting-slug tat2025 \
  --meeting-name "ESMO TAT" \
  --record-prefix TAT2025 \
  --category presentations \
  --limit 200 \
  --out data/tat2025_200.jsonl \
  --cache-dir data/raw/esmo/tat2025 \
  --delay 1 \
  --jitter 0.5
```

Unnumbered session/programme items are skipped by default. Add
`--include-unnumbered` only when schedule records are wanted.

ESMO membership/directory pages investigated so far do not expose recipient
email addresses client-side; visible directory messaging appears to be handled
server-side. For now, ESMO-family outreach should use Citeline enrichment rather
than a membership-directory email lookup adapter.

### AbstractsOnline Meetings

The AbstractsOnline collector uses the JSON API behind PP8 online itinerary
planners. AACR is the first supported use case, but the collector is keyed by
AbstractsOnline meeting ID so it can be reused for other meetings on the same
platform when their planner is public.

Find the meeting ID from the planner URL. For example, in
`https://www.abstractsonline.com/pp8/#!/21436`, the meeting ID is `21436`.
A quick manual check is to open the matching meeting metadata endpoint,
`https://www.abstractsonline.com/oe3/Program/21436/Meeting`; a valid public
planner ID should return meeting metadata. The collector also checks that the
planner module is active before it starts collecting records.

AACR 2026 sample:

```bash
.venv/bin/python tools/abstractsonline_collect.py \
  --meeting-id 21436 \
  --year 2026 \
  --meeting-name "AACR Annual Meeting" \
  --source aacr \
  --record-prefix AACR2026 \
  --limit 200 \
  --out data/aacr_2026_sample200.jsonl \
  --cache-dir data/raw/abstractsonline/aacr2026 \
  --delay 1 \
  --jitter 0.5
```

Author names are preserved as displayed. When AbstractsOnline author blocks
list multiple affiliation markers for an author, the collector uses the first
affiliation and keeps the raw markers in `source_metadata`.

AACR membership/directory resources have not provided displayed recipient email
addresses suitable for automated enrichment. Treat Citeline as the email source
for AACR/AbstractsOnline workflows unless a future source-specific adapter is
added.

### ASH Annual Meeting

The ASH collector reads the public HTML program at
`onlineprogram.hematology.org`. It enumerates Oral Abstract Session and Poster
Abstract Session pages directly, follows their paper links, and writes one
`meeting_record.v1` record per paper. It does not use the keyword form,
reCAPTCHA, browser automation, or the retired vmRevolution event API.

ASH 2026 smoke test:

```bash
.venv/bin/python tools/ash_collect.py \
  --year 2026 \
  --meeting-name "ASH Annual Meeting" \
  --record-prefix ASH2026 \
  --limit 5 \
  --out data/ash_2026_smoke5.jsonl \
  --cache-dir data/raw/ash/2026 \
  --delay 1 \
  --jitter 0.5
```

Remove `--limit 5` and change `--out` to `data/ash_2026.jsonl` for the
complete collection. The collector is deliberately sequential. Before every
uncached request it waits one second plus up to half a second of random jitter
by default, retries HTTP 429 and server errors with backoff, honors
`Retry-After`, and caches raw HTML. Cache hits do not wait or make a network
request.

ASH publishes late-breaking abstracts separately. After they become available,
rerun the same complete command with `--refresh-cache`; existing record IDs are
skipped and newly listed papers are appended. A full refresh still needs to
revisit the program and session pages to discover new IDs.

Session result cards are the authoritative source for author-to-affiliation
mapping because some paper detail pages omit affiliation markers. All source
markers and affiliations are retained in `source_metadata`, while the first
listed affiliation is normalized for downstream reporting. ASH pages do not
expose recipient email addresses; use Citeline for email enrichment.

ASH covers many hematology topics that are not cancer outreach targets. Review
ASH outputs carefully to exclude non-cancer hematology abstracts; this is
usually most efficient on the early drug author report after title-drug
discovery has narrowed the record set.

### ENA Symposium

The ENA collector reads the anonymous EORTC `cmSearchableProgramme` JSON API
and writes submitted posters, poster spotlights, and proffered oral abstracts
as `meeting_record.v1` records. Invited talks, chairs, moderators, and schedule
placeholders are excluded. Before the abstract embargo lifts, records contain
the public title, presentation number, presenter, institution, country, and
session metadata; unavailable abstract text is left empty.

ENA 2026 collection:

```bash
.venv/bin/python tools/ena_collect.py \
  --year 2026 \
  --out data/ena_2026.jsonl
```

After the 4 November 2026 abstract release, bypass the cached pre-embargo
responses and rebuild the same output file:

```bash
.venv/bin/python tools/ena_collect.py \
  --year 2026 \
  --refresh-cache \
  --out data/ena_2026.jsonl
```

The refresh preserves stable record IDs while adding abstract text and any
structured co-authors that EORTC makes public. Raw JSON responses are cached
under `data/raw/ena/YEAR` by default.

## Access and source-specific collection behavior

Examples describe implemented interfaces, not guarantees that a remote meeting
is currently accessible or that all meetings on the same platform are supported.
Public technical accessibility does not establish authorization to collect or
redistribute the information. Check source conditions before collection.

For ESMO/cslide, robots directives are now enforced by default. See the
[policy and options](#robots-policy-and-network-access) below before collection.

| Collector | Cache and output behavior | Limit and refresh details |
| --- | --- | --- |
| ASCO | Raw GraphQL under `data/raw/asco`; optional JCO under `data/raw/jco`; append/resume by existing IDs | `--limit` counts new records; `--refresh-cache` bypasses raw caches but does not update IDs already in output |
| AbstractsOnline | `data/raw/abstractsonline` by default; append/resume by ID | `--limit` counts new records; cached-response refresh also retains existing output IDs |
| ESMO | `data/esmo_cache` by default (examples override it); rewrites normalized output from collected/cached pages | `--limit` is per category; `--refresh-cache` refetches pages |
| ASH | `data/raw/ash` by default (example uses a year subdirectory); append/resume by ID | Refresh revisits discovery pages, appending new papers rather than revising existing IDs |
| ENA | `data/raw/ena/YEAR`; validates then atomically replaces output | `--refresh-cache` rebuilds from newly fetched responses, including released abstract text |

Use a new output path when intentionally rebuilding an append/resume collector's
existing records. Do not equate cache refresh with replacement of all records.

ASH identifiers use the configured prefix (default `ASH` plus year) and paper ID.
ENA uses its prefix (default `ENA` plus year) and source presentation `@id`. ENA's
anonymous programme bootstrap obtains session credentials internally; this is
separate from a commercial database subscription. ASH's current collector is
public HTML, not the retired vmRevolution/m-anage integration.

ASCO defaults to a 2-second delay plus up to 1 second jitter before uncached
requests, with 3 retries and 10-second base backoff; optional `--include-jco`
uses `--jco-delay 5`. AbstractsOnline, ASH and ENA default to a 1-second delay,
0.5-second jitter, 3 retries and 5-second base backoff. AbstractsOnline also
supports asynchronous result polling (`--max-poll-attempts 30`,
`--poll-interval 1`). See each tool's `--help` for source overrides and filters.

The ENA release date above is retained from the original operational notes;
this documentation review did not verify remote publication or embargo status.

## Robots policy and network access

As of 10 December 2026, the ESMO/cslide collector **respects robots.txt by
default**. `--respect-robots` is retained as an explicit spelling of that default.
`--ignore-robots` is a separate, affirmative override, appropriate only after
independently establishing authorization for the intended access. It prints a
conspicuous warning even with `--quiet`. Combining both flags is an error.
There is no interactive approval and no automatic switch to the override.

Checks use the `MeetingRecordCollector` product token, which is included in
HTTP and browser User-Agent headers, including when a custom header is supplied.
Matching combines applicable product-token groups, uses wildcard groups only
when no product-token group exists, and chooses the longest matching path rule
with Allow winning ties. Wildcards, end anchors, queries, UTF-8 paths and percent
escapes are handled by a narrow extension of the existing standard-library
parser. See [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309.html).

Before each new programme/pagination HTTP request, browser navigation or browser
subresource request, the collector checks that origin's policy. HTTP redirects
are checked hop by hop. Browser requests use fetch/fulfill routing with automatic
redirects disabled because Chromium does not reroute redirected requests; every
redirect destination is checked before fetching. Service workers are disabled
so they cannot bypass these checks. A denied/unknown policy stops collection
with the affected URL and reason, without transport fallback or WAF recovery.
A plain HTTP 403 collection response also stops; only recognizable challenge
content or the existing HTTP 202 session state can trigger WAF session recovery.
Browser redirect responses are fulfilled with the final permitted response;
the browser retains the original request URL, so relative-resource or script
behavior on redirecting sites may differ. This request-handling change has
mocked coverage, not live cslide integration verification.

### Robots retrieval outcomes

| Result | Default behavior |
| --- | --- |
| Successful empty file, or valid policy with no applicable restrictions | Proceed subject to other access conditions |
| Applicable Disallow | Stop before issuing the collection request |
| HTTP 404 or 410 | Treat as absent directives; log that distinction |
| HTTP 401/403, 429, other HTTP errors, server failures, timeout/network failure | Defer collection with a diagnostic; no automatic retry or permissive fallback |
| Robots redirects | Follow up to five consecutive redirects, including cross-origin; apply the resulting policy to the original origin; unresolved chains defer collection |
| Partially malformed text | Retain parseable rules; wholly malformed text without a usable policy defers collection |
| HTML/challenge response, or file exceeding 512 KiB | Defer; do not treat it as an empty policy |

Stopping on 401/403 and other 4xx responses except 404/410 is deliberately more
conservative than RFC 9309's permitted 4xx default. Transient errors defer a run
rather than establish permission. A new run can retry policy retrieval; ordinary
collection/session retries never turn enforcement off.

Policies and failures are cached only in memory per origin for at most 24 hours,
including any redirect destination origins used for collection. They are
rechecked after expiry and on a new run. An override is not stored in data,
profiles or configuration. There is no persistent stale policy fallback.

Valid local HTML cache hits and `--source-html` parsing require no robots fetch
or new collection request. `--refresh-cache`, uncached pages during resumption,
and cached challenge pages that must be refetched require policy checks. A
subsequent Disallow does not delete cached pages or normalized outputs, and a
blocked refresh leaves the existing page cache intact. Robots rules govern
remote automated access; retention/use/redistribution of local material has
separate conditions.

Robots compliance is not authorization. An absent Disallow does not override
access conditions or data licensing, and the override itself confers no rights.
No comprehensive legal or regulatory compliance claim is made.

### Other collector families

ASCO uses GraphQL, AbstractsOnline uses OE3 platform APIs, and ENA uses the EORTC
programme JSON API/bootstrap. ASH collects HTML programme/session/paper pages.
None currently implements robots handling, and there is no shared request-policy
helper. API access is not assumed exempt from source conditions. A separate
review should consider the appropriate policy for each API and conventional HTML
source, especially ASH; this change does not alter those collectors.
