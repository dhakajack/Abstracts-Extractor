#!/usr/bin/env python3
"""Collect ASH Annual Program abstracts into meeting_record.v1 JSONL."""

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
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

import pycountry
from bs4 import BeautifulSoup, NavigableString, Tag

import meeting_records


DEFAULT_PROGRAM_URL = "https://onlineprogram.hematology.org/"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 "
    "MeetingRecordCollector/0.1"
)
DEFAULT_PROGRAMS = ("Oral Abstract Session", "Poster Abstract Session")
DEFAULT_MEETING_TIME_ZONE = "America/Chicago"
COUNTRY_ALIASES = {
    "korea, republic of": "South Korea",
    **meeting_records.COUNTRY_ALIASES,
}
CREDENTIAL_TOKENS = {
    "ba", "bch", "bmed", "bpharm", "bs", "bsc", "chb", "dmedsci", "do",
    "dphil", "dr", "facp", "faha", "fanzcp", "fracs", "fracp", "frcp",
    "frcpa", "ma", "mb", "mba", "mbbs", "mbchb", "md", "med", "medsc",
    "medsci", "meng", "mha", "mph", "mphil", "ms", "msc", "np", "pharmd",
    "phd", "prof", "rn",
}


def log(args: argparse.Namespace, message: str, *, warning: bool = False) -> None:
    if warning or not getattr(args, "quiet", False):
        print(message, file=sys.stderr)


def clean_text(value: Any | None) -> str:
    text = html.unescape(str(value or ""))
    return re.sub(r"\s+", " ", text).strip()


def compact_dict(values: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value not in (None, "", [], {})}


