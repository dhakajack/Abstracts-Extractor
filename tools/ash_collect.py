#!/usr/bin/env python3
"""Collect ASH vmRevolution abstract records into meeting_record.v1 JSONL."""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import html
import json
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import meeting_records


DEFAULT_API_BASE_URL = "https://api-lb.virtual-meeting.net"
DEFAULT_PROGRAM_URL = "https://submit.hematology.org/program"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 "
    "MeetingRecordCollector/0.1"
)
DEFAULT_BASIC_AUTH_USERNAME = "m-events"
DEFAULT_BASIC_AUTH_PASSWORD = "kims"


def log(args: argparse.Namespace, message: str, *, warning: bool = False) -> None:
    if warning or not getattr(args, "quiet", False):
        print(message, file=sys.stderr)


def clean_text(value: Any | None) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def compact_dict(values: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value not in (None, "", [], {})}


def stable_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def stable_cache_name(method: str, url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    slug = re.sub(r"[^A-Za-z0-9]+", "_", f"{method}_{parsed.netloc}{parsed.path}_{parsed.query}").strip("_")
    return f"{slug[:120]}_{stable_hash({'method': method, 'url': url})}.json"


def api_url(api_base_url: str, path: str, query: dict[str, Any] | None = None) -> str:
    url = urllib.parse.urljoin(api_base_url.rstrip("/") + "/", path.lstrip("/"))
    if query:
        clean_query = {key: value for key, value in query.items() if value not in (None, "", [], {})}
        if clean_query:
            url = f"{url}?{urllib.parse.urlencode(clean_query, doseq=True)}"
    return url


def record_prefix(args: argparse.Namespace) -> str:
    if getattr(args, "record_prefix", ""):
        return clean_text(args.record_prefix)
    pieces = [clean_text(getattr(args, "source", "")), clean_text(getattr(args, "year", ""))]
    return "".join(piece for piece in pieces if piece).upper()


def normalize_country(value: Any | None) -> str:
    country = meeting_records.country_from_location_part(clean_text(value))
    return country or clean_text(value)


def location_from_parts(city: Any | None = "", district: Any | None = "", country: Any | None = "") -> dict[str, str]:
    city_text = clean_text(city)
    district_text = clean_text(district)
    country_text = normalize_country(country)
    parts = [part for part in (city_text, district_text, country_text) if part]
    return {
        "location": ", ".join(parts),
        "city": city_text,
        "country": country_text,
    }


def first_value(*values: Any) -> Any:
    for value in values:
        if value not in (None, "", [], {}):
            return value
    return ""


def extract_affiliation(author: dict[str, Any], resource_id: str = "") -> dict[str, str]:
    partner_user = author.get("partner_user") if isinstance(author.get("partner_user"), dict) else {}
    affiliations = author.get("user_affiliations") if isinstance(author.get("user_affiliations"), list) else []
    selected_affiliation: dict[str, Any] = {}
    for item in affiliations:
        if not isinstance(item, dict):
            continue
        affiliationable = item.get("affiliationable") if isinstance(item.get("affiliationable"), dict) else {}
        if resource_id and clean_text(affiliationable.get("id")) not in {"", resource_id}:
            continue
        if isinstance(item.get("affiliation"), dict):
            selected_affiliation = item["affiliation"]
            break
    if not selected_affiliation:
        for item in affiliations:
            if isinstance(item, dict) and isinstance(item.get("affiliation"), dict):
                selected_affiliation = item["affiliation"]
                break

    institute = clean_text(
        first_value(
            selected_affiliation.get("institute"),
            partner_user.get("institute"),
            author.get("institute"),
        )
    )
    department_parts = [
        clean_text(selected_affiliation.get("department1")),
        clean_text(selected_affiliation.get("department2")),
    ]
    affiliation = ", ".join([part for part in department_parts + [institute] if part])
    city = first_value(
        selected_affiliation.get("city"),
        partner_user.get("city_name"),
        author.get("city"),
    )
    district = first_value(selected_affiliation.get("district"), partner_user.get("district"))
    country = first_value(
        selected_affiliation.get("country_name"),
        partner_user.get("country_name"),
        author.get("country"),
    )
    location = location_from_parts(city, district, country)
    return {"affiliation": affiliation, **location}


def author_name(author: dict[str, Any]) -> str:
    first = clean_text(author.get("firstname"))
    surname = clean_text(author.get("surname"))
    if first and surname:
        return f"{first} {surname}"
    return clean_text(first or surname)


def normalize_authors(raw_authors: Any, resource_id: str = "") -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    authors: list[dict[str, Any]] = []
    source_authors: list[dict[str, Any]] = []
    if not isinstance(raw_authors, list):
        return authors, source_authors
    for order, raw_author in enumerate(raw_authors, start=1):
        if not isinstance(raw_author, dict):
            continue
        name = author_name(raw_author)
        if not name:
            continue
        affiliation = extract_affiliation(raw_author, resource_id)
        authors.append(
            {
                "name": name,
                "affiliation": affiliation.get("affiliation", ""),
                "location": affiliation.get("location", ""),
                "city": affiliation.get("city", ""),
                "country": affiliation.get("country", ""),
                "order": order,
                "role": "Author",
            }
        )
        partner_user = raw_author.get("partner_user") if isinstance(raw_author.get("partner_user"), dict) else {}
        source_authors.append(
            compact_dict(
                {
                    "id": raw_author.get("id"),
                    "partner_id": raw_author.get("partner_id"),
                    "partner_user_id": partner_user.get("partner_user_id"),
                    "firstname": raw_author.get("firstname"),
                    "surname": raw_author.get("surname"),
                    "credentials": partner_user.get("credentials"),
                    "title": partner_user.get("title") or raw_author.get("academic_title"),
                    "institution": affiliation.get("affiliation"),
                    "city": affiliation.get("city"),
                    "country": affiliation.get("country"),
                }
            )
        )
    return authors, source_authors


def media_item_body(item: dict[str, Any]) -> dict[str, Any]:
    body = item.get("body")
    return body if isinstance(body, dict) else item


def is_abstract_body(body: dict[str, Any]) -> bool:
    if clean_text(body.get("type")).casefold() == "abstract":
        return True
    resourcetype = body.get("resourcetype") if isinstance(body.get("resourcetype"), dict) else {}
    return clean_text(resourcetype.get("title")).casefold() == "manage pdf abstract"


def resource_session(body: dict[str, Any]) -> dict[str, Any]:
    content_session = body.get("contentsession")
    if isinstance(content_session, dict) and content_session:
        return content_session
    resourcegroup = body.get("resourcegroup")
    if isinstance(resourcegroup, dict):
        group_session = resourcegroup.get("resourcegroupcontentsession")
        if isinstance(group_session, dict):
            return group_session
    return {}


def ash_body_to_record(
    body: dict[str, Any],
    *,
    source: str = "ash",
    record_prefix_value: str = "",
    meeting_name_value: str = "",
    year: str = "",
    program_url: str = DEFAULT_PROGRAM_URL,
    api_base_url: str = DEFAULT_API_BASE_URL,
    vm_event_id: str = "",
) -> dict[str, Any]:
    resource_id = clean_text(body.get("id"))
    manage_id = clean_text(body.get("manage_id"))
    event = body.get("event") if isinstance(body.get("event"), dict) else {}
    content_session = resource_session(body)
    session_type = content_session.get("contentsessiontype") if isinstance(content_session.get("contentsessiontype"), dict) else {}
    room = content_session.get("room") if isinstance(content_session.get("room"), dict) else {}
    content_type = body.get("contenttype") if isinstance(body.get("contenttype"), dict) else {}
    topic = body.get("topic") if isinstance(body.get("topic"), dict) else {}
    resourcetype = body.get("resourcetype") if isinstance(body.get("resourcetype"), dict) else {}
    categories = body.get("resourcecategories") if isinstance(body.get("resourcecategories"), list) else []
    authors, source_authors = normalize_authors(body.get("authors"), resource_id)
    abstract_number = clean_text(body.get("short") or body.get("ref"))
    prefix = clean_text(record_prefix_value)
    record = {
        "schema_version": meeting_records.SCHEMA_VERSION,
        "source": clean_text(source),
        "record_id": f"{prefix}-{resource_id}" if prefix else resource_id,
        "abstract_number": abstract_number,
        "title": clean_text(body.get("title_with_format") or body.get("title")),
        "authors": authors,
        "url": clean_text(body.get("path") or program_url),
        "doi": "",
        "journal_citation": "",
        "meeting": compact_dict(
            {
                "name": meeting_name_value or event.get("title"),
                "year": clean_text(year),
                "id": clean_text(vm_event_id or event.get("id")),
                "manage_id": event.get("manage_id"),
                "short_name": event.get("manage_short"),
            }
        ),
        "session": compact_dict(
            {
                "id": content_session.get("id"),
                "manage_id": content_session.get("manage_id"),
                "number": content_session.get("number"),
                "name": content_session.get("title"),
                "type": session_type.get("name"),
                "start": content_session.get("starts_at"),
                "end": content_session.get("ends_at"),
                "start_local": content_session.get("starts_at_local"),
                "end_local": content_session.get("ends_at_local"),
                "location": room.get("title"),
            }
        ),
        "abstract": compact_dict(
            {
                "number": abstract_number,
                "text": clean_text(body.get("content")),
                "type": content_type.get("name"),
            }
        ),
        "source_metadata": compact_dict(
            {
                "platform": "vmrevolution",
                "api_base_url": api_base_url,
                "vm_event_id": clean_text(vm_event_id or event.get("id")),
                "resource_id": resource_id,
                "manage_id": manage_id,
                "media_item_id": body.get("media_item_id"),
                "ref": body.get("ref"),
                "short": body.get("short"),
                "resource_type": resourcetype.get("title"),
                "content_type": content_type.get("name"),
                "topic": topic.get("title"),
                "categories": [category for category in categories if isinstance(category, dict)],
                "path": body.get("path"),
                "slug": body.get("slug"),
                "detail_url": api_url(api_base_url, f"v1/resources/{resource_id}.json") if resource_id else "",
                "source_authors": source_authors,
            }
        ),
    }
    return record


@dataclass
class ASHClient:
    cache_dir: Path
    api_base_url: str = DEFAULT_API_BASE_URL
    user_agent: str = DEFAULT_USER_AGENT
    username: str = DEFAULT_BASIC_AUTH_USERNAME
    password: str = DEFAULT_BASIC_AUTH_PASSWORD
    delay: float = 1.0
    jitter: float = 0.5
    refresh_cache: bool = False
    retries: int = 3
    retry_backoff: float = 5.0

    def headers(self) -> dict[str, str]:
        token = base64.b64encode(f"{self.username}:{self.password}".encode("utf-8")).decode("ascii")
        return {
            "Accept": "application/json, text/plain, */*",
            "Accept-Encoding": "gzip",
            "Authorization": f"Basic {token}",
            "User-Agent": self.user_agent,
        }

    def request_json(self, path: str, query: dict[str, Any] | None = None, *, use_cache: bool = True) -> Any:
        url = api_url(self.api_base_url, path, query)
        cache_path = self.cache_dir / stable_cache_name("GET", url)
        if use_cache and cache_path.exists() and not self.refresh_cache:
            return json.loads(cache_path.read_text(encoding="utf-8"))

        last_error: Exception | None = None
        for attempt in range(1, self.retries + 1):
            if self.delay > 0 or self.jitter > 0:
                time.sleep(self.delay + random.uniform(0.0, max(self.jitter, 0.0)))
            try:
                request = urllib.request.Request(url, headers=self.headers(), method="GET")
                with urllib.request.urlopen(request, timeout=60) as response:
                    raw_body = response.read()
                    if "gzip" in (response.headers.get("Content-Encoding", "") or "").lower() or raw_body.startswith(b"\x1f\x8b"):
                        raw_body = gzip.decompress(raw_body)
                    result = json.loads(raw_body.decode("utf-8", "replace"))
                if use_cache:
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
                return result
            except urllib.error.HTTPError as exc:
                last_error = RuntimeError(f"HTTP {exc.code} while fetching {url}: {exc.reason}")
                if exc.code < 500 and exc.code not in {429}:
                    break
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
            if attempt < self.retries:
                time.sleep(self.retry_backoff * attempt)
        raise RuntimeError(f"Failed to fetch {url}: {last_error}")

    def media_items(self, vm_event_id: str, *, page: int, per_page: int, only_abstracts: bool = True) -> list[dict[str, Any]]:
        query: dict[str, Any] = {
            "event_ids": vm_event_id,
            "from_body": 1,
            "page": page,
            "per_page": per_page,
        }
        if only_abstracts:
            query["resourcetype_ids"] = 1
        result = self.request_json("v1/media_items.json", query, use_cache=True)
        if not isinstance(result, list):
            raise RuntimeError(f"ASH media_items response was not a list: {type(result).__name__}")
        return result

    def resource(self, resource_id: str, vm_event_id: str) -> dict[str, Any]:
        query = {
            "event_id": vm_event_id,
            "include_user_cois": 1,
            "include_user_affiliations": 1,
            "include_contentsession_resourcegroups_body": 1,
            "include_event_user": 1,
            "use_cache": 1,
        }
        result = self.request_json(f"v1/resources/{resource_id}.json", query, use_cache=True)
        if not isinstance(result, dict):
            raise RuntimeError(f"ASH resource response was not an object: {type(result).__name__}")
        return result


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
            if record.get("record_id"):
                ids.add(str(record["record_id"]))
    return ids


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    meeting_records.require_valid_json_record(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True))
        handle.write("\n")


