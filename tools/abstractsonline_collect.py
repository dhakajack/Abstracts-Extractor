#!/usr/bin/env python3
"""Collect AbstractsOnline PP8/OE3 presentation records into meeting_record.v1 JSONL."""

from __future__ import annotations

import argparse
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
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import meeting_records
import pycountry


DEFAULT_API_BASE_URL = "https://www.abstractsonline.com/oe3"
DEFAULT_PLANNER_BASE_URL = "https://www.abstractsonline.com/pp8/"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 "
    "MeetingRecordCollector/0.1"
)
BACKPACK_USERNAME = "backpack"
BACKPACK_PASSWORD = "89j34jks98cnjks989p;nfs44"
US_ALPHA2 = "US"
CANADA_ALPHA2 = "CA"
COUNTRY_ALIASES = {
    "korea, republic of": "South Korea",
    "republic of korea": "South Korea",
}
CHINA_DIRECT_ADMIN_CITIES = {"beijing", "chongqing", "shanghai", "tianjin"}


def log(args: argparse.Namespace, message: str, *, warning: bool = False) -> None:
    if warning or not getattr(args, "quiet", False):
        print(message, file=sys.stderr)


def clean_text(value: Any | None) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"\s+", " ", text)
    return text.strip()


class TextExtractor(HTMLParser):
    BLOCK_TAGS = {"div", "p", "br", "li", "tr", "table", "section", "h1", "h2", "h3"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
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


def html_to_text(value: Any | None) -> str:
    parser = TextExtractor()
    parser.feed(str(value or ""))
    parser.close()
    return parser.text()


def stable_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def stable_cache_name(method: str, url: str, payload: Any | None = None) -> str:
    parsed = urllib.parse.urlsplit(url)
    slug = re.sub(r"[^A-Za-z0-9]+", "_", f"{method}_{parsed.netloc}{parsed.path}_{parsed.query}").strip("_")
    digest = stable_hash({"method": method, "url": url, "payload": payload})
    return f"{slug[:120]}_{digest}.json"


def compact_dict(values: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value not in (None, "", [], {})}


def planner_url(meeting_id: str, base_url: str = DEFAULT_PLANNER_BASE_URL) -> str:
    return f"{base_url.rstrip('/')}/#!/{clean_text(meeting_id)}"


def api_url(api_base_url: str, path: str) -> str:
    return urllib.parse.urljoin(api_base_url.rstrip("/") + "/", path.lstrip("/"))


def record_prefix(args: argparse.Namespace) -> str:
    if getattr(args, "record_prefix", ""):
        return clean_text(args.record_prefix)
    pieces = [clean_text(getattr(args, "source", "")), clean_text(getattr(args, "year", ""))]
    return "".join(piece for piece in pieces if piece).upper()


def meeting_year_from_metadata(meeting: dict[str, Any], fallback: str = "") -> str:
    for key in ("Year", "MeetingYear", "year"):
        if meeting.get(key):
            return clean_text(meeting.get(key))
    start = clean_text(meeting.get("Start") or meeting.get("StartDate"))
    match = re.search(r"\b(20\d{2})\b", start)
    return match.group(1) if match else clean_text(fallback)


def meeting_name_from_metadata(meeting: dict[str, Any], fallback: str = "") -> str:
    return clean_text(
        fallback
        or meeting.get("Name")
        or meeting.get("ShortName")
        or meeting.get("Title")
        or meeting.get("AssociationName")
    )


def normalize_marker(value: str) -> str:
    return clean_text(value).strip(" ,.;")


def clean_author_name(value: Any | None) -> str:
    name = clean_text(html_to_text(value)).strip(" ,;")
    name = re.sub(r"\s*[*#,†‡§]+$", "", name)
    return clean_text(name)


def split_author_block(author_block: str) -> tuple[str, str]:
    parts = re.split(r"(?:<br\s*/?>\s*){2,}", author_block or "", maxsplit=1, flags=re.IGNORECASE)
    if len(parts) == 1:
        parts = re.split(r";\s*<br\s*/?>\s*", author_block or "", maxsplit=1, flags=re.IGNORECASE)
        if len(parts) == 1:
            return parts[0], ""
    return parts[0], parts[1]


def parse_affiliations(affiliations_html: str) -> dict[str, str]:
    pieces = re.split(r"<sup>(.*?)</sup>", affiliations_html or "", flags=re.IGNORECASE | re.DOTALL)
    affiliations: dict[str, str] = {}
    for index in range(1, len(pieces), 2):
        marker = normalize_marker(html_to_text(pieces[index]))
        text = html_to_text(pieces[index + 1] if index + 1 < len(pieces) else "")
        text = text.strip(" ,;")
        if marker and text and marker not in affiliations:
            affiliations[marker] = text
    return affiliations


def parse_author_mentions(authors_html: str) -> list[dict[str, Any]]:
    mentions: list[dict[str, Any]] = []
    pattern = re.compile(
        r"(?P<name>.*?)(?P<markers>(?:\s*<sup>.*?</sup>)+)\s*(?:,|$)",
        re.IGNORECASE | re.DOTALL,
    )
    for match in pattern.finditer(authors_html or ""):
        name_html = match.group("name")
        markers_html = match.group("markers")
        name = clean_author_name(name_html)
        markers = [normalize_marker(html_to_text(item)) for item in re.findall(r"<sup>(.*?)</sup>", markers_html, flags=re.I | re.S)]
        markers = [marker for marker in markers if marker]
        if not name:
            continue
        mentions.append({"name": name, "affiliation_markers": markers, "is_bold": bool(re.search(r"<b\b", name_html, re.I))})
    return mentions


def first_unnumbered_affiliation(value: str) -> str:
    affiliation = html_to_text(value).strip(" .,;")
    if not affiliation:
        return ""
    if ";" in affiliation:
        return clean_text(affiliation.split(";", 1)[0])

    parts = [part.strip() for part in affiliation.split(",") if part.strip()]
    if len(parts) < 2:
        return clean_text(affiliation)
    for index, part in enumerate(parts[1:], start=1):
        if subdivision_matches(part, US_ALPHA2) or subdivision_matches(part, CANADA_ALPHA2) or lookup_country(part):
            return ", ".join(parts[: index + 1])
    return clean_text(affiliation)


def parse_presenter_author_block(author_block: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]] | None:
    matches = list(re.finditer(r"<presenter\b[^>]*>(.*?)</presenter>", author_block or "", flags=re.IGNORECASE | re.DOTALL))
    if not matches:
        return None

    affiliation = first_unnumbered_affiliation(author_block[matches[-1].end() :])
    location = derive_location_from_affiliation(affiliation)
    authors: list[dict[str, Any]] = []
    source_authors: list[dict[str, Any]] = []
    for order, match in enumerate(matches, start=1):
        name_html = match.group(1)
        name = clean_author_name(name_html)
        if not name:
            continue
        authors.append(
            {
                "name": name,
                "affiliation": affiliation,
                "location": location.get("location", ""),
                "city": location.get("city", ""),
                "country": location.get("country", ""),
                "order": order,
                "role": "Author",
            }
        )
        source_authors.append(
            {
                "name": name,
                "affiliation_markers": [],
                "selected_affiliation_marker": "",
                "is_bold": bool(re.search(r"<b\b", name_html, re.I)),
                "is_underlined": bool(re.search(r"<u\b", name_html, re.I)),
            }
        )
    return authors, source_authors


