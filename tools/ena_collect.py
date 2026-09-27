#!/usr/bin/env python3
"""Collect ENA cmSearchableProgramme abstracts into meeting_record.v1 JSONL."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import html
import http.cookiejar
import json
import os
import random
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import meeting_records


DEFAULT_BASE_URL = "https://cm.eortc.org"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 MeetingRecordCollector/0.1"
)
ABSTRACT_FUNCTIONS = {"poster", "poster spotlight", "oral speaker"}
FILTER_MODEL = {
    "filterbySessionTypeIds": [],
    "filterbyTrackIds": [],
    "filterbyFunctionTypeIds": [],
    "filterbyKeywordsIds": [],
    "searchWordsInSubject": "",
    "searchContactOrAuthorName": "",
    "searchWordsInAbstractTitleOrText": "",
    "searchCatalogOrPresentationNumber": "",
    "searchOtherKeywords": "",
    "isMyItineraryEnabled": False,
    "isMyFavouritesEnabled": False,
}


def log(args: argparse.Namespace, message: str, *, warning: bool = False) -> None:
    if warning or not getattr(args, "quiet", False):
        print(message, file=sys.stderr)


def clean_text(value: Any | None) -> str:
    parser = TextExtractor()
    parser.feed(str(value or ""))
    parser.close()
    text = html.unescape("".join(parser.parts))
    return re.sub(r"\s+", " ", text).strip()


def compact_dict(values: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value not in (None, "", [], {})}


def absolute_url(base_url: str, value: str) -> str:
    return urllib.parse.urljoin(base_url.rstrip("/") + "/", html.unescape(value))


def stable_cache_name(method: str, url: str, payload: Any | None = None) -> str:
    encoded = json.dumps(
        {"method": method, "url": url, "payload": payload},
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()[:16]
    parsed = urllib.parse.urlsplit(url)
    slug = re.sub(r"[^A-Za-z0-9]+", "_", f"{method}_{parsed.path}_{parsed.query}").strip("_")
    return f"{slug[:100]}_{digest}.json"


def meeting_slug(args: argparse.Namespace) -> str:
    return clean_text(getattr(args, "meeting_slug", "") or f"ena{args.year}").strip("/")


def record_prefix(args: argparse.Namespace) -> str:
    return clean_text(getattr(args, "record_prefix", "") or f"ENA{args.year}")


def cache_dir(args: argparse.Namespace) -> Path:
    value = getattr(args, "cache_dir", None)
    return Path(value) if value else Path("data/raw/ena") / str(args.year)


class TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"br", "p", "div", "li"}:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"p", "div", "li"}:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


@dataclass
class ParsedForm:
    form_id: str
    fields: list[tuple[str, str]] = field(default_factory=list)


class FormParser(HTMLParser):
    """Collect successful form controls needed by the anonymous bootstrap."""

    def __init__(self, target_id: str) -> None:
        super().__init__(convert_charrefs=True)
        self.target_id = target_id
        self.form: ParsedForm | None = None
        self._inside = False
        self._select_name = ""
        self._select_value: str | None = None
        self._select_first: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {key.lower(): value or "" for key, value in attrs}
        if tag == "form" and attr.get("id") == self.target_id:
            self._inside = True
            self.form = ParsedForm(self.target_id)
            return
        if not self._inside or self.form is None:
            return
        if tag == "input":
            input_type = attr.get("type", "text").casefold()
            if not attr.get("name") or "disabled" in attr or input_type in {"button", "submit", "reset", "file"}:
                return
            if input_type in {"checkbox", "radio"} and "checked" not in attr:
                return
            self.form.fields.append((attr["name"], attr.get("value", "on" if input_type in {"checkbox", "radio"} else "")))
        elif tag == "select" and attr.get("name") and "disabled" not in attr:
            self._select_name = attr["name"]
            self._select_value = None
            self._select_first = None
        elif tag == "option" and self._select_name and "disabled" not in attr:
            value = attr.get("value", "")
            if self._select_first is None:
                self._select_first = value
            if "selected" in attr:
                self._select_value = value

    def handle_endtag(self, tag: str) -> None:
        if tag == "select" and self._select_name and self.form is not None:
            self.form.fields.append((self._select_name, self._select_value if self._select_value is not None else self._select_first or ""))
            self._select_name = ""
            self._select_value = None
            self._select_first = None
        elif tag == "form" and self._inside:
            self._inside = False


def parse_form(html_text: str, form_id: str) -> ParsedForm:
    parser = FormParser(form_id)
    parser.feed(html_text)
    parser.close()
    if parser.form is None:
        raise RuntimeError(f"ENA bootstrap did not contain form {form_id!r}")
    return parser.form


def discover_programme_url(config_html: str, base_url: str) -> str:
    match = re.search(r"var\s+url\s*=\s*[\"']([^\"']+/programme/personid/anonymous/[^\"']+)[\"']", config_html, re.I)
    if not match:
        raise RuntimeError("Could not discover ENA anonymous programme endpoint")
    return absolute_url(base_url, match.group(1))


def discover_main_view_url(programme_html: str, base_url: str) -> str:
    matches = re.findall(r"[\"']([^\"']*/CM_W3_SearchableProgram/CreateMainView/[^\"']+)[\"']", programme_html, re.I)
    if not matches:
        raise RuntimeError("Could not discover ENA CreateMainView endpoint")
    return absolute_url(base_url, matches[-1])


def extract_bearer_token(main_view_html: str) -> str:
    jwt = re.search(r"\b(eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b", main_view_html)
    if jwt:
        return jwt.group(1)
    patterns = (
        r"cmspgIsAjaxSetup\.token\s*=\s*[\"']([^\"']+)",
        r"cmspgIsAjaxSetup\s*=\s*\{\s*token\s*:\s*[\"']([^\"']+)",
    )
    for pattern in patterns:
        match = re.search(pattern, main_view_html, re.I)
        if match:
            return match.group(1)
    raise RuntimeError("Could not extract ENA API bearer token from anonymous main view")


def is_abstract_presentation(presentation: dict[str, Any]) -> bool:
    return not bool(presentation.get("isInvited")) and clean_text(presentation.get("function")).casefold() in ABSTRACT_FUNCTIONS


def is_embargo_placeholder(value: Any | None) -> bool:
    text = clean_text(value).casefold()
    return not text or "abstract will be available" in text or "abstract is embargoed" in text


def normalized_country(value: Any | None) -> str:
    raw = clean_text(value)
    return meeting_records.country_from_location_part(raw) or raw


def author_record(name: str, affiliation: str, country: str, order: int, role: str) -> dict[str, Any]:
    country = normalized_country(country)
    return {
        "name": clean_text(name),
        "affiliation": clean_text(affiliation),
        "location": country,
        "city": "",
        "country": country,
        "order": order,
        "role": clean_text(role),
    }


def value_from(raw: dict[str, Any], *names: str) -> Any:
    folded = {str(key).casefold(): value for key, value in raw.items()}
    for name in names:
        if name.casefold() in folded and folded[name.casefold()] not in (None, ""):
            return folded[name.casefold()]
    return ""


def normalize_authors(presentation: dict[str, Any]) -> list[dict[str, Any]]:
    first_name = clean_text(presentation.get("personFirstName"))
    last_name = clean_text(presentation.get("personLastName"))
    presenter_name = clean_text(" ".join(piece for piece in (first_name, last_name) if piece))
    authors: list[dict[str, Any]] = []
    if presenter_name:
        authors.append(
            author_record(
                presenter_name,
                clean_text(presentation.get("institute")),
                clean_text(presentation.get("personCountry")),
                1,
                clean_text(presentation.get("function")) or "Presenter",
            )
        )
    seen = {author["name"].casefold() for author in authors}
    coauthors = presentation.get("coAuthors") if isinstance(presentation.get("coAuthors"), list) else []
    for raw in coauthors:
        if isinstance(raw, str):
            name = clean_text(raw)
            affiliation = country = ""
        elif isinstance(raw, dict):
            name = clean_text(value_from(raw, "name", "fullName", "displayName"))
            if not name:
                given = clean_text(value_from(raw, "personFirstName", "firstName", "firstname", "givenName"))
                family = clean_text(value_from(raw, "personLastName", "lastName", "lastname", "surname", "familyName"))
                name = clean_text(" ".join(piece for piece in (given, family) if piece))
            affiliation = clean_text(value_from(raw, "institute", "institution", "affiliation", "organisation", "organization"))
            country = clean_text(value_from(raw, "personCountry", "country", "countryName"))
        else:
            continue
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        authors.append(author_record(name, affiliation, country, len(authors) + 1, "Author"))
    return authors


def keyword_values(value: Any) -> list[str]:
    values: list[str] = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, dict):
            text = clean_text(value_from(item, "description", "name", "text", "value"))
        else:
            text = clean_text(item)
        if text and text not in values:
            values.append(text)
    return values


def presentation_to_record(
    presentation: dict[str, Any],
    session: dict[str, Any],
    *,
    year: str,
    meeting_name: str,
    slug: str,
    prefix: str,
    base_url: str,
) -> dict[str, Any]:
    presentation_id = clean_text(presentation.get("@id"))
    session_source_id = clean_text(session.get("@id"))
    session_id = re.sub(r"^session_", "", session_source_id)
    abstract_number = clean_text(presentation.get("presentationNumber") or presentation.get("catalogNumber"))
    abstract_html = str(presentation.get("abstractText") or "")
    abstract_text = "" if is_embargo_placeholder(abstract_html) else clean_text(abstract_html)
    keywords = keyword_values(presentation.get("abstractKeywords"))
    programme_url = f"{base_url.rstrip('/')}/cmportal/searchable/{slug}/config/#!sessiondetails/{session_id}"
    source_metadata = compact_dict(
        {
            "platform": "cmSearchableProgramme",
            "meeting_slug": slug,
            "presentation_id": presentation_id,
            "person_id": clean_text(presentation.get("personId")),
            "session_source_id": session_source_id,
            "catalog_number": clean_text(presentation.get("catalogNumber")),
            "presentation_number": clean_text(presentation.get("presentationNumber")),
            "function": clean_text(presentation.get("function")),
            "presentation_type": clean_text(presentation.get("function")),
            "poster_board_number": clean_text(presentation.get("presentationNumber")),
            "selected_for": clean_text(presentation.get("selectedFor")),
            "is_invited": bool(presentation.get("isInvited")),
            "is_presentation_received": presentation.get("isPresentationReceived"),
            "study_group": clean_text(presentation.get("studyGroup")),
            "has_documents": bool(presentation.get("hasDocuments")),
            "raw_coauthors": presentation.get("coAuthors") if isinstance(presentation.get("coAuthors"), list) else [],
            "abstract_html": abstract_html if abstract_text else "",
        }
    )
    return {
        "schema_version": meeting_records.SCHEMA_VERSION,
        "source": "ena",
        "record_id": f"{prefix}-{presentation_id}",
        "abstract_number": abstract_number,
        "title": clean_text(presentation.get("subject")),
        "authors": normalize_authors(presentation),
        "url": programme_url,
        "doi": "",
        "journal_citation": "",
        "meeting": {"name": clean_text(meeting_name), "year": clean_text(year), "slug": slug},
        "session": compact_dict(
            {
                "id": session_id,
                "code": clean_text(session.get("code")),
                "name": clean_text(session.get("description")),
                "type": clean_text(session.get("sessionTypeDescription")),
                "start": clean_text(session.get("start")),
                "end": clean_text(session.get("end")),
                "location": clean_text(session.get("roomName")),
                "is_poster_session": session.get("isPosterSession"),
            }
        ),
        "abstract": compact_dict(
            {
                "number": abstract_number,
                "text": abstract_text,
                "type": clean_text(presentation.get("function")),
                "keywords": keywords,
            }
        ),
        "source_metadata": source_metadata,
    }


@dataclass
class ENAClient:
    cache_dir: Path
    meeting_slug: str
    base_url: str = DEFAULT_BASE_URL
    user_agent: str = DEFAULT_USER_AGENT
    delay: float = 1.0
    jitter: float = 0.5
    refresh_cache: bool = False
    retries: int = 3
    retry_backoff: float = 5.0
    quiet: bool = False
    opener: Any = field(init=False, repr=False)
    bearer_token: str = field(default="", init=False)
    referer: str = field(default="", init=False)

    def __post_init__(self) -> None:
        self.reset_session()

    def reset_session(self) -> None:
        cookie_jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))
        self.bearer_token = ""
        self.referer = f"{self.base_url.rstrip('/')}/cmportal/searchable/{self.meeting_slug}/config/"

    def _read(self, request: urllib.request.Request) -> tuple[bytes, Any]:
        with self.opener.open(request, timeout=60) as response:
            raw = response.read()
            if "gzip" in (response.headers.get("Content-Encoding", "") or "").casefold() or raw.startswith(b"\x1f\x8b"):
                raw = gzip.decompress(raw)
            replacement = response.headers.get("covr-cmhost-set-authorization")
            if replacement:
                self.bearer_token = replacement
            return raw, response.headers

    def _request_text(
        self,
        url: str,
        *,
        method: str = "GET",
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> str:
        request_headers = {
            "User-Agent": self.user_agent,
            "Accept": "*/*",
            "Accept-Encoding": "identity",
            **(headers or {}),
        }
        request = urllib.request.Request(url, data=data, headers=request_headers, method=method)
        raw, response_headers = self._read(request)
        charset = response_headers.get_content_charset() if hasattr(response_headers, "get_content_charset") else None
        return raw.decode(charset or "utf-8", "replace")

    def bootstrap(self) -> None:
        self.reset_session()
        config_html = self._request_text(self.referer)
        programme_url = discover_programme_url(config_html, self.base_url)
        programme_html = self._request_text(programme_url, headers={"Referer": self.referer})
        form = parse_form(programme_html, "CM_W3_Host_RegistrationID")
        main_view_url = discover_main_view_url(programme_html, self.base_url)
        body = urllib.parse.urlencode(form.fields).encode("utf-8")
        main_view_html = self._request_text(
            main_view_url,
            method="POST",
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "Origin": self.base_url.rstrip("/"),
                "Referer": self.referer,
                "X-Requested-With": "XMLHttpRequest",
            },
        )
        self.bearer_token = extract_bearer_token(main_view_html)

    def _api_headers(self, *, content_type: str = "") -> dict[str, str]:
        if not self.bearer_token:
            self.bootstrap()
        headers = {
            "Authorization": f"Bearer {self.bearer_token}",
            "covr-cmhost-customer": self.meeting_slug,
            "covr-cmhost-function": "normal",
            "Origin": self.base_url.rstrip("/"),
            "Referer": self.referer,
            "X-Requested-With": "XMLHttpRequest",
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def request_json(self, method: str, path: str, payload: Any | None = None) -> Any:
        url = absolute_url(self.base_url, path)
        cache_path = self.cache_dir / stable_cache_name(method, url, payload)
        if cache_path.exists() and not self.refresh_cache:
            return json.loads(cache_path.read_text(encoding="utf-8"))

        last_error: Exception | None = None
        rebootstrap_available = True
        attempt = 1
        while attempt <= self.retries:
            if self.delay > 0 or self.jitter > 0:
                time.sleep(max(self.delay, 0.0) + random.uniform(0.0, max(self.jitter, 0.0)))
            encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8") if payload is not None else None
            try:
                text = self._request_text(
                    url,
                    method=method,
                    data=encoded,
                    headers=self._api_headers(content_type="application/json; charset=UTF-8" if encoded is not None else ""),
                )
                result = json.loads(text)
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
                return result
            except urllib.error.HTTPError as exc:
                if exc.code == 401 and rebootstrap_available:
                    rebootstrap_available = False
                    self.bootstrap()
                    continue
                last_error = RuntimeError(f"HTTP {exc.code} while fetching {url}: {exc.reason}")
                if exc.code < 500 and exc.code != 429:
                    break
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, RuntimeError) as exc:
                last_error = exc
            if attempt < self.retries:
                time.sleep(max(self.retry_backoff, 0.0) * attempt)
            attempt += 1
        raise RuntimeError(f"Failed to fetch ENA API endpoint {url}: {last_error}")

    def sessions(self) -> dict[str, Any]:
        path = (
            "/cmsearchableprogramme/conferencemanager/CM_W3_SearchableProgram/api/"
            f"persionid/anonymous/type/normal/getfilteredsessions/conference/{self.meeting_slug}"
        )
        payload = {"model": json.dumps(FILTER_MODEL, separators=(",", ":")), "key": "NORMAL"}
        result = self.request_json("POST", path, payload)
        if not isinstance(result, dict) or not isinstance(result.get("sessions"), list):
            raise RuntimeError("ENA filtered sessions response did not contain a sessions list")
        return result

    def session_detail(self, session_id: str) -> dict[str, Any]:
        source_id = re.sub(r"^session_", "", clean_text(session_id))
        path = (
            "/cmsearchableprogramme/conferencemanager/CM_W3_SearchableProgram/api/"
            f"persionid/anonymous/type/normal/getsessiondetails/conference/{self.meeting_slug}/{source_id}?key=Tk9STUFM"
        )
        result = self.request_json("GET", path)
        if not isinstance(result, dict):
            raise RuntimeError(f"ENA session detail {source_id} was not an object")
        return result


def write_jsonl_atomic(records: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False) as handle:
            temporary_path = Path(handle.name)
            for record in records:
                meeting_records.require_valid_json_record(record)
                handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True))
                handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()


def collect(args: argparse.Namespace) -> int:
    slug = meeting_slug(args)
    prefix = record_prefix(args)
    client = ENAClient(
        cache_dir=cache_dir(args),
        meeting_slug=slug,
        base_url=args.base_url,
        user_agent=args.user_agent,
        delay=args.delay,
        jitter=args.jitter,
        refresh_cache=args.refresh_cache,
        retries=args.retries,
        retry_backoff=args.retry_backoff,
        quiet=args.quiet,
    )
    result = client.sessions()
    summaries = result["sessions"]
    relevant_session_ids = []
    for summary in summaries:
        if not isinstance(summary, dict):
            continue
        if any(isinstance(item, dict) and is_abstract_presentation(item) for item in summary.get("presentations") or []):
            session_id = clean_text(summary.get("@id"))
            if session_id and session_id not in relevant_session_ids:
                relevant_session_ids.append(session_id)

    records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for session_id in relevant_session_ids:
        detail = client.session_detail(session_id)
        log(args, f"Session {session_id}: {len(detail.get('presentations') or [])} programme item(s)")
        for presentation in detail.get("presentations") or []:
            if not isinstance(presentation, dict) or not is_abstract_presentation(presentation):
                continue
            record = presentation_to_record(
                presentation,
                detail,
                year=str(args.year),
                meeting_name=args.meeting_name,
                slug=slug,
                prefix=prefix,
                base_url=args.base_url,
            )
            if record["record_id"] in seen_ids:
                continue
            seen_ids.add(record["record_id"])
            records.append(record)
            if args.limit and len(records) >= args.limit:
                break
        if args.limit and len(records) >= args.limit:
            break

    records.sort(key=lambda record: (clean_text(record.get("abstract_number")).casefold(), clean_text(record.get("title")).casefold(), record["record_id"]))
    write_jsonl_atomic(records, args.out)
    log(args, f"Wrote {len(records)} ENA abstract record(s) to {args.out}")
    return len(records)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", default="2026", help="Meeting year, default 2026")
    parser.add_argument("--meeting-slug", help="EORTC programme slug, default enaYEAR")
    parser.add_argument("--meeting-name", default="EORTC-NCI-AACR Symposium")
    parser.add_argument("--record-prefix", help="Record ID prefix, default ENAYEAR")
    parser.add_argument("--out", type=Path, required=True, help="Output meeting_record.v1 JSONL path")
    parser.add_argument("--cache-dir", type=Path, help="JSON cache directory, default data/raw/ena/YEAR")
    parser.add_argument("--limit", type=int, default=0, help="Maximum abstract records to write")
    parser.add_argument("--delay", type=float, default=1.0, help="Delay before uncached API requests")
    parser.add_argument("--jitter", type=float, default=0.5, help="Additional random delay")
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--retry-backoff", type=float, default=5.0)
    parser.add_argument("--refresh-cache", action="store_true")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    parser.add_argument("--quiet", action="store_true")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.limit < 0:
        parser.error("--limit must be zero or greater")
    if args.retries < 1:
        parser.error("--retries must be at least 1")
    count = collect(args)
    print(f"Collected {count} ENA abstract records", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
