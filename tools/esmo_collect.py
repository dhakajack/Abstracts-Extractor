#!/usr/bin/env python3
"""Collect ESMO cslide programme records into meeting_record.v1 JSONL.

The collector uses a browser session to pass cslide's JavaScript challenge,
caches fetched HTML, follows pagination, and writes programme metadata/authors.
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
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import meeting_records


DEFAULT_BASE_URL = "https://cslide.ctimeetingtech.com"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 "
    "MeetingRecordCollector/0.1"
)
DEFAULT_DELAY = 1.0
DEFAULT_JITTER = 0.5
DEFAULT_CATEGORY_PATHS = {
    "presentations": "/{meeting_slug}/attendee/confcal/presentation/list?q=%2A",
    "posters": "/{meeting_slug}/attendee/confcal_1/presentation/list?q=%2A",
    "eposters": "/{meeting_slug}/attendee/confcal_2/presentation/list?q=%2A",
}
WAF_CHALLENGE_MARKERS = ("challenge-container", "gokuProps", "AwsWafIntegration")
PROGRAMME_READY_SELECTOR = "div.card.presentation, div.page-top"


def log(args: argparse.Namespace, message: str, *, warning: bool = False) -> None:
    if warning or not getattr(args, "quiet", False):
        print(message, file=sys.stderr)


def clean_text(value: Any | None) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def normalize_key(value: str) -> str:
    value = html.unescape(value or "").casefold()
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def stable_cache_name(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    slug = re.sub(r"[^A-Za-z0-9]+", "_", f"{parsed.netloc}{parsed.path}_{parsed.query}").strip("_")
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
    return f"{slug[:120]}_{digest}.html"


def urljoin(base_url: str, url: str) -> str:
    return urllib.parse.urljoin(base_url.rstrip("/") + "/", url)


def meeting_slug(args: argparse.Namespace) -> str:
    return clean_text(getattr(args, "meeting_slug", "") or f"esmo{args.year}").strip("/")


def meeting_name(args: argparse.Namespace) -> str:
    return clean_text(getattr(args, "meeting_name", "") or "ESMO Congress")


def record_prefix(args: argparse.Namespace) -> str:
    return clean_text(getattr(args, "record_prefix", "") or f"ESMO{args.year}")


def category_path(args: argparse.Namespace, category: str) -> str:
    override_attr = f"{category}_path"
    template = clean_text(getattr(args, override_attr, "") or DEFAULT_CATEGORY_PATHS[category])
    return template.format(year=args.year, meeting_slug=meeting_slug(args))


def is_waf_challenge(html_text: str) -> bool:
    return any(marker in html_text for marker in WAF_CHALLENGE_MARKERS)


def advertised_result_count(found_count: str) -> int | None:
    match = re.search(r"\bFound\s+([\d,]+)\s+Presentations?\b", clean_text(found_count), re.IGNORECASE)
    return int(match.group(1).replace(",", "")) if match else None


@dataclass
class Person:
    name: str
    affiliation: str = ""
    location: str = ""
    city: str = ""
    country: str = ""


@dataclass
class ParsedCard:
    card_id: str
    title: str = ""
    properties: dict[str, str] = field(default_factory=dict)
    property_links: dict[str, str] = field(default_factory=dict)
    authors: list[Person] = field(default_factory=list)
    speakers: list[Person] = field(default_factory=list)
    labels: list[dict[str, str]] = field(default_factory=list)
    abstract_section_headings: list[str] = field(default_factory=list)

    @property
    def has_abstract(self) -> bool:
        return bool(self.abstract_section_headings)


class CardListParser(HTMLParser):
    """Parse cslide list HTML into presentation cards and pagination links."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cards: list[ParsedCard] = []
        self.next_page: str = ""
        self.found_count: str = ""
        self._card: ParsedCard | None = None
        self._card_div_depth = 0
        self._capture: str | None = None
        self._capture_parts: list[str] = []
        self._current_property: str = ""
        self._property_parts: list[str] = []
        self._property_div_depth = 0
        self._property_href = ""
        self._person_parts: list[str] = []
        self._in_person = False
        self._persons_ul_depth = 0
        self._found_count_parts: list[str] = []
        self._in_page_top = False
        self._page_top_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {key.lower(): value or "" for key, value in attrs}
        classes = set(attr.get("class", "").split())

        if tag == "a" and "next-page-anchor" in classes:
            self.next_page = html.unescape(attr.get("href", ""))

        if tag == "div" and "page-top" in classes and self._card is None:
            self._in_page_top = True
            self._page_top_depth = 1
        elif self._in_page_top and tag == "div":
            self._page_top_depth += 1

        if self._in_page_top and tag == "h3":
            self._capture = "found_count"
            self._found_count_parts = []

        if tag == "div" and "card" in classes and "presentation" in classes:
            self._card = ParsedCard(card_id=clean_text(attr.get("data-id")))
            self._card_div_depth = 1
            return

        if self._card is None:
            return

        if tag == "div":
            self._card_div_depth += 1
            if self._property_div_depth:
                self._property_div_depth += 1
            elif "property" in classes:
                self._property_div_depth = 1
                self._property_parts = []
                self._property_href = ""

        if tag == "h4" and "card-title" in classes:
            self._capture = "title"
            self._capture_parts = []
        elif tag == "span" and "label" in classes:
            self._capture = "label"
            self._capture_parts = []
            self._pending_label = {
                "title": clean_text(attr.get("title")),
                "data_search": clean_text(attr.get("data-search")),
            }
        elif tag == "div" and "info" in classes:
            self._capture = "property_info"
            self._capture_parts = []
        elif tag == "ul" and "persons" in classes:
            self._persons_ul_depth = 1
        elif self._persons_ul_depth and tag == "ul":
            self._persons_ul_depth += 1
        elif tag == "li" and self._persons_ul_depth and self._current_property in {"Authors", "Speakers"}:
            self._in_person = True
            self._person_parts = []
        elif tag == "h4" and "section-title" in classes:
            self._capture = "abstract_heading"
            self._capture_parts = []

        if self._property_div_depth:
            if tag == "a" and not self._property_href:
                self._property_href = clean_text(attr.get("href"))

    def handle_endtag(self, tag: str) -> None:
        if self._capture in {"title", "label", "property_info", "abstract_heading", "found_count"} and (
            (self._capture == "title" and tag == "h4")
            or (self._capture == "label" and tag == "span")
            or (self._capture == "property_info" and tag == "div")
            or (self._capture == "abstract_heading" and tag == "h4")
            or (self._capture == "found_count" and tag == "h3")
        ):
            text = clean_text("".join(self._capture_parts))
            if self._capture == "title" and self._card:
                self._card.title = text
            elif self._capture == "label" and self._card:
                label = getattr(self, "_pending_label", {})
                self._card.labels.append({**label, "text": text})
            elif self._capture == "property_info":
                self._current_property = text
            elif self._capture == "abstract_heading" and self._card and text:
                self._card.abstract_section_headings.append(text)
            elif self._capture == "found_count":
                self.found_count = text
            self._capture = None
            self._capture_parts = []

        if self._in_person and tag == "li" and self._card:
            person = parse_person_text(clean_text("".join(self._person_parts)))
            if person.name:
                if self._current_property == "Authors":
                    self._card.authors.append(person)
                elif self._current_property == "Speakers":
                    self._card.speakers.append(person)
            self._in_person = False
            self._person_parts = []

        if self._persons_ul_depth and tag == "ul":
            self._persons_ul_depth -= 1

        if self._card and self._property_div_depth and tag == "div":
            self._property_div_depth -= 1
            if self._property_div_depth == 0 and self._current_property:
                value = clean_text("".join(self._property_parts))
                if value and self._current_property not in {"Authors", "Speakers"}:
                    self._card.properties[self._current_property] = value
                if self._property_href:
                    self._card.property_links[self._current_property] = self._property_href
                self._property_parts = []
                self._property_href = ""

        if self._card and tag == "div":
            self._card_div_depth -= 1
            if self._card_div_depth == 0:
                self.cards.append(self._card)
                self._card = None
                self._current_property = ""

        if self._in_page_top and tag == "div":
            self._page_top_depth -= 1
            if self._page_top_depth <= 0:
                self._in_page_top = False

    def handle_data(self, data: str) -> None:
        if self._capture:
            self._capture_parts.append(data)
        if self._property_div_depth:
            self._property_parts.append(data)
        if self._in_person:
            self._person_parts.append(data)