def parse_plain_author_block(author_block: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]] | None:
    authors_html, affiliation_html = split_author_block(author_block)
    if "<sup" in authors_html.casefold() or "<presenter" in authors_html.casefold():
        return None
    affiliation = first_unnumbered_affiliation(affiliation_html)
    if not affiliation:
        return None

    location = derive_location_from_affiliation(affiliation)
    authors: list[dict[str, Any]] = []
    source_authors: list[dict[str, Any]] = []
    for order, name_html in enumerate(re.split(r"\s*,\s*", authors_html), start=1):
        name = clean_author_name(name_html)
        if not name:
            continue
        authors.append(
            {
                "name": name,
                "affiliation": affiliation,
                "location": location.get("location", ""),
                "city": location.get("city", ""),
                "country": location.get("country", ""),
                "order": order,
                "role": "Author",
            }
        )
        source_authors.append(
            {
                "name": name,
                "affiliation_markers": [],
                "selected_affiliation_marker": "",
                "is_bold": bool(re.search(r"<b\b", name_html, re.I)),
            }
        )
    return (authors, source_authors) if authors else None


def subdivision_matches(value: str, country_alpha2: str) -> bool:
    key = clean_text(value).casefold().strip(".")
    if not key or not country_alpha2:
        return False
    for subdivision in pycountry.subdivisions.get(country_code=country_alpha2):
        name_key = clean_text(subdivision.name).casefold()
        code_key = clean_text(subdivision.code.split("-")[-1]).casefold()
        names = {
            name_key,
            code_key,
        }
        if key in names or name_key.startswith(f"{key} "):
            return True
    return False


