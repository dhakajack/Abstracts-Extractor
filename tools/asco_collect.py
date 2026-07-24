#!/usr/bin/env python3
"""Collect ASCO abstract metadata via ASCO's public GraphQL endpoint.

The collector intentionally works slowly, caches raw responses, and writes
append-friendly JSONL so interrupted runs can be resumed without starting over.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import random
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import meeting_records
import pycountry


ASCO_GRAPHQL_URL = "https://api.asco.org/graphql"
ASCO_API_KEY = "da2-wgzqv6hk3bea3axyz6hslo33my"
DEFAULT_USER_AGENT = (
    "MeetingRecordCollector/0.1 "
    "(courteous academic collection; contact: local user)"
)
COUNTRY_ALIASES = {
    "hong kong": ("Hong Kong", "HKG", "HK"),
    "south korea": ("South Korea", "KOR", "KR"),
    "taiwan, china": ("Taiwan, China", "TWN", "TW"),
    "turkiye": ("Türkiye", "TUR", "TR"),
    "turkey": ("Türkiye", "TUR", "TR"),
    "uk": ("United Kingdom", "GBR", "GB"),
    "u.k.": ("United Kingdom", "GBR", "GB"),
    "usa": ("United States", "USA", "US"),
    "u.s.": ("United States", "USA", "US"),
    "u.s.a.": ("United States", "USA", "US"),
}
RETRYABLE_GRAPHQL_ERROR_TYPES = {
    "Elasticsearch:ExecutionTimeoutException",
}
RETRYABLE_GRAPHQL_ERROR_RE = re.compile(r"\b(timeout|timed out|temporarily unavailable)\b", re.IGNORECASE)

SEARCH_QUERY = """
query SearchAscoAbstracts(
  $q: String!,
  $filters: SearchFilters,
  $page: Int,
  $size: Int,
  $sort: SearchResultsSortBy
) {
  search(q: $q, filters: $filters, pageNumber: $page, size: $size, sortBy: $sort) {
    status
    result {
      groups {
        total
        hits {
          contentId
          uid
          title
          meetingYear
          meetingName
          meetingTypeName
          contentTypeDisplayLabel
          contentTypeGroupLabel
          mediaTypes
          firstAuthor {
            displayName
            fullNameWithDesignation
            organizationName
          }
          sessionType
          presentationType
          abstractNumber
          posterBoardNumber
          url { path fqdn target }
          presentations
          primaryTrack
          abstract {
            doi
            abstractId
            abstractTitle
            abstractNumber
          }
        }
      }
    }
    errors { message code }
  }
}
"""

PRESENTATION_QUERY = """
query PresentationDetail($id: String!) {
  presentation(presentationId: $id) {
    status
    result {
      uid
      contentId
      contentType
      url { path fqdn target }
      abstract {
        abstractId
        abstractNumber
        tempAbstractId
        doi
        abstractTitle
        fullBody
        fundingSource
        additionalFundingSource
        journalCitation
        posterBoardNumber
        abstractType
        clinicalTrialRegistryNumber
        authors {
          role
          order
          displayName
          publicationOrganization
          personalInfo { firstName lastName displayName }
        }
        taxonomy {
          subjectsThes
          genesThes
          drugsThes
          orgThes
          entitiesThes
          affEntitiesThes
          countriesThes
        }
        subTrack { subTrack subTrackId }
      }
      presentation {
        title
        presentationType
        abstractNumber
        posterBoardNumber
        presentationDates { start end timeZone }
        speakers {
          role
          order
          displayName
          publicationOrganization
        }
      }
      meeting {
        uid
        contentId
        title
        shortTitle
        meetingYear
        meetingType { name type }
        meetingDates { start end timeZone }
      }
      session {
        uid
        contentId
        title
        sessionType
        sessionDates { start end timeZone }
        sessionLocation
      }
      tracks { track trackId }
    }
    errors { message code }
  }
}
"""


class TextExtractor(HTMLParser):
    """Small HTML-to-text helper for abstract title/body fields."""

    BLOCK_TAGS = {"div", "p", "br", "li", "tr", "table", "section", "h1", "h2", "h3"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def text(self) -> str:
        value = html.unescape("".join(self.parts))
        value = re.sub(r"[ \t\r\f\v]+", " ", value)
        value = re.sub(r" *\n+ *", "\n", value)
        value = re.sub(r"\n{3,}", "\n\n", value)
        return value.strip()


class MetaExtractor(HTMLParser):
    """Extract common metadata tags from a publisher HTML page."""

    def __init__(self) -> None:
        super().__init__()
        self.meta: dict[str, list[str]] = {}
        self.links: list[dict[str, str]] = []
        self.json_ld: list[str] = []
        self._in_json_ld = False
        self._json_ld_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {k.lower(): v or "" for k, v in attrs}
        tag = tag.lower()
        if tag == "meta":
            key = attr.get("name") or attr.get("property")
            content = attr.get("content")
            if key and content:
                self.meta.setdefault(key, []).append(content)
        elif tag == "link":
            self.links.append(attr)
        elif tag == "script" and attr.get("type") == "application/ld+json":
            self._in_json_ld = True
            self._json_ld_parts = []

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._in_json_ld:
            self._in_json_ld = False
            text = "".join(self._json_ld_parts).strip()
            if text:
                self.json_ld.append(text)

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._json_ld_parts.append(data)


@dataclass(frozen=True)
class GraphQLClient:
    cache_dir: Path
    delay: float
    jitter: float
    user_agent: str = DEFAULT_USER_AGENT
    endpoint: str = ASCO_GRAPHQL_URL
    api_key: str = ASCO_API_KEY
    refresh_cache: bool = False
    retries: int = 3
    retry_backoff: float = 10.0

    def execute(self, operation: str, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        cache_path = self.cache_dir / f"{operation}_{stable_hash(variables)}.json"
        if cache_path.exists() and not self.refresh_cache:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if not graphql_errors(cached):
                return cached
            print(f"Ignoring cached ASCO GraphQL error response: {cache_path}", file=sys.stderr)

        payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "x-api-key": self.api_key,
                "User-Agent": self.user_agent,
            },
        )
        for attempt in range(self.retries + 1):
            polite_sleep(self.delay if attempt == 0 else self.retry_backoff * attempt, self.jitter)
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    data = json.loads(response.read().decode("utf-8"))
                if graphql_errors(data):
                    if is_retryable_graphql_error_response(data) and attempt < self.retries:
                        print(
                            f"ASCO GraphQL transient error; retrying attempt {attempt + 1}/{self.retries}: "
                            f"{graphql_error_summary(data)}",
                            file=sys.stderr,
                        )
                        continue
                    return data
                break
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", "replace")
                if exc.code not in {429, 500, 502, 503, 504} or attempt >= self.retries:
                    raise RuntimeError(f"ASCO GraphQL HTTP {exc.code}: {body[:500]}") from exc
                print(f"ASCO HTTP {exc.code}; retrying attempt {attempt + 1}/{self.retries}", file=sys.stderr)
            except urllib.error.URLError as exc:
                if attempt >= self.retries:
                    raise RuntimeError(f"ASCO GraphQL network error: {exc}") from exc
                print(f"ASCO network error; retrying attempt {attempt + 1}/{self.retries}: {exc}", file=sys.stderr)

        if not graphql_errors(data):
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return data


def graphql_errors(data: dict[str, Any]) -> list[dict[str, Any]]:
    errors = data.get("errors") or []
    if not isinstance(errors, list):
        return []
    return [error for error in errors if isinstance(error, dict)]


def is_retryable_graphql_error_response(data: dict[str, Any]) -> bool:
    return any(is_retryable_graphql_error(error) for error in graphql_errors(data))


def is_retryable_graphql_error(error: dict[str, Any]) -> bool:
    error_type = clean_text(error.get("errorType"))
    message = clean_text(error.get("message"))
    return error_type in RETRYABLE_GRAPHQL_ERROR_TYPES or bool(RETRYABLE_GRAPHQL_ERROR_RE.search(message))


def graphql_error_summary(data: dict[str, Any]) -> str:
    pieces: list[str] = []
    for error in graphql_errors(data):
        error_type = clean_text(error.get("errorType"))
        message = clean_text(error.get("message"))
        if error_type and message:
            pieces.append(f"{error_type}: {message}")
        elif message:
            pieces.append(message)
        elif error_type:
            pieces.append(error_type)
    return "; ".join(pieces) or "unknown GraphQL error"


def polite_sleep(delay: float, jitter: float) -> None:
    seconds = max(0.0, delay + random.uniform(0, max(0.0, jitter)))
    if seconds:
        time.sleep(seconds)


def format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h{minutes:02d}m{sec:02d}s"
    if minutes:
        return f"{minutes}m{sec:02d}s"
    return f"{sec}s"


def progress_summary(written: int, target: int | None, start_time: float) -> str:
    elapsed = time.monotonic() - start_time
    pieces = [f"written {written}"]
    if target:
        pieces.append(f"target {target}")
        if written:
            remaining = (elapsed / written) * max(0, target - written)
            pieces.append(f"eta {format_duration(remaining)}")
    pieces.append(f"elapsed {format_duration(elapsed)}")
    return "; ".join(pieces)


def stable_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:20]


def html_to_text(value: str | None) -> str | None:
    if value is None:
        return None
    parser = TextExtractor()
    parser.feed(value)
    parser.close()
    return parser.text()


def make_search_filters(args: argparse.Namespace) -> dict[str, list[dict[str, str]]]:
    filters: dict[str, list[dict[str, str]]] = {
        "contentTypeGroupLabel": [{"key": "Abstracts & Presentations"}],
        "mediaType": [{"key": args.media_type}],
    }
    if args.year:
        filters["meetingYear"] = [{"key": str(args.year)}]
    if args.meeting:
        filters["meetingTypeName"] = [{"key": args.meeting}]
    if args.track:
        filters["primaryTrack"] = [{"key": args.track}]
    return filters


def asco_url(url: dict[str, Any] | None) -> str | None:
    if not url:
        return None
    path = url.get("path")
    if not path:
        return None
    fqdn = url.get("fqdn") or "www.asco.org"
    if path.startswith("http"):
        return path
    return f"https://{fqdn}{path}"


def doi_url(doi: str | None) -> str | None:
    return f"https://doi.org/{doi}" if doi else None


def jco_url(doi: str | None) -> str | None:
    return f"https://ascopubs.org/doi/{doi}" if doi else None


def clean_text(value: Any | None) -> str:
    return str(value or "").strip()


def ascii_key(value: str) -> str:
    value = unicodedata.normalize("NFKD", clean_text(value))
    value = "".join(character for character in value if not unicodedata.combining(character))
    value = re.sub(r"[^a-z0-9]+", " ", value.casefold())
    return re.sub(r"\s+", " ", value).strip()


def lookup_country(value: str) -> tuple[str, str, str] | None:
    cleaned = clean_text(value)
    key = ascii_key(cleaned)
    if not key:
        return None
    if key in COUNTRY_ALIASES:
        return COUNTRY_ALIASES[key]
    try:
        country = pycountry.countries.lookup(cleaned)
    except LookupError:
        return None
    return country.name, country.alpha_3, country.alpha_2


def subdivision_matches(value: str, country_alpha2: str) -> bool:
    key = ascii_key(value)
    if not key or not country_alpha2:
        return False
    for subdivision in pycountry.subdivisions.get(country_code=country_alpha2):
        names = {
            ascii_key(subdivision.name),
            ascii_key(subdivision.code.split("-")[-1]),
        }
        if key in names:
            return True
    return False


def derive_location_from_affiliation(affiliation: str | None) -> dict[str, str]:
    parts = [part.strip(" .") for part in clean_text(affiliation).split(",") if part.strip(" .")]
    if len(parts) < 2:
        return {}

    last = parts[-1]
    for country_name, alpha2 in (("United States", "US"), ("Canada", "CA")):
        if subdivision_matches(last, alpha2):
            return {"location": ", ".join(parts[-2:]), "city": parts[-2], "country": country_name}

    country = lookup_country(last)
    if country:
        country_name, _iso3, alpha2 = country
        if len(parts) >= 3 and subdivision_matches(parts[-2], alpha2):
            city = parts[-3]
            location_parts = parts[-3:]
        else:
            city = parts[-2]
            location_parts = parts[-2:]
        return {"location": ", ".join(location_parts), "city": city, "country": country_name}

    return {}


def person_record(person: dict[str, Any]) -> dict[str, Any]:
    affiliation = person.get("publicationOrganization")
    record = {
        "order": person.get("order"),
        "role": clean_text(person.get("role")),
        "name": clean_text(person.get("displayName")),
        "affiliation": clean_text(affiliation),
        "location": "",
        "city": "",
        "country": "",
    }
    record.update(derive_location_from_affiliation(affiliation))
    return record


def compact_dict(values: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value not in (None, "", [], {})}


def asco_detail_to_record(raw_detail: dict[str, Any], search_hit: dict[str, Any] | None = None) -> dict[str, Any]:
    response = raw_detail.get("data", {}).get("presentation") or {}
    result = response.get("result") or {}
    abstract = result.get("abstract") or {}
    presentation = result.get("presentation") or {}
    meeting = result.get("meeting") or {}
    session = result.get("session") or {}
    doi = abstract.get("doi")

    title_html = abstract.get("abstractTitle") or presentation.get("title") or result.get("title")
    authors = [person_record(author) for author in abstract.get("authors") or []]
    speakers = [person_record(speaker) for speaker in presentation.get("speakers") or []]
    abstract_number = abstract.get("abstractNumber") or presentation.get("abstractNumber")

    record = {
        "schema_version": meeting_records.SCHEMA_VERSION,
        "source": "asco",
        "record_id": clean_text(result.get("contentId")),
        "abstract_number": clean_text(abstract_number),
        "title": html_to_text(title_html),
        "authors": authors,
        "url": clean_text(asco_url(result.get("url"))),
        "doi": doi,
        "journal_citation": abstract.get("journalCitation"),
        "meeting": compact_dict({
            "name": meeting.get("title") or (meeting.get("meetingType") or {}).get("name"),
            "year": meeting.get("meetingYear"),
            "id": meeting.get("contentId"),
            "uid": meeting.get("uid"),
            "short_title": meeting.get("shortTitle"),
            "type_name": (meeting.get("meetingType") or {}).get("name"),
            "type": (meeting.get("meetingType") or {}).get("type"),
            "dates": meeting.get("meetingDates"),
        }),
        "session": compact_dict({
            "name": session.get("title"),
            "id": session.get("contentId"),
            "uid": session.get("uid"),
            "type": session.get("sessionType"),
            "dates": session.get("sessionDates"),
            "location": session.get("sessionLocation"),
        }),
        "abstract": compact_dict({
            "id": abstract.get("abstractId"),
            "number": abstract_number,
            "temp_id": abstract.get("tempAbstractId"),
            "type": abstract.get("abstractType"),
            "html": abstract.get("fullBody"),
            "text": html_to_text(abstract.get("fullBody")),
            "doi": doi,
            "journal_citation": abstract.get("journalCitation"),
        }),
        "source_metadata": compact_dict({
            "uid": result.get("uid"),
            "doi_url": doi_url(doi),
            "jco_url": jco_url(doi),
            "title_html": title_html,
            "presentation_type": presentation.get("presentationType"),
            "poster_board_number": abstract.get("posterBoardNumber") or presentation.get("posterBoardNumber"),
            "clinical_trial_registry_number": abstract.get("clinicalTrialRegistryNumber"),
            "funding_source": abstract.get("fundingSource"),
            "additional_funding_source": abstract.get("additionalFundingSource"),
            "speakers": speakers,
            "tracks": result.get("tracks") or [],
            "sub_track": abstract.get("subTrack"),
            "taxonomy": abstract.get("taxonomy"),
            "search_hit": search_hit,
            "source_status": response.get("status"),
            "source_errors": response.get("errors") or [],
        }),
    }
    return record


def load_existing_ids(path: Path) -> set[str]:
    ids: set[str] = set()
    if not path.exists():
        return ids
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            record_id = record.get("record_id")
            if record_id:
                ids.add(str(record_id))
    return ids


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    meeting_records.require_valid_json_record(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True))
        handle.write("\n")


def fetch_jco_metadata(doi: str, cache_dir: Path, delay: float, jitter: float, refresh_cache: bool) -> dict[str, Any]:
    """Optional publisher-page fetch.

    JCO/ascopubs may reject non-browser traffic. This function is deliberately
    off by default and returns the HTTP status rather than retrying aggressively.
    """

    cache_path = cache_dir / f"{stable_hash(doi)}.json"
    if cache_path.exists() and not refresh_cache:
        return json.loads(cache_path.read_text(encoding="utf-8"))

    polite_sleep(delay, jitter)
    url = jco_url(doi)
    assert url is not None
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; MeetingRecordCollector/0.1)",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )
    result: dict[str, Any] = {"doi": doi, "url": url}
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            html_text = response.read().decode("utf-8", "replace")
            parser = MetaExtractor()
            parser.feed(html_text)
            parser.close()
            result.update(
                {
                    "status": response.status,
                    "final_url": response.geturl(),
                    "meta": parser.meta,
                    "links": parser.links,
                    "json_ld": [try_json_loads(item) for item in parser.json_ld],
                }
            )
    except urllib.error.HTTPError as exc:
        result.update({"status": exc.code, "error": exc.reason})
    except urllib.error.URLError as exc:
        result.update({"status": None, "error": str(exc.reason)})

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


def try_json_loads(value: str) -> Any:
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


def collect(args: argparse.Namespace) -> int:
    raw_asco_dir = args.raw_dir / "asco"
    raw_jco_dir = args.raw_dir / "jco"
    client = GraphQLClient(
        cache_dir=raw_asco_dir,
        delay=args.delay,
        jitter=args.jitter,
        user_agent=args.user_agent,
        refresh_cache=args.refresh_cache,
        retries=args.retries,
        retry_backoff=args.retry_backoff,
    )

    existing_ids = load_existing_ids(args.out)
    filters = make_search_filters(args)
    collected = 0
    page = args.start_page
    total: int | None = None
    start_time = time.monotonic()
    initial_existing_count = len(existing_ids)

    print(f"Search filters: {json.dumps(filters, ensure_ascii=False)}", file=sys.stderr)
    if existing_ids:
        print(f"Resume state: {len(existing_ids)} presentation IDs already present in {args.out}", file=sys.stderr)
    while True:
        search_vars = {
            "q": args.query or "*",
            "filters": filters,
            "page": page,
            "size": args.page_size,
            "sort": args.sort,
        }
        search_data = client.execute("search", SEARCH_QUERY, search_vars)
        if search_data.get("errors"):
            raise RuntimeError(json.dumps(search_data["errors"], indent=2))

        search = (search_data.get("data") or {}).get("search") or {}
        if search.get("errors"):
            raise RuntimeError(json.dumps(search["errors"], indent=2))

        groups = ((search.get("result") or {}).get("groups") or {})
        total = groups.get("total", total)
        hits = groups.get("hits") or []
        target = args.limit
        if target is None and total is not None:
            target = max(0, total - initial_existing_count)
        print(
            f"Page {page}: {len(hits)} hits (total={total}); {progress_summary(collected, target, start_time)}",
            file=sys.stderr,
        )
        if not hits:
            break

        page_written = 0
        page_skipped = 0
        for hit in hits:
            record_id = str(hit.get("contentId") or "")
            if not record_id:
                continue
            if record_id in existing_ids:
                page_skipped += 1
                continue
            detail_data = client.execute(
                "presentation",
                PRESENTATION_QUERY,
                {"id": record_id},
            )
            if detail_data.get("errors"):
                print(f"Skipping {record_id}: {detail_data['errors']}", file=sys.stderr)
                continue
            record = asco_detail_to_record(detail_data, hit)
            if args.include_jco and record.get("doi"):
                record.setdefault("source_metadata", {})["jco_metadata"] = fetch_jco_metadata(
                    record["doi"],
                    raw_jco_dir,
                    args.jco_delay,
                    args.jitter,
                    args.refresh_cache,
                )
            append_jsonl(args.out, record)
            existing_ids.add(record_id)
            collected += 1
            page_written += 1
            print(f"  wrote {record_id} {record.get('doi') or ''}", file=sys.stderr)
            if args.limit and collected >= args.limit:
                print(
                    f"Reached limit after page {page}: {progress_summary(collected, args.limit, start_time)}",
                    file=sys.stderr,
                )
                return collected

        print(
            f"Page {page} summary: wrote {page_written}, skipped {page_skipped}; "
            f"{progress_summary(collected, target, start_time)}",
            file=sys.stderr,
        )

        if total is not None and page * args.page_size >= total:
            break
        page += 1
        if args.max_pages and page >= args.start_page + args.max_pages:
            break

    return collected


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", type=int, help="Meeting year, e.g. 2025")
    parser.add_argument(
        "--meeting",
        help='Meeting type name, e.g. "ASCO Annual Meeting" or "Genitourinary Cancers Symposium"',
    )
    parser.add_argument("--track", help="Optional primary track filter")
    parser.add_argument("--media-type", default="Abstracts", help='Default: "Abstracts"')
    parser.add_argument("--query", default="*", help='Search text. Use "*" for an empty ASCO search.')
    parser.add_argument("--sort", default="Oldest", choices=["Relevancy", "Newest", "Oldest", "OrderWithinSession", "AbstractBrowse"])
    parser.add_argument("--page-size", type=int, default=25)
    parser.add_argument("--start-page", type=int, default=1)
    parser.add_argument("--max-pages", type=int)
    parser.add_argument("--limit", type=int, help="Stop after writing this many new detail records")
    parser.add_argument("--delay", type=float, default=2.0, help="Delay before uncached ASCO requests")
    parser.add_argument("--jitter", type=float, default=1.0, help="Random extra delay before requests")
    parser.add_argument("--retries", type=int, default=3, help="Retries for transient ASCO request failures")
    parser.add_argument("--retry-backoff", type=float, default=10.0, help="Base seconds for retry backoff")
    parser.add_argument("--jco-delay", type=float, default=5.0, help="Delay before uncached JCO requests")
    parser.add_argument("--include-jco", action="store_true", help="Also attempt DOI/JCO page metadata fetches")
    parser.add_argument("--refresh-cache", action="store_true", help="Ignore cached raw responses")
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--out", type=Path, default=Path("data/asco_abstracts.jsonl"))
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.page_size < 1 or args.page_size > 100:
        parser.error("--page-size must be between 1 and 100")
    count = collect(args)
    print(f"Collected {count} new records", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