def parse_person_text(text: str) -> Person:
    match = re.match(r"^(.*?)\s*\((.*)\)\s*$", text)
    if match:
        location = clean_text(match.group(2))
        city, country = meeting_records.split_geographic_location(location)
        return Person(
            name=clean_text(match.group(1)),
            affiliation="",
            location=location,
            city=city,
            country=country,
        )
    return Person(name=clean_text(text))


def parse_cards(html_text: str) -> tuple[list[ParsedCard], str, str]:
    parser = CardListParser()
    parser.feed(html_text)
    return parser.cards, parser.next_page, parser.found_count


def parse_source_html(
    path: Path,
    category: str,
    year: str,
    base_url: str,
    *,
    record_prefix_value: str = "",
    meeting_name_value: str = "ESMO Congress",
) -> tuple[list[dict[str, Any]], str]:
    html_text = path.read_text(encoding="utf-8")
    source_url = f"{base_url.rstrip('/')}/local/{path.name}"
    cards, next_page, _found_count = parse_cards(html_text)
    return [
        card_to_record(
            card,
            category,
            year,
            source_url,
            base_url,
            record_prefix_value=record_prefix_value,
            meeting_name_value=meeting_name_value,
        )
        for card in cards
    ], next_page


def should_keep_record(record: dict[str, Any], args: argparse.Namespace) -> bool:
    return bool(getattr(args, "include_unnumbered", False) or record.get("abstract_number"))