def lookup_country(value: str) -> str:
    cleaned = clean_text(value).strip(" .")
    if not cleaned:
        return ""
    local_alias = COUNTRY_ALIASES.get(cleaned.casefold())
    if local_alias:
        return local_alias
    alias = meeting_records.COUNTRY_ALIASES.get(cleaned.casefold())
    if alias:
        return alias
    country, _alpha2 = lookup_country_record(cleaned)
    return country


def lookup_country_record(value: str) -> tuple[str, str]:
    cleaned = clean_text(value).strip(" .")
    local_alias = COUNTRY_ALIASES.get(cleaned.casefold())
    if local_alias:
        try:
            country = pycountry.countries.lookup(local_alias)
            return country.name, country.alpha_2
        except LookupError:
            return local_alias, ""
    alias = meeting_records.COUNTRY_ALIASES.get(cleaned.casefold())
    if alias:
        try:
            country = pycountry.countries.lookup(alias)
            return country.name, country.alpha_2
        except LookupError:
            return alias, ""
    try:
        country = pycountry.countries.lookup(cleaned)
        return country.name, country.alpha_2
    except LookupError:
        return "", ""


def derive_location_from_affiliation(affiliation: str | None) -> dict[str, str]:
    parts = [part.strip(" .") for part in clean_text(affiliation).split(",") if part.strip(" .")]
    if len(parts) < 2:
        return {}

    if len(parts) >= 3:
        inverted_country = lookup_country(", ".join(parts[-2:]))
        if inverted_country:
            return {"location": ", ".join(parts[-3:]), "city": parts[-3], "country": inverted_country}

    last = parts[-1]
    for country_name, alpha2 in (("United States", US_ALPHA2), ("Canada", CANADA_ALPHA2)):
        if subdivision_matches(last, alpha2):
            if len(parts) >= 3 and subdivision_matches(parts[-2], alpha2):
                location_parts = parts[-3:]
                city = parts[-3]
            else:
                location_parts = parts[-2:]
                city = parts[-2]
            return {"location": ", ".join(location_parts), "city": city, "country": country_name}

    country, alpha2 = lookup_country_record(last)
    if country:
        if (
            len(parts) >= 3
            and alpha2
            and subdivision_matches(parts[-2], alpha2)
            and not (alpha2 == "CN" and parts[-2].casefold() in CHINA_DIRECT_ADMIN_CITIES)
        ):
            location_parts = parts[-3:]
            city = parts[-3]
        else:
            location_parts = parts[-2:]
            city = parts[-2]
        return {"location": ", ".join(location_parts), "city": city, "country": country}

    return {}