def stable_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def stable_cache_name(method: str, url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    slug = re.sub(
        r"[^A-Za-z0-9]+",
        "_",
        f"{method}_{parsed.netloc}{parsed.path}_{parsed.query}",
    ).strip("_")
    return f"{slug[:120]}_{stable_hash({'method': method, 'url': url})}.html"


def absolute_url(base_url: str, path: str, query: dict[str, Any] | None = None) -> str:
    url = urllib.parse.urljoin(base_url.rstrip("/") + "/", path)
    if query:
        values = {key: value for key, value in query.items() if value not in (None, "", [], {})}
        if values:
            url = f"{url}?{urllib.parse.urlencode(values, doseq=True)}"
    return url


def record_prefix(args: argparse.Namespace) -> str:
    if getattr(args, "record_prefix", ""):
        return clean_text(args.record_prefix)
    return f"{clean_text(args.source)}{clean_text(args.year)}".upper()


def tag_text(tag: Tag | None) -> str:
    return clean_text(tag.get_text(" ", strip=True) if tag else "")


def panel_body_text(panel: Tag | None) -> str:
    if panel is None:
        return ""
    parts: list[str] = []
    for child in panel.children:
        if isinstance(child, Tag) and child.name in {"h1", "h2", "h3"}:
            continue
        if isinstance(child, Tag):
            value = clean_text(child.get_text(" ", strip=True))
        elif isinstance(child, NavigableString):
            value = clean_text(str(child))
        else:
            value = ""
        if value:
            parts.append(value)
    return "\n".join(parts)


def unique_values(values: Iterable[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = clean_text(value)
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            found.append(cleaned)
    return found


def is_credential_chunk(value: str) -> bool:
    words = [re.sub(r"[^a-z]", "", token.casefold()) for token in re.findall(r"[A-Za-z]+", value)]
    compact = re.sub(r"[^a-z]", "", value.casefold())
    return bool(words) and (compact in CREDENTIAL_TOKENS or all(word in CREDENTIAL_TOKENS for word in words))


def split_author_credentials(value: str) -> tuple[str, str]:
    pieces = [piece.strip() for piece in clean_text(value).strip(" ,;").split(",")]
    credentials: list[str] = []
    while len(pieces) > 1 and is_credential_chunk(pieces[-1]):
        credentials.insert(0, pieces.pop())
    return clean_text(", ".join(piece for piece in pieces if piece)).strip(" ,;"), ", ".join(credentials)


def marker_values(value: str) -> list[str]:
    return [item for item in (clean_text(part) for part in re.split(r"[,;]", value)) if item]


def parse_author_mentions(container: Tag | None, *, implicit_first_marker: bool = False) -> list[dict[str, Any]]:
    if container is None:
        return []
    author_line = container.find("em") or container
    mentions: list[dict[str, Any]] = []
    current_parts: list[str] = []
    current_presenter = False

    def finish(markers: list[str]) -> None:
        nonlocal current_parts, current_presenter
        display = clean_text("".join(current_parts)).strip(" ,;")
        current_parts = []
        if not display:
            current_presenter = False
            return
        name, credentials = split_author_credentials(display)
        if implicit_first_marker and not markers and not mentions:
            markers = ["1"]
        item = {
            "name": name,
            "credentials": credentials,
            "affiliation_markers": markers,
            "is_presenter": current_presenter,
        }
        if name and mentions and mentions[-1]["name"].casefold() == name.casefold():
            previous = mentions[-1]
            previous["affiliation_markers"] = unique_values(previous["affiliation_markers"] + markers)
            previous["is_presenter"] = previous["is_presenter"] or current_presenter
            previous["credentials"] = previous["credentials"] or credentials
        elif name:
            mentions.append(item)
        current_presenter = False

    for child in author_line.children:
        if isinstance(child, NavigableString):
            current_parts.append(str(child))
        elif isinstance(child, Tag) and child.name == "sup":
            finish(marker_values(child.get_text(" ", strip=True)))
        elif isinstance(child, Tag):
            current_parts.append(child.get_text(" ", strip=True))
            if child.name in {"strong", "b"}:
                current_presenter = True
    finish([])
    return mentions


def parse_affiliations(container: Tag | None) -> dict[str, list[str]]:
    affiliations: dict[str, list[str]] = {}
    if container is None:
        return affiliations
    for row in container.find_all("div"):
        marker_tag = row.find("sup")
        if marker_tag is None:
            continue
        marker = clean_text(marker_tag.get_text(" ", strip=True))
        marker_tag.extract()
        value = tag_text(row).strip(" ,;")
        if marker and value:
            affiliations[marker] = unique_values([*affiliations.get(marker, []), value])
    return affiliations


def country_record(value: str) -> tuple[str, str]:
    cleaned = clean_text(value).strip(" .")
    alias = COUNTRY_ALIASES.get(cleaned.casefold())
    try:
        country = pycountry.countries.lookup(alias or cleaned)
        return country.name, country.alpha_2
    except LookupError:
        return (alias, "") if alias else ("", "")


def subdivision_matches(value: str, alpha2: str) -> bool:
    key = clean_text(value).casefold().strip(".")
    if not key or not alpha2:
        return False
    return any(
        key in {
            clean_text(item.name).casefold(),
            clean_text(item.code.split("-")[-1]).casefold(),
        }
        for item in pycountry.subdivisions.get(country_code=alpha2)
    )


def location_from_affiliation(affiliation: str) -> dict[str, str]:
    parts = [part.strip(" .") for part in clean_text(affiliation).split(",") if part.strip(" .")]
    if len(parts) < 2:
        return {"location": "", "city": "", "country": ""}

    country = ""
    alpha2 = ""
    country_width = 0
    for width in (2, 1):
        if len(parts) >= width:
            country, alpha2 = country_record(", ".join(parts[-width:]))
            if country:
                country_width = width
                break
    if not country:
        return {"location": ", ".join(parts[-2:]), "city": parts[-2], "country": ""}

    city_index = len(parts) - country_width - 1
    if city_index > 0 and subdivision_matches(parts[city_index], alpha2):
        city_index -= 1
    city = parts[city_index] if city_index >= 0 else ""
    return {
        "location": ", ".join(parts[city_index:]) if city_index >= 0 else country,
        "city": city,
        "country": country,
    }


def normalize_authors(
    mentions: list[dict[str, Any]],
    affiliations: dict[str, list[str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    authors: list[dict[str, Any]] = []
    source_authors: list[dict[str, Any]] = []
    for order, mention in enumerate(mentions, start=1):
        markers = mention.get("affiliation_markers") or []
        all_affiliations = unique_values(
            affiliation
            for marker in markers
            for affiliation in affiliations.get(marker, [])
        )
        selected = all_affiliations[0] if all_affiliations else ""
        location = location_from_affiliation(selected)
        authors.append(
            {
                "name": clean_text(mention.get("name")),
                "affiliation": selected,
                "location": location["location"],
                "city": location["city"],
                "country": location["country"],
                "order": order,
                "role": "Presenter" if mention.get("is_presenter") else "Author",
            }
        )
        source_authors.append(
            compact_dict(
                {
                    "name": mention.get("name"),
                    "credentials": mention.get("credentials"),
                    "affiliation_markers": markers,
                    "affiliations": all_affiliations,
                    "is_presenter": bool(mention.get("is_presenter")),
                }
            )
        )
    return authors, source_authors


def split_number_and_title(value: str) -> tuple[str, str]:
    match = re.match(r"^\s*(\S+)\s+(.+?)\s*$", clean_text(value))
    return (match.group(1), match.group(2)) if match else ("", clean_text(value))


def split_keywords(value: str) -> list[str]:
    return [item for item in (clean_text(part) for part in value.split(",")) if item]


def parse_local_times(date_text: str, time_text: str, time_zone: str) -> tuple[str, str]:
    if not date_text or not time_text or "-" not in time_text:
        return "", ""
    try:
        meeting_date = datetime.strptime(date_text, "%A, %B %d, %Y").date()
        start_text, end_text = [part.strip().replace(".", "") for part in time_text.split("-", 1)]
        zone = ZoneInfo(time_zone)
        start = datetime.combine(
            meeting_date,
            datetime.strptime(start_text.upper(), "%I:%M %p").time(),
            tzinfo=zone,
        )
        end = datetime.combine(
            meeting_date,
            datetime.strptime(end_text.upper(), "%I:%M %p").time(),
            tzinfo=zone,
        )
        return start.isoformat(), end.isoformat()
    except (KeyError, ValueError):
        return "", ""


@dataclass(frozen=True)
class SessionInfo:
    session_id: str
    title: str
    program: str
    date: str
    time: str
    location: str
    keywords: tuple[str, ...] = ()


@dataclass(frozen=True)
class PaperListing:
    paper_id: str
    abstract_number: str
    title: str
    authors: tuple[dict[str, Any], ...]
    source_authors: tuple[dict[str, Any], ...]
    affiliations: dict[str, list[str]]


@dataclass(frozen=True)
class PaperDetail:
    paper_id: str
    abstract_number: str
    title: str
    abstract_text: str
    disclosures: str
    keywords: tuple[str, ...] = ()


def parse_program_sessions(document: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(document, "html.parser")
    return unique_values(
        urllib.parse.urljoin(base_url, clean_text(link.get("href")))
        for link in soup.select('a[href*="session-details.aspx?sid="]')
        if clean_text(link.get("href"))
    )


def parse_session_info(soup: BeautifulSoup, session_url: str) -> SessionInfo:
    session_id = clean_text(
        urllib.parse.parse_qs(urllib.parse.urlsplit(session_url).query).get("sid", [""])[0]
    )
    title = tag_text(soup.select_one(".session-details .session-title"))
    program = re.sub(
        r"^Program:\s*",
        "",
        tag_text(soup.select_one(".session-details .session-program")),
        flags=re.IGNORECASE,
    )
    meta = [tag_text(item) for item in soup.select(".session-details .session-meta-item")]
    keywords = split_keywords(panel_body_text(soup.select_one("#ashcontent_pnlSessionKeywords")))
    return SessionInfo(
        session_id=session_id,
        title=title,
        program=program,
        date=meta[0] if len(meta) > 0 else "",
        time=meta[1] if len(meta) > 1 else "",
        location=meta[2] if len(meta) > 2 else "",
        keywords=tuple(keywords),
    )


def parse_session_page(
    document: str,
    session_url: str,
) -> tuple[SessionInfo, list[PaperListing], list[str]]:
    soup = BeautifulSoup(document, "html.parser")
    session = parse_session_info(soup, session_url)
    papers: list[PaperListing] = []
    for card in soup.select(".associated-paper-item"):
        title_link = card.select_one('a.paper-title-link[href*="paper-details.aspx?pid="]')
        if title_link is None:
            continue
        href = clean_text(title_link.get("href"))
        paper_id = clean_text(
            urllib.parse.parse_qs(urllib.parse.urlsplit(href).query).get("pid", [""])[0]
        )
        if not paper_id:
            continue
        abstract_number, title = split_number_and_title(tag_text(title_link))
        affiliations = parse_affiliations(card.select_one(".paper-affiliations"))
        authors, source_authors = normalize_authors(
            parse_author_mentions(card.select_one(".paper-authors")),
            affiliations,
        )
        papers.append(
            PaperListing(
                paper_id=paper_id,
                abstract_number=abstract_number,
                title=title,
                authors=tuple(authors),
                source_authors=tuple(source_authors),
                affiliations=affiliations,
            )
        )

    page_urls: list[str] = []
    for link in soup.select('a[href*="session-details.aspx"][href*="Page="]'):
        parsed = urllib.parse.urlsplit(urllib.parse.urljoin(session_url, clean_text(link.get("href"))))
        query = urllib.parse.parse_qs(parsed.query)
        query["PageSize"] = ["100"]
        flat_query = [(key, value) for key, values in query.items() for value in values]
        page_urls.append(
            urllib.parse.urlunsplit(
                (parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(flat_query), "")
            )
        )
    return session, papers, unique_values(page_urls)


def parse_paper_detail(document: str, detail_url: str) -> PaperDetail:
    soup = BeautifulSoup(document, "html.parser")
    paper_id = clean_text(
        urllib.parse.parse_qs(urllib.parse.urlsplit(detail_url).query).get("pid", [""])[0]
    )
    paper_section = next(
        (
            section
            for section in soup.select(".session-details")
            if tag_text(section.select_one(".session-label")).casefold() == "paper"
        ),
        None,
    )
    abstract_number, title = split_number_and_title(
        tag_text(paper_section.select_one(".session-title") if paper_section else None)
    )
    if not paper_id or not title:
        raise ValueError(f"Could not parse ASH paper identity from {detail_url}")
    return PaperDetail(
        paper_id=paper_id,
        abstract_number=abstract_number,
        title=title,
        abstract_text=panel_body_text(soup.select_one("#pnlPaperAbstract")),
        disclosures=panel_body_text(soup.select_one("#ashcontent_pnlPaperDisclosures")),
        keywords=tuple(
            split_keywords(panel_body_text(soup.select_one("#ashcontent_pnlSessionKeywords")))
        ),
    )


def paper_to_record(
    listing: PaperListing,
    detail: PaperDetail,
    session: SessionInfo,
    *,
    source: str,
    record_prefix_value: str,
    meeting_name: str,
    year: str,
    detail_url: str,
    program_url: str,
    meeting_time_zone: str = DEFAULT_MEETING_TIME_ZONE,
) -> dict[str, Any]:
    start_local, end_local = parse_local_times(session.date, session.time, meeting_time_zone)
    abstract_number = detail.abstract_number or listing.abstract_number
    title = detail.title or listing.title
    return {
        "schema_version": meeting_records.SCHEMA_VERSION,
        "source": clean_text(source),
        "record_id": (
            f"{record_prefix_value}-{listing.paper_id}"
            if record_prefix_value
            else listing.paper_id
        ),
        "abstract_number": abstract_number,
        "title": title,
        "authors": [dict(author) for author in listing.authors],
        "url": detail_url,
        "doi": "",
        "journal_citation": "",
        "meeting": compact_dict(
            {
                "name": meeting_name,
                "year": clean_text(year),
                "short_name": f"ASH {clean_text(year)}" if year else "ASH",
                "program_url": program_url,
            }
        ),
        "session": compact_dict(
            {
                "id": session.session_id,
                "name": session.title,
                "type": session.program,
                "date": session.date,
                "time": session.time,
                "start_local": start_local,
                "end_local": end_local,
                "location": session.location,
            }
        ),
        "abstract": compact_dict(
            {
                "number": abstract_number,
                "text": detail.abstract_text,
                "type": session.program,
            }
        ),
        "source_metadata": compact_dict(
            {
                "platform": "ash_online_program",
                "paper_id": listing.paper_id,
                "session_id": session.session_id,
                "detail_url": detail_url,
                "program_url": program_url,
                "keywords": list(detail.keywords or session.keywords),
                "disclosures": detail.disclosures,
                "source_authors": [dict(author) for author in listing.source_authors],
                "affiliations_by_marker": listing.affiliations,
            }
        ),
    }


@dataclass
class ASHClient:
    cache_dir: Path
    program_url: str = DEFAULT_PROGRAM_URL
    user_agent: str = DEFAULT_USER_AGENT
    delay: float = 1.0
    jitter: float = 0.5
    refresh_cache: bool = False
    retries: int = 3
    retry_backoff: float = 5.0

    def headers(self) -> dict[str, str]:
        return {
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Encoding": "gzip",
            "User-Agent": self.user_agent,
        }

    def request_text(self, url: str, *, use_cache: bool = True) -> str:
        cache_path = self.cache_dir / stable_cache_name("GET", url)
        if use_cache and cache_path.exists() and not self.refresh_cache:
            return cache_path.read_text(encoding="utf-8")

        last_error: Exception | None = None
        for attempt in range(1, self.retries + 1):
            if self.delay > 0 or self.jitter > 0:
                time.sleep(self.delay + random.uniform(0.0, max(self.jitter, 0.0)))
            retry_after = 0.0
            try:
                request = urllib.request.Request(url, headers=self.headers(), method="GET")
                with urllib.request.urlopen(request, timeout=60) as response:
                    raw_body = response.read()
                    if (
                        "gzip" in (response.headers.get("Content-Encoding", "") or "").lower()
                        or raw_body.startswith(b"\x1f\x8b")
                    ):
                        raw_body = gzip.decompress(raw_body)
                    charset = response.headers.get_content_charset() or "utf-8"
                    result = raw_body.decode(charset, "replace")
                if use_cache:
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_text(result, encoding="utf-8")
                return result
            except urllib.error.HTTPError as exc:
                last_error = RuntimeError(
                    f"HTTP {exc.code} while fetching {url}: {exc.reason}"
                )
                try:
                    retry_after = float(exc.headers.get("Retry-After", "0") or 0)
                except ValueError:
                    retry_after = 0.0
                if exc.code < 500 and exc.code != 429:
                    break
            except (urllib.error.URLError, TimeoutError, UnicodeError) as exc:
                last_error = exc
            if attempt < self.retries:
                time.sleep(max(self.retry_backoff * attempt, retry_after))
        raise RuntimeError(f"Failed to fetch {url}: {last_error}")

    def program(self, program: str) -> tuple[str, str]:
        url = absolute_url(self.program_url, "results-program.aspx", {"program": program})
        return url, self.request_text(url)

    def session(
        self,
        session_url: str,
        *,
        page: int = 1,
        page_size: int = 100,
    ) -> tuple[str, str]:
        parsed = urllib.parse.urlsplit(session_url)
        query = urllib.parse.parse_qs(parsed.query)
        query["Page"] = [str(page)]
        query["PageSize"] = [str(page_size)]
        flat_query = [(key, value) for key, values in query.items() for value in values]
        url = urllib.parse.urlunsplit(
            (parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(flat_query), "")
        )
        return url, self.request_text(url)

    def paper(self, paper_id: str) -> tuple[str, str]:
        url = absolute_url(self.program_url, "paper-details.aspx", {"pid": paper_id})
        return url, self.request_text(url)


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
        program_url=args.program_url,
        user_agent=args.user_agent,
        delay=args.delay,
        jitter=args.jitter,
        refresh_cache=args.refresh_cache,
        retries=args.retries,
        retry_backoff=args.retry_backoff,
    )
    prefix = record_prefix(args)
    existing_ids = load_existing_ids(args.out)
    seen_sessions: set[str] = set()
    seen_papers: set[str] = set()
    collected = 0

    for program in args.programs:
        program_url, program_html = client.program(program)
        session_urls = parse_program_sessions(program_html, program_url)
        log(args, f"{program}: {len(session_urls)} session(s)")
        for session_url in session_urls:
            session_key = urllib.parse.parse_qs(
                urllib.parse.urlsplit(session_url).query
            ).get("sid", [session_url])[0]
            if session_key in seen_sessions:
                continue
            seen_sessions.add(session_key)

            first_url, first_html = client.session(
                session_url,
                page=1,
                page_size=args.session_page_size,
            )
            session, first_listings, page_urls = parse_session_page(first_html, first_url)
            listing_pages = [first_listings]
            for page_url in page_urls:
                page_number = urllib.parse.parse_qs(
                    urllib.parse.urlsplit(page_url).query
                ).get("Page", ["1"])[0]
                if page_number == "1":
                    continue
                page_html = client.request_text(page_url)
                _session, page_listings, _page_urls = parse_session_page(
                    page_html,
                    page_url,
                )
                listing_pages.append(page_listings)

            log(
                args,
                f"Session {session.session_id}: "
                f"{sum(len(items) for items in listing_pages)} paper listing(s)",
            )
            for listings in listing_pages:
                for listing in listings:
                    if listing.paper_id in seen_papers:
                        continue
                    seen_papers.add(listing.paper_id)
                    record_id = (
                        f"{prefix}-{listing.paper_id}" if prefix else listing.paper_id
                    )
                    if record_id in existing_ids:
                        continue

                    detail_url, detail_html = client.paper(listing.paper_id)
                    detail = parse_paper_detail(detail_html, detail_url)
                    record = paper_to_record(
                        listing,
                        detail,
                        session,
                        source=args.source,
                        record_prefix_value=prefix,
                        meeting_name=args.meeting_name,
                        year=str(args.year),
                        detail_url=detail_url,
                        program_url=args.program_url,
                        meeting_time_zone=args.meeting_time_zone,
                    )
                    append_jsonl(args.out, record)
                    existing_ids.add(record_id)
                    collected += 1
                    log(args, f"  wrote {record_id}")
                    if args.limit and collected >= args.limit:
                        return collected
    return collected


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", required=True)
    parser.add_argument("--meeting-name", default="ASH Annual Meeting")
    parser.add_argument("--source", default="ash")
    parser.add_argument("--record-prefix", default="")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, default=Path("data/raw/ash"))
    parser.add_argument("--program-url", default=DEFAULT_PROGRAM_URL)
    parser.add_argument(
        "--program",
        dest="programs",
        action="append",
        choices=DEFAULT_PROGRAMS,
        help="Program to collect; repeat as needed. Defaults to oral and poster abstracts.",
    )
    parser.add_argument("--session-page-size", type=int, default=100)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--delay", type=float, default=1.0)
    parser.add_argument("--jitter", type=float, default=0.5)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--retry-backoff", type=float, default=5.0)
    parser.add_argument("--refresh-cache", action="store_true")
    parser.add_argument("--meeting-time-zone", default=DEFAULT_MEETING_TIME_ZONE)
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    parser.add_argument("--quiet", action="store_true")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.session_page_size < 1 or args.session_page_size > 100:
        parser.error("--session-page-size must be between 1 and 100")
    if args.delay < 0 or args.jitter < 0 or args.retry_backoff < 0:
        parser.error("request timing values must not be negative")
    if args.retries < 1:
        parser.error("--retries must be at least 1")
    args.programs = tuple(args.programs or DEFAULT_PROGRAMS)
    count = collect(args)
    print(f"Collected {count} new records", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