def card_to_record(
    card: ParsedCard,
    category: str,
    year: str,
    page_url: str,
    base_url: str,
    *,
    record_prefix_value: str = "",
    meeting_name_value: str = "ESMO Congress",
) -> dict[str, Any]:
    prefix = clean_text(record_prefix_value or f"ESMO{year}")
    title = clean_title(card.title, card.properties.get("Presentation Number", ""))
    abstract_number = clean_text(card.properties.get("Presentation Number") or leading_presentation_number(card.title))
    session_name = clean_text(card.properties.get("Session Name"))
    session_url = urljoin(base_url, card.property_links.get("Session Name", "")) if card.property_links.get("Session Name") else ""
    labels_by_title: dict[str, list[str]] = {}
    for label in card.labels:
        labels_by_title.setdefault(label.get("title") or "Label", []).append(label.get("text", ""))
    authors = card.authors or card.speakers
    author_source = "authors" if card.authors else "speakers" if card.speakers else "none"
    author_role = "Author" if card.authors else "Speaker" if card.speakers else ""
    source_metadata = {
        "cslide_card_id": card.card_id,
        "category": category,
        "source_page_url": page_url,
        "sources_seen": [category],
        "presentation_number": abstract_number,
        "presentation_topic": "; ".join(labels_by_title.get("Presentation Topic", [])),
        "session_type": "; ".join(labels_by_title.get("Session Type", [])),
        "speakers": [person_to_author(person, 0, include_order=False) for person in card.speakers],
        "author_source": author_source,
        "has_abstract": card.has_abstract,
        "abstract_section_headings": card.abstract_section_headings,
    }
    source_metadata = {
        key: value
        for key, value in source_metadata.items()
        if value not in ("", [], {}, None) and not (key == "has_abstract" and value is False)
    }
    return {
        "schema_version": meeting_records.SCHEMA_VERSION,
        "source": "esmo",
        "record_id": f"{prefix}-{abstract_number or card.card_id}",
        "abstract_number": abstract_number,
        "title": title,
        "authors": [person_to_author(person, index + 1, role=author_role) for index, person in enumerate(authors)],
        "url": page_url,
        "meeting": {"name": clean_text(meeting_name_value or "ESMO Congress"), "year": str(year)},
        "session": {
            key: value
            for key, value in {
                "name": session_name,
                "url": session_url,
                "room": clean_text(card.properties.get("Room")),
                "date": clean_text(card.properties.get("Date")),
                "time": clean_text(card.properties.get("Time")),
                "lecture_time": clean_text(card.properties.get("Lecture Time")),
                "type": source_metadata.get("session_type", ""),
            }.items()
            if value
        },
        "abstract": {
            key: value
            for key, value in {
                "number": abstract_number,
                "has_abstract": card.has_abstract,
                "section_headings": card.abstract_section_headings,
            }.items()
            if value not in ("", [], {}, None) and not (key == "has_abstract" and value is False)
        },
        "source_metadata": source_metadata,
    }