def parse_author_block(author_block: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    presenter_result = parse_presenter_author_block(author_block)
    if presenter_result is not None:
        return presenter_result

    plain_result = parse_plain_author_block(author_block)
    if plain_result is not None:
        return plain_result

    authors_html, affiliations_html = split_author_block(author_block)
    affiliations = parse_affiliations(affiliations_html)
    if not affiliations:
        unnumbered_affiliation = first_unnumbered_affiliation(affiliations_html)
    else:
        unnumbered_affiliation = ""
    authors: list[dict[str, Any]] = []
    source_authors: list[dict[str, Any]] = []
    for order, mention in enumerate(parse_author_mentions(authors_html), start=1):
        marker = mention["affiliation_markers"][0] if mention["affiliation_markers"] else ""
        affiliation = affiliations.get(marker, unnumbered_affiliation)
        author = {
            "name": mention["name"],
            "affiliation": affiliation,
            "location": "",
            "city": "",
            "country": "",
            "order": order,
            "role": "Author",
        }
        author.update(derive_location_from_affiliation(affiliation))
        authors.append(author)
        source_authors.append(
            {
                "name": mention["name"],
                "affiliation_markers": mention["affiliation_markers"],
                "selected_affiliation_marker": marker,
                "is_bold": mention["is_bold"],
            }
        )
    return authors, source_authors


def additional_fields_to_dict(fields: Any) -> dict[str, Any]:
    if not isinstance(fields, list):
        return {}
    result: dict[str, Any] = {}
    for item in fields:
        if not isinstance(item, dict):
            continue
        key = clean_text(
            item.get("Name")
            or item.get("FieldName")
            or item.get("Title")
            or item.get("Label")
            or item.get("Key")
        )
        if not key:
            continue
        value = (
            item.get("Value")
            if "Value" in item
            else item.get("Values")
            if "Values" in item
            else item.get("Text")
            if "Text" in item
            else item.get("DisplayValue")
        )
        result[key] = value
    return result


def field_value(fields: dict[str, Any], *names: str) -> Any:
    normalized = {clean_text(key).casefold(): value for key, value in fields.items()}
    for name in names:
        value = normalized.get(clean_text(name).casefold())
        if value not in (None, "", [], {}):
            return value
    return ""


def clean_list_value(value: Any) -> list[str]:
    if isinstance(value, list):
        return [clean_text(item.get("Value") if isinstance(item, dict) else item) for item in value if clean_text(item.get("Value") if isinstance(item, dict) else item)]
    if isinstance(value, str):
        parts = [part.strip() for part in re.split(r"[;|]", value) if part.strip()]
        return parts or [clean_text(value)]
    return []


def abstractsonline_detail_to_record(
    detail: dict[str, Any],
    *,
    meeting: dict[str, Any] | None = None,
    session: dict[str, Any] | None = None,
    search_hit: dict[str, Any] | None = None,
    source: str = "aacr",
    record_prefix_value: str = "",
    meeting_name_value: str = "",
    year: str = "",
    planner_url_value: str = "",
    api_base_url: str = DEFAULT_API_BASE_URL,
) -> dict[str, Any]:
    meeting = meeting or {}
    session = session or {}
    additional_fields = additional_fields_to_dict(detail.get("AdditionalFields"))
    session_fields = additional_fields_to_dict(session.get("AdditionalFields"))
    authors, source_authors = parse_author_block(clean_text(detail.get("AuthorBlock")))
    presentation_id = clean_text(detail.get("Id"))
    abstract_number = clean_text(detail.get("PresentationNumber") or detail.get("Number"))
    session_id = clean_text(detail.get("SessionId") or session.get("Id"))
    meeting_id = clean_text(meeting.get("ID") or meeting.get("Id") or detail.get("ProgramId"))
    prefix = clean_text(record_prefix_value)
    title_html = detail.get("Title")
    abstract_html = detail.get("Abstract")
    record = {
        "schema_version": meeting_records.SCHEMA_VERSION,
        "source": clean_text(source),
        "record_id": f"{prefix}-{presentation_id}" if prefix else presentation_id,
        "abstract_number": abstract_number,
        "title": html_to_text(title_html),
        "authors": authors,
        "url": planner_url_value,
        "doi": clean_text(detail.get("DOI") or detail.get("Doi")),
        "journal_citation": "",
        "meeting": compact_dict(
            {
                "name": meeting_name_from_metadata(meeting, meeting_name_value),
                "year": meeting_year_from_metadata(meeting, year),
                "id": meeting_id,
                "association": meeting.get("AssociationName"),
                "association_abbreviation": meeting.get("AssociationAbbreviation"),
                "short_name": meeting.get("ShortName"),
                "dates": meeting.get("Dates"),
                "start": meeting.get("Start"),
                "end": meeting.get("End"),
                "location": meeting.get("Location"),
            }
        ),
        "session": compact_dict(
            {
                "id": session_id,
                "number": session.get("Number"),
                "name": detail.get("SessionTitle") or session.get("Title"),
                "type": field_value(session_fields, "SessionName", "Session Category", "SessionCategoryBasic"),
                "date": session.get("Date"),
                "start": detail.get("Start") or session.get("Start"),
                "end": detail.get("End") or session.get("End"),
                "time": detail.get("StartTime") or session.get("StartTime"),
                "location": detail.get("Location") or session.get("Location"),
            }
        ),
        "abstract": compact_dict(
            {
                "number": abstract_number,
                "html": abstract_html,
                "text": html_to_text(abstract_html),
            }
        ),
        "source_metadata": compact_dict(
            {
                "platform": "abstractsonline",
                "meeting_id": meeting_id,
                "presentation_id": presentation_id,
                "api_presentation_url": api_url(api_base_url, f"Program/{meeting_id}/Presentation/{presentation_id}") if meeting_id and presentation_id else "",
                "api_session_url": api_url(api_base_url, f"Program/{meeting_id}/Session/{session_id}") if meeting_id and session_id else "",
                "presentation_number": abstract_number,
                "presenter_display_name": detail.get("PresenterDisplayName"),
                "presenter_key": detail.get("PresenterKey"),
                "posterboard_number": detail.get("PosterboardNumber"),
                "position_in_session": detail.get("PositionInSession"),
                "activity": detail.get("Activity"),
                "status": detail.get("Status"),
                "thumbnail_url": detail.get("ThumbnailUrl") or detail.get("Thumbnail"),
                "cslide_event_id": meeting.get("CSlideEventId"),
                "cslide_event_short_name": meeting.get("CSlideEventShortName"),
                "topics": clean_list_value(field_value(additional_fields, "Topics", "Topic")),
                "keywords": clean_list_value(field_value(additional_fields, "Keywords", "Keyword")),
                "additional_fields": additional_fields,
                "session_additional_fields": session_fields,
                "source_authors": source_authors,
                "author_block_html": detail.get("AuthorBlock"),
                "disclosure_block_html": detail.get("DisclosureBlock"),
                "search_hit": search_hit,
            }
        ),
    }
    return record


@dataclass
class AbstractsOnlineClient:
    cache_dir: Path
    delay: float = 1.0
    jitter: float = 0.5
    api_base_url: str = DEFAULT_API_BASE_URL
    planner_base_url: str = DEFAULT_PLANNER_BASE_URL
    user_agent: str = DEFAULT_USER_AGENT
    refresh_cache: bool = False
    retries: int = 3
    retry_backoff: float = 5.0
    backpack_id: str = ""

    def headers(self, *, auth: bool = True) -> dict[str, str]:
        headers = {
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Content-Type": "application/json",
            "Caller": "PP8",
            "Origin": "https://www.abstractsonline.com",
            "Referer": self.planner_base_url,
            "User-Agent": self.user_agent,
            "Accept-Encoding": "gzip",
        }
        if auth:
            headers["Backpack"] = self.token()
        return headers

    def token(self) -> str:
        if not self.backpack_id:
            payload = {"Username": BACKPACK_USERNAME, "Password": BACKPACK_PASSWORD}
            response = self.request_json("POST", "Backpack/create", payload, auth=False, use_cache=False)
            self.backpack_id = clean_text(response.get("ID"))
            if not self.backpack_id:
                raise RuntimeError("AbstractsOnline backpack token response did not include ID")
        return self.backpack_id

    def request_json(
        self,
        method: str,
        path: str,
        payload: Any | None = None,
        *,
        auth: bool = True,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        url = api_url(self.api_base_url, path)
        cache_path = self.cache_dir / stable_cache_name(method.upper(), url, payload)
        if use_cache and cache_path.exists() and not self.refresh_cache:
            return json.loads(cache_path.read_text(encoding="utf-8"))

        body = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8") if method.upper() == "POST" else None
        last_error: Exception | None = None
        for attempt in range(1, self.retries + 1):
            if self.delay > 0 or self.jitter > 0:
                time.sleep(self.delay + random.uniform(0.0, max(self.jitter, 0.0)))
            try:
                request = urllib.request.Request(url, data=body, headers=self.headers(auth=auth), method=method.upper())
                with urllib.request.urlopen(request, timeout=60) as response:
                    raw_body = response.read()
                    if "gzip" in (response.headers.get("Content-Encoding", "") or "").lower() or raw_body.startswith(b"\x1f\x8b"):
                        raw_body = gzip.decompress(raw_body)
                    text = raw_body.decode("utf-8", "replace")
                    result = json.loads(text)
                if use_cache:
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
                return result
            except urllib.error.HTTPError as exc:
                last_error = RuntimeError(f"HTTP {exc.code} while fetching {url}: {exc.reason}")
                if exc.code in {401, 403} and auth:
                    self.backpack_id = ""
                if exc.code < 500 and exc.code not in {401, 403, 429}:
                    break
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
            if attempt < self.retries:
                time.sleep(self.retry_backoff * attempt)
        raise RuntimeError(f"Failed to fetch {url}: {last_error}")

    def meeting(self, meeting_id: str) -> dict[str, Any]:
        return self.request_json("GET", f"Program/{meeting_id}/Meeting")

    def module_status(self, meeting_id: str) -> dict[str, Any]:
        return self.request_json("GET", f"Program/{meeting_id}/ModuleStatus/cPlanner", use_cache=False)

    def create_presentation_search(self, meeting_id: str, phrase: str = "*") -> dict[str, Any]:
        return self.request_json("POST", f"Program/{meeting_id}/Search/New/presentation", {"Phrase": phrase}, use_cache=False)

    def search_status(self, meeting_id: str, search_id: str) -> dict[str, Any]:
        return self.request_json("GET", f"Program/{meeting_id}/Search/{search_id}", use_cache=False)

    def search_results(self, meeting_id: str, search_id: str, *, page: int, page_size: int, sort: str) -> dict[str, Any]:
        query = urllib.parse.urlencode({"page": page, "pagesize": page_size, "sort": sort})
        return self.request_json("GET", f"Program/{meeting_id}/Search/{search_id}/Results?{query}", use_cache=False)

    def presentation(self, meeting_id: str, presentation_id: str) -> dict[str, Any]:
        return self.request_json("GET", f"Program/{meeting_id}/Presentation/{presentation_id}")

    def session(self, meeting_id: str, session_id: str) -> dict[str, Any]:
        return self.request_json("GET", f"Program/{meeting_id}/Session/{session_id}")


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


def wait_for_search(client: AbstractsOnlineClient, args: argparse.Namespace, search_id: str) -> dict[str, Any]:
    for attempt in range(1, args.max_poll_attempts + 1):
        status = client.search_status(args.meeting_id, search_id)
        if clean_text(status.get("Status")).casefold() == "complete":
            return status
        log(args, f"Search {search_id}: status={status.get('Status') or 'unknown'} attempt={attempt}")
        time.sleep(max(args.poll_interval, 0.0))
    raise RuntimeError(f"Search {search_id} did not complete after {args.max_poll_attempts} poll attempts")


def collect(args: argparse.Namespace) -> int:
    client = AbstractsOnlineClient(
        cache_dir=args.cache_dir,
        delay=args.delay,
        jitter=args.jitter,
        api_base_url=args.api_base_url,
        planner_base_url=args.planner_base_url,
        user_agent=args.user_agent,
        refresh_cache=args.refresh_cache,
        retries=args.retries,
        retry_backoff=args.retry_backoff,
    )
    existing_ids = load_existing_ids(args.out)
    prefix = record_prefix(args)
    meeting_url = planner_url(args.meeting_id, args.planner_base_url)
    status = client.module_status(args.meeting_id)
    if clean_text(status.get("Status")).casefold() != "active":
        raise RuntimeError(f"AbstractsOnline cPlanner is not active for meeting {args.meeting_id}: {status}")
    meeting = client.meeting(args.meeting_id)
    search = client.create_presentation_search(args.meeting_id, args.query)
    search_id = clean_text(search.get("SearchId"))
    if not search_id:
        raise RuntimeError(f"AbstractsOnline search response did not include SearchId: {search}")
    search_status = wait_for_search(client, args, search_id)
    total = int(clean_text(search_status.get("Count") or search.get("Count") or "0") or "0")
    log(args, f"Search {search_id} complete: {total} presentation(s)")

    collected = 0
    page = args.start_page
    session_cache: dict[str, dict[str, Any]] = {}
    while True:
        results = client.search_results(args.meeting_id, search_id, page=page, page_size=args.page_size, sort=args.sort)
        hits = results.get("Results") or []
        log(args, f"Page {page}: {len(hits)} result(s)")
        if not hits:
            break
        for hit in hits:
            presentation_id = clean_text(hit.get("Id"))
            record_id = f"{prefix}-{presentation_id}" if prefix else presentation_id
            if not presentation_id or record_id in existing_ids:
                continue
            detail = client.presentation(args.meeting_id, presentation_id)
            session_id = clean_text(detail.get("SessionId"))
            session = {}
            if session_id:
                if session_id not in session_cache:
                    try:
                        session_cache[session_id] = client.session(args.meeting_id, session_id)
                    except Exception as exc:
                        log(args, f"Warning: could not fetch session {session_id}: {exc}", warning=True)
                        session_cache[session_id] = {}
                session = session_cache[session_id]
            record = abstractsonline_detail_to_record(
                detail,
                meeting=meeting,
                session=session,
                search_hit=hit,
                source=args.source,
                record_prefix_value=prefix,
                meeting_name_value=args.meeting_name,
                year=str(args.year or ""),
                planner_url_value=meeting_url,
                api_base_url=args.api_base_url,
            )
            append_jsonl(args.out, record)
            existing_ids.add(record_id)
            collected += 1
            log(args, f"  wrote {record_id}")
            if args.limit and collected >= args.limit:
                return collected
        if page * args.page_size >= total:
            break
        page += 1
        if args.max_pages and page >= args.start_page + args.max_pages:
            break
    return collected


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--meeting-id", required=True, help="AbstractsOnline meeting/program id, e.g. 21436")
    parser.add_argument("--year", help="Meeting year written to normalized records when metadata lacks a year")
    parser.add_argument("--meeting-name", default="", help="Meeting name override written to normalized records")
    parser.add_argument("--source", default="aacr", help='Normalized source value, e.g. "aacr"')
    parser.add_argument("--record-prefix", default="", help="Record ID prefix, default SOURCE+YEAR")
    parser.add_argument("--out", type=Path, required=True, help="Output meeting_record.v1 JSONL path")
    parser.add_argument("--cache-dir", type=Path, default=Path("data/raw/abstractsonline"))
    parser.add_argument("--query", default="*", help='Search phrase. Use "*" for all presentations.')
    parser.add_argument("--sort", default="1", help="AbstractsOnline search sort value, default 1")
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--start-page", type=int, default=1)
    parser.add_argument("--max-pages", type=int)
    parser.add_argument("--limit", type=int, default=0, help="Stop after writing this many new records")
    parser.add_argument("--delay", type=float, default=1.0, help="Delay before uncached API requests")
    parser.add_argument("--jitter", type=float, default=0.5, help="Random extra delay before uncached API requests")
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--retry-backoff", type=float, default=5.0)
    parser.add_argument("--max-poll-attempts", type=int, default=30)
    parser.add_argument("--poll-interval", type=float, default=1.0)
    parser.add_argument("--refresh-cache", action="store_true")
    parser.add_argument("--api-base-url", default=DEFAULT_API_BASE_URL)
    parser.add_argument("--planner-base-url", default=DEFAULT_PLANNER_BASE_URL)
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