def collect(args: argparse.Namespace) -> int:
    client = ASHClient(
        cache_dir=args.cache_dir,
        api_base_url=args.api_base_url,
        user_agent=args.user_agent,
        username=args.basic_auth_username,
        password=args.basic_auth_password,
        delay=args.delay,
        jitter=args.jitter,
        refresh_cache=args.refresh_cache,
        retries=args.retries,
        retry_backoff=args.retry_backoff,
    )
    existing_ids = load_existing_ids(args.out)
    prefix = record_prefix(args)
    collected = 0
    page = args.start_page
    while True:
        items = client.media_items(args.vm_event_id, page=page, per_page=args.page_size, only_abstracts=not args.include_content)
        log(args, f"Page {page}: {len(items)} media item(s)")
        if not items:
            break
        for item in items:
            body = media_item_body(item)
            if not args.include_content and not is_abstract_body(body):
                continue
            resource_id = clean_text(body.get("id") or item.get("mediable_id"))
            if not resource_id:
                continue
            record_id = f"{prefix}-{resource_id}" if prefix else resource_id
            if record_id in existing_ids:
                continue
            if args.fetch_details:
                try:
                    body = client.resource(resource_id, args.vm_event_id)
                except Exception as exc:
                    log(args, f"Warning: could not fetch resource {resource_id}: {exc}", warning=True)
            record = ash_body_to_record(
                body,
                source=args.source,
                record_prefix_value=prefix,
                meeting_name_value=args.meeting_name,
                year=str(args.year or ""),
                program_url=args.program_url,
                api_base_url=args.api_base_url,
                vm_event_id=args.vm_event_id,
            )
            append_jsonl(args.out, record)
            existing_ids.add(record_id)
            collected += 1
            log(args, f"  wrote {record_id}")
            if args.limit and collected >= args.limit:
                return collected
        if len(items) < args.page_size:
            break
        page += 1
        if args.max_pages and page >= args.start_page + args.max_pages:
            break
    return collected


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm-event-id", required=True, help="vmRevolution event id, e.g. 687 for ASH 2025")
    parser.add_argument("--year", help="Meeting year written to normalized records")
    parser.add_argument("--meeting-name", default="", help="Meeting name override written to normalized records")
    parser.add_argument("--source", default="ash", help='Normalized source value, default "ash"')
    parser.add_argument("--record-prefix", default="", help="Record ID prefix, default SOURCE+YEAR")
    parser.add_argument("--out", type=Path, required=True, help="Output meeting_record.v1 JSONL path")
    parser.add_argument("--cache-dir", type=Path, default=Path("data/raw/ash"))
    parser.add_argument("--program-url", default=DEFAULT_PROGRAM_URL)
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--start-page", type=int, default=1)
    parser.add_argument("--max-pages", type=int)
    parser.add_argument("--limit", type=int, default=0, help="Stop after writing this many new records")
    parser.add_argument("--fetch-details", action="store_true", help="Fetch resource detail records for richer affiliations")
    parser.add_argument("--include-content", action="store_true", help="Include non-abstract presentation content resources")
    parser.add_argument("--delay", type=float, default=1.0, help="Delay before uncached API requests")
    parser.add_argument("--jitter", type=float, default=0.5, help="Random extra delay before uncached API requests")
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--retry-backoff", type=float, default=5.0)
    parser.add_argument("--refresh-cache", action="store_true")
    parser.add_argument("--api-base-url", default=DEFAULT_API_BASE_URL)
    parser.add_argument("--basic-auth-username", default=DEFAULT_BASIC_AUTH_USERNAME)
    parser.add_argument("--basic-auth-password", default=DEFAULT_BASIC_AUTH_PASSWORD)
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    parser.add_argument("--quiet", action="store_true")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.page_size < 1 or args.page_size > 200:
        parser.error("--page-size must be between 1 and 200")
    count = collect(args)
    print(f"Collected {count} new records", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