def person_to_author(person: Person, order: int, *, role: str = "", include_order: bool = True) -> dict[str, Any]:
    values: dict[str, Any] = {
        "name": person.name,
        "affiliation": person.affiliation,
        "location": person.location,
        "city": person.city,
        "country": person.country,
        "role": role,
    }
    if include_order:
        values["order"] = order
    return values


def leading_presentation_number(title: str) -> str:
    match = re.match(r"^\s*([A-Z]{0,4}\d+[A-Z]*|LBA\d+[A-Z]*|[A-Z]{1,4}\d+)\s*-\s+", clean_text(title))
    return match.group(1) if match else ""


def clean_title(title: str, abstract_number: str = "") -> str:
    title = clean_text(title)
    number = re.escape(abstract_number or leading_presentation_number(title))
    if number:
        title = re.sub(rf"^\s*{number}\s*-\s*", "", title)
    return clean_text(title)


ROBOTS_PRODUCT_TOKEN = "MeetingRecordCollector"
ROBOTS_MAX_AGE = 24 * 60 * 60
ROBOTS_MAX_BYTES = 512 * 1024


class RobotsPolicyError(RuntimeError):
    """Remote access was denied or its robots policy could not be established."""


def robots_path(value: str, *, pattern: bool = False) -> str:
    """Normalize UTF-8/percent escapes without decoding reserved URI octets."""
    def escape(match: re.Match[str]) -> str:
        char = chr(int(match.group(1), 16))
        return char if char.isascii() and (char.isalnum() or char in "-._~") else "%" + match.group(1).upper()

    value = re.sub(r"%([0-9a-fA-F]{2})", escape, value)
    return urllib.parse.quote(value, safe="/!&'()+,;=:@?%-._~" + ("*$" if pattern else ""))


class RobotsPolicy(urllib.robotparser.RobotFileParser):
    """Reuse stdlib group parsing, correcting RFC 9309 matching semantics.

    The stdlib matcher selects the first rule/group, and identifies our old
    browser-like header as Mozilla. Keep group parsing but merge product-token
    groups and use longest patterns, Allow ties, wildcards and end anchors.
    """

    def _add_entry(self, entry: Any) -> None:
        self.entries.append(entry)

    def parse(self, lines: list[str]) -> None:
        prepared = []
        invalid = False
        agents = 0
        rules = 0
        for raw in lines:
            line = raw.lstrip("\ufeff").split("#", 1)[0].strip()
            if not line:
                continue
            key, sep, value = line.partition(":")
            key, value = key.strip().lower(), value.strip()
            if not sep:
                invalid = True
                continue
            if key == "user-agent":
                if not re.fullmatch(r"[A-Za-z_-]+|\*", value):
                    invalid = True
                    continue
                agents += 1
            elif key in {"allow", "disallow"}:
                if value and not value.startswith(("/", "*")):
                    invalid = True
                    continue
                rules += 1
                # Protect original escapes and URI punctuation from stdlib's
                # unquote/urlparse/quote sequence; decode twice in can_fetch.
                value = urllib.parse.quote(urllib.parse.quote(value, safe=""), safe="")
            prepared.append(f"{key}: {value}")
        if invalid and (not agents or not rules):
            raise ValueError("robots.txt has no usable policy among malformed lines")
        # Blank lines do not end RFC groups; retain a final rule-free group.
        super().parse(prepared + ["Allow:"])

    def can_fetch(self, useragent: str, url: str) -> bool:
        if self.disallow_all:
            return False
        if self.allow_all:
            return True
        if not self.last_checked:
            return False
        parts = urllib.parse.urlsplit(url)
        path = robots_path((parts.path or "/") + ("?" + parts.query if parts.query else ""))
        if parts.path == "/robots.txt":
            return True
        groups = [entry for entry in self.entries if any(agent.casefold() == useragent.casefold() for agent in entry.useragents)]
        if not groups:
            groups = [entry for entry in self.entries if "*" in entry.useragents]
        matches = []
        for entry in groups:
            for rule in entry.rulelines:
                raw = urllib.parse.unquote(urllib.parse.unquote(rule.path))
                if not raw:
                    continue
                pattern = robots_path(raw, pattern=True)
                anchored = pattern.endswith("$")
                pattern = pattern[:-1] if anchored else pattern
                expression = "^" + ".*".join(re.escape(part) for part in pattern.split("*"))
                if anchored:
                    expression += "$"
                if re.search(expression, path):
                    specificity = len(urllib.parse.unquote_to_bytes(pattern.replace("*", "")))
                    matches.append((specificity, rule.allowance))
        return max(matches)[1] if matches else True


class Fetcher:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.cache_dir = Path(args.cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.user_agent = args.user_agent
        if ROBOTS_PRODUCT_TOKEN.casefold() not in self.user_agent.casefold():
            self.user_agent += f" {ROBOTS_PRODUCT_TOKEN}/0.1"
        self._robots_policies: dict[str, tuple[float, RobotsPolicy | RobotsPolicyError]] = {}
        if not args.respect_robots:
            log(args, "WARNING: --ignore-robots explicitly disables robots enforcement for this run. "
                "Use only with independently established authorization; this option grants none.", warning=True)
        self._playwright: Any | None = None
        self._browser: Any | None = None
        self._context: Any | None = None

    def __enter__(self) -> Fetcher:
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()

    def close(self) -> None:
        if self._context is not None:
            self._context.close()
            self._context = None
        if self._browser is not None:
            self._browser.close()
            self._browser = None
        if self._playwright is not None:
            self._playwright.stop()
            self._playwright = None

    def _load_robots(self, origin: str) -> RobotsPolicy:
        robots_url = origin + "/robots.txt"
        parser = RobotsPolicy(robots_url)
        try:
            # Bound redirect chains while following at least five hops.
            redirects = urllib.request.HTTPRedirectHandler()
            redirects.max_redirections = 5
            redirects.max_repeats = 5
            opener = urllib.request.build_opener(redirects)
            with opener.open(
                urllib.request.Request(robots_url, headers={"User-Agent": self.user_agent}), timeout=20,
            ) as response:
                content = response.read(ROBOTS_MAX_BYTES + 1)
            if len(content) > ROBOTS_MAX_BYTES:
                raise ValueError("robots.txt exceeds the 512 KiB processing limit")
            text = content.decode("utf-8-sig", "replace")
            if re.search(r"<(?:!doctype|html|head|body)\b", text, re.IGNORECASE) or is_waf_challenge(text):
                raise ValueError("robots.txt returned HTML or a challenge rather than a robots policy")
            parser.parse(text.splitlines())
            log(self.args, f"Loaded robots.txt from {robots_url}")
            return parser
        except urllib.error.HTTPError as exc:
            if exc.code in {404, 410}:
                parser.allow_all = True
                log(self.args, f"No robots.txt at {robots_url} (HTTP {exc.code}); no directives available")
                return parser
            raise RobotsPolicyError(f"Cannot establish robots.txt policy at {robots_url}: HTTP {exc.code}; collection deferred") from exc
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise RobotsPolicyError(f"Cannot establish robots.txt policy at {robots_url}: {exc}; collection deferred") from exc

    def _check_robots(self, url: str) -> None:
        if not self.args.respect_robots:
            return
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise RobotsPolicyError(f"Cannot check robots.txt for unsupported URL: {url}")
        origin = f"{parts.scheme.lower()}://{parts.netloc.lower()}"
        cached = self._robots_policies.get(origin)
        if cached is None or time.monotonic() - cached[0] >= ROBOTS_MAX_AGE:
            try:
                policy = self._load_robots(origin)
            except RobotsPolicyError as exc:
                policy = exc
            self._robots_policies[origin] = (time.monotonic(), policy)
        policy = self._robots_policies[origin][1]
        if isinstance(policy, RobotsPolicyError):
            raise RobotsPolicyError(f"Prevented request to {url}: {policy}") from policy
        if not policy.can_fetch(ROBOTS_PRODUCT_TOKEN, url):
            raise RobotsPolicyError(f"robots.txt disallows fetching {url} for product token {ROBOTS_PRODUCT_TOKEN!r}")

    def fetch(self, url: str) -> str:
        cache_path = self.cache_dir / stable_cache_name(url)
        if cache_path.exists() and not self.args.refresh_cache:
            cached = cache_path.read_text(encoding="utf-8")
            if not is_waf_challenge(cached):
                log(self.args, f"Cache hit: {url}")
                return cached
            log(self.args, f"Ignoring cached AWS WAF challenge: {url}", warning=True)
        self._check_robots(url)
        log(self.args, f"Fetching: {url}")
        if self.args.delay > 0 or self.args.jitter > 0:
            time.sleep(self.args.delay + random.uniform(0.0, max(self.args.jitter, 0.0)))
        body = self._fetch_browser_html(url)
        if is_waf_challenge(body):
            raise RuntimeError(f"AWS WAF challenge remained unresolved for {url}")
        cache_path.write_text(body, encoding="utf-8")
        return body

    def _fetch_browser_html(self, url: str) -> str:
        for _hop in range(11):
            self._check_robots(url)
            if self._context is None:
                return self._bootstrap_browser(url)
            # APIRequestContext requests bypass browser routes. Inspect every
            # redirect target ourselves before allowing another HTTP request.
            response = self._context.request.get(url, timeout=self.args.browser_timeout_ms, max_redirects=0)
            if response.status in {301, 302, 303, 307, 308}:
                location = response.headers.get("location")
                if not location:
                    raise RuntimeError(f"HTTP redirect without Location while fetching {url}")
                url = urllib.parse.urljoin(url, location)
                continue
            body = response.text()
            if is_waf_challenge(body) or response.status == 202:
                log(self.args, f"Refreshing expired AWS WAF session: {url}", warning=True)
                self.close()
                return self._bootstrap_browser(url)
            if response.status >= 400:
                raise RuntimeError(f"HTTP {response.status} while fetching {url}")
            return body
        raise RuntimeError(f"Too many collection redirects while fetching {url}")

    def _route_browser_request(self, route: Any, blocked: list[RuntimeError]) -> None:
        # Chromium does not route redirected requests again. Fetch with automatic
        # redirects disabled, check every hop, then fulfill with the final response.
        url = route.request.url
        method = route.request.method
        try:
            for _hop in range(11):
                self._check_robots(url)
                options: dict[str, Any] = {"url": url, "max_redirects": 0, "timeout": self.args.browser_timeout_ms}
                if method != route.request.method:
                    options.update(method=method, post_data="")
                response = route.fetch(**options)
                if response.status not in {301, 302, 303, 307, 308}:
                    route.fulfill(response=response)
                    return
                location = response.headers.get("location")
                if not location:
                    raise RuntimeError(f"HTTP redirect without Location while fetching {url}")
                if response.status == 303 or (response.status in {301, 302} and method == "POST"):
                    method = "GET"
                url = urllib.parse.urljoin(url, location)
            raise RuntimeError(f"Too many browser redirects while fetching {url}")
        except Exception as exc:
            error = exc if isinstance(exc, RuntimeError) else RuntimeError(f"Browser request failed at {url}: {exc}")
            blocked.append(error)
            log(self.args, str(error), warning=True)
            route.abort("blockedbyclient")

    def _bootstrap_browser(self, url: str) -> str:
        self._check_robots(url)
        blocked: list[RuntimeError] = []

        try:
            from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError("Playwright is required. Install with: .venv/bin/pip install -r requirements.txt") from exc

        log(self.args, f"Starting browser session for AWS WAF: {url}")
        try:
            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(headless=not self.args.headed)
            self._context = self._browser.new_context(user_agent=self.user_agent, service_workers="block")
            self._context.route("**/*", lambda route: self._route_browser_request(route, blocked))
            page = self._context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=self.args.browser_timeout_ms)
            page.locator(PROGRAMME_READY_SELECTOR).first.wait_for(
                state="attached",
                timeout=self.args.browser_timeout_ms,
            )
            body = page.content()
            page.close()
            if blocked:
                raise blocked[0]
        except PlaywrightTimeoutError as exc:
            self.close()
            if blocked:
                raise blocked[0] from exc
            raise RuntimeError(f"Timed out waiting for cslide programme results at {url}") from exc
        except Exception:
            self.close()
            if blocked:
                raise blocked[0]
            raise
        if is_waf_challenge(body):
            self.close()
        return body


def collect_category(args: argparse.Namespace, fetcher: Fetcher, category: str) -> list[dict[str, Any]]:
    page_url = urljoin(args.base_url, category_path(args, category))
    records: list[dict[str, Any]] = []
    skipped_unnumbered = 0
    page = 1
    fetched_card_count = 0
    expected_card_count: int | None = None
    seen_urls: set[str] = set()
    log(args, f"Starting {meeting_name(args)} {args.year} {category}")
    while page_url:
        if page_url in seen_urls:
            raise RuntimeError(f"Pagination loop detected at {page_url}")
        seen_urls.add(page_url)
        html_text = fetcher.fetch(page_url)
        cards, next_page, found_count = parse_cards(html_text)
        if page == 1:
            expected_card_count = advertised_result_count(found_count)
        fetched_card_count += len(cards)
        log(args, f"{category}: page {page}, cards={len(cards)}{f', {found_count}' if found_count else ''}")
        if not cards:
            raise RuntimeError(f"No presentation cards found for {category} on page {page} at {page_url}")
        for card in cards:
            record = card_to_record(
                card,
                category,
                str(args.year),
                page_url,
                args.base_url,
                record_prefix_value=record_prefix(args),
                meeting_name_value=meeting_name(args),
            )
            if not should_keep_record(record, args):
                skipped_unnumbered += 1
                continue
            records.append(record)
            if args.limit and len(records) >= args.limit:
                log(args, f"{category}: reached limit {args.limit}")
                if skipped_unnumbered:
                    log(args, f"{category}: skipped {skipped_unnumbered} unnumbered records")
                return records
        page_url = urljoin(args.base_url, next_page) if next_page else ""
        page += 1
    if expected_card_count is not None and fetched_card_count != expected_card_count:
        raise RuntimeError(
            f"Incomplete {category} collection: fetched {fetched_card_count} of "
            f"{expected_card_count} advertised cards"
        )
    log(args, f"Finished {category}: {len(records)} raw records")
    if skipped_unnumbered:
        log(args, f"{category}: skipped {skipped_unnumbered} unnumbered records")
    return records


def dedupe_records(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    deduped: dict[tuple[str, str], dict[str, Any]] = {}
    duplicate_count = 0
    for record in records:
        key = dedupe_key(record)
        existing = deduped.get(key)
        if not existing:
            deduped[key] = record
            continue
        duplicate_count += 1
        chosen, other = choose_richer(existing, record)
        merge_sources(chosen, other)
        deduped[key] = chosen
    return list(deduped.values()), duplicate_count


def dedupe_key(record: dict[str, Any]) -> tuple[str, str]:
    number = normalize_key(record.get("abstract_number", ""))
    if number:
        return ("number", number)
    authors = record.get("authors") or []
    first_author = normalize_key(authors[0].get("name", "")) if authors else ""
    year = normalize_key((record.get("meeting") or {}).get("year", ""))
    return ("fallback", "|".join([normalize_key(record.get("title", "")), first_author, year]))


def choose_richer(left: dict[str, Any], right: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    def score(record: dict[str, Any]) -> tuple[int, int, int]:
        metadata = record.get("source_metadata") or {}
        return (
            1 if record.get("abstract_number") else 0,
            1 if metadata.get("has_abstract") else 0,
            len(record.get("authors") or []),
        )

    return (right, left) if score(right) > score(left) else (left, right)


def merge_sources(target: dict[str, Any], other: dict[str, Any]) -> None:
    target_meta = target.setdefault("source_metadata", {})
    other_meta = other.get("source_metadata") or {}
    sources = list(target_meta.get("sources_seen") or [])
    for source in other_meta.get("sources_seen") or []:
        if source not in sources:
            sources.append(source)
    target_meta["sources_seen"] = sources
    if not target.get("abstract_number") and other.get("abstract_number"):
        target["abstract_number"] = other["abstract_number"]
        target.setdefault("abstract", {})["number"] = other["abstract_number"]


def write_jsonl(records: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            meeting_records.require_valid_json_record(record)
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True))
            handle.write("\n")


def collect(args: argparse.Namespace) -> int:
    categories = list(DEFAULT_CATEGORY_PATHS) if args.category == "all" else [args.category]
    if args.source_html:
        if len(categories) != 1:
            raise RuntimeError("--source-html requires one concrete category")
        records, _next_page = parse_source_html(
            args.source_html,
            categories[0],
            str(args.year),
            args.base_url,
            record_prefix_value=record_prefix(args),
            meeting_name_value=meeting_name(args),
        )
        skipped_unnumbered = len([record for record in records if not should_keep_record(record, args)])
        records = [record for record in records if should_keep_record(record, args)]
        if args.limit:
            records = records[: args.limit]
        log(args, f"Parsed {len(records)} records from {args.source_html}")
        if skipped_unnumbered:
            log(args, f"Skipped {skipped_unnumbered} unnumbered records")
    else:
        records = []
        with Fetcher(args) as fetcher:
            for category in categories:
                records.extend(collect_category(args, fetcher, category))
    deduped, duplicate_count = dedupe_records(records)
    deduped.sort(key=lambda record: (normalize_key(record.get("abstract_number", "")), normalize_key(record.get("title", ""))))
    write_jsonl(deduped, args.out)
    log(args, f"Raw records: {len(records)}")
    log(args, f"Duplicates removed: {duplicate_count}")
    log(args, f"Wrote {len(deduped)} records to {args.out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", default="2025", help="ESMO Congress year")
    parser.add_argument("--out", type=Path, required=True, help="Output meeting_record.v1 JSONL path")
    parser.add_argument("--category", choices=["presentations", "posters", "eposters", "all"], default="all")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--meeting-slug", help="cslide meeting slug after the host, default esmo{year}")
    parser.add_argument("--meeting-name", default="ESMO Congress", help="Meeting name written to normalized records")
    parser.add_argument("--record-prefix", help="Record ID prefix, default ESMO{year}")
    parser.add_argument("--presentations-path", help="Override cslide presentations path")
    parser.add_argument("--posters-path", help="Override cslide posters path")
    parser.add_argument("--eposters-path", help="Override cslide ePosters path")
    parser.add_argument("--cache-dir", type=Path, default=Path("data/esmo_cache"))
    parser.add_argument("--refresh-cache", action="store_true")
    parser.add_argument("--delay", type=float, default=DEFAULT_DELAY, help="Seconds between uncached requests")
    parser.add_argument("--jitter", type=float, default=DEFAULT_JITTER, help="Additional random seconds between uncached requests")
    parser.add_argument("--limit", type=int, default=0, help="Maximum records per category")
    parser.add_argument("--include-unnumbered", action="store_true", help="Include session/programme records without abstract numbers")
    parser.add_argument("--source-html", type=Path, help="Parse a saved HTML page instead of fetching live pages")
    parser.add_argument("--quiet", action="store_true", help="Suppress progress messages except warnings/errors")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    parser.add_argument("--headed", action="store_true", help="Show Chromium while establishing the cslide session")
    parser.add_argument("--browser-timeout-ms", type=int, default=60_000, help="Browser/request timeout in milliseconds")
    robots = parser.add_mutually_exclusive_group()
    robots.add_argument("--respect-robots", dest="respect_robots", action="store_true", help="Respect robots.txt directives (default)")
    robots.add_argument("--ignore-robots", dest="respect_robots", action="store_false", help="Explicitly override robots checks only with independently established authorization; emits a warning")
    parser.set_defaults(respect_robots=True)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return collect(args)
    except Exception as exc:
        parser.exit(1, f"error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
