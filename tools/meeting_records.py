#!/usr/bin/env python3
"""Meeting-neutral abstract record helpers and schema validation."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pycountry


SCHEMA_VERSION = "meeting_record.v1"
REQUIRED_TOP_LEVEL_FIELDS = (
    "schema_version",
    "source",
    "record_id",
    "title",
    "authors",
    "url",
    "meeting",
    "session",
    "abstract",
    "source_metadata",
)
STRING_TOP_LEVEL_FIELDS = ("schema_version", "source", "record_id", "title", "url")
DICT_TOP_LEVEL_FIELDS = ("meeting", "session", "abstract", "source_metadata")
FORBIDDEN_TOP_LEVEL_FIELDS = ("presentation_id", "asco_url")
AUTHOR_FIELDS = ("name", "affiliation", "location", "city", "country", "order", "role")
AUTHOR_STRING_FIELDS = ("name", "affiliation", "location", "city", "country", "role")
FORBIDDEN_AUTHOR_FIELDS = ("publicationOrganization", "displayName", "display_name", "organization", "organization_name")
ILLEGAL_EXCEL_CHARACTERS_RE = re.compile(r"[\x00-\x08\x0B-\x0C\x0E-\x1F]")
COUNTRY_ALIASES = {
    "hong kong": "Hong Kong",
    "republic of korea": "South Korea",
    "south korea": "South Korea",
    "taiwan": "Taiwan",
    "taiwan, china": "Taiwan",
    "turkiye": "Türkiye",
    "turkey": "Türkiye",
    "uk": "United Kingdom",
    "u.k.": "United Kingdom",
    "united states of america": "United States",
    "usa": "United States",
    "u.s.": "United States",
    "u.s.a.": "United States",
}

@dataclass(frozen=True)
class MeetingAuthor:
    name: str = ""
    affiliation: str = ""
    location: str = ""
    city: str = ""
    country: str = ""
    order: int | str | None = None
    role: str = ""


@dataclass(frozen=True)
class MeetingRecord:
    source: str
    record_id: str
    abstract_number: str = ""
    title: str = ""
    authors: tuple[MeetingAuthor, ...] = ()
    url: str = ""
    doi: str = ""
    journal_citation: str = ""
    meeting_name: str = ""
    meeting_year: str = ""
    meeting: dict[str, Any] = field(default_factory=dict)
    session: dict[str, Any] = field(default_factory=dict)
    abstract: dict[str, Any] = field(default_factory=dict)
    source_metadata: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def first_author(self) -> MeetingAuthor:
        if not self.authors:
            return MeetingAuthor()
        return self.authors[0]

    @property
    def first_author_affiliation(self) -> str:
        return self.first_author.affiliation

    @property
    def first_author_location(self) -> str:
        return self.first_author.location


def clean_text(value: Any | None) -> str:
    return ILLEGAL_EXCEL_CHARACTERS_RE.sub("", str(value or "")).strip()


def country_from_location_part(value: str) -> str:
    cleaned = clean_text(value).strip(" .")
    if not cleaned:
        return ""
    alias = COUNTRY_ALIASES.get(cleaned.casefold())
    if alias:
        return alias
    try:
        return pycountry.countries.lookup(cleaned).name
    except LookupError:
        return ""


def split_geographic_location(location: str) -> tuple[str, str]:
    parts = [part.strip(" .") for part in clean_text(location).split(",") if part.strip(" .")]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    for part in parts[1:]:
        country = country_from_location_part(part)
        if country:
            return parts[0], country
    return parts[0], parts[-1]


def validate_json_record(raw: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(raw, dict):
        return [f"record must be an object, got {type(raw).__name__}"]

    for field_name in REQUIRED_TOP_LEVEL_FIELDS:
        if field_name not in raw:
            errors.append(f"missing required field: {field_name}")

    for field_name in FORBIDDEN_TOP_LEVEL_FIELDS:
        if field_name in raw:
            errors.append(f"forbidden legacy field: {field_name}")

    schema_version = raw.get("schema_version")
    if schema_version != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION!r}, got {schema_version!r}")

    for field_name in STRING_TOP_LEVEL_FIELDS:
        if field_name in raw and not isinstance(raw.get(field_name), str):
            errors.append(f"{field_name} must be a string")

    for field_name in DICT_TOP_LEVEL_FIELDS:
        if field_name in raw and not isinstance(raw.get(field_name), dict):
            errors.append(f"{field_name} must be an object")

    authors = raw.get("authors")
    if "authors" in raw and not isinstance(authors, list):
        errors.append("authors must be a list")
    elif isinstance(authors, list):
        for index, author in enumerate(authors, start=1):
            path = f"authors[{index}]"
            if not isinstance(author, dict):
                errors.append(f"{path} must be an object")
                continue
            for field_name in AUTHOR_FIELDS:
                if field_name not in author:
                    errors.append(f"{path} missing required field: {field_name}")
            for field_name in FORBIDDEN_AUTHOR_FIELDS:
                if field_name in author:
                    errors.append(f"{path} uses forbidden legacy field: {field_name}")
            for field_name in AUTHOR_STRING_FIELDS:
                if field_name in author and not isinstance(author.get(field_name), str):
                    errors.append(f"{path}.{field_name} must be a string")

    return errors


def require_valid_json_record(raw: Any) -> None:
    errors = validate_json_record(raw)
    if errors:
        raise ValueError("Invalid meeting_record.v1 record: " + "; ".join(errors))


def from_json_record(raw: dict[str, Any]) -> MeetingRecord:
    require_valid_json_record(raw)
    title_text = raw.get("title") or ""

    meeting = dict(raw.get("meeting") or {})
    abstract = dict(raw.get("abstract") or {})
    return MeetingRecord(
        source=clean_text(raw.get("source")),
        record_id=clean_text(raw.get("record_id")),
        abstract_number=clean_text(raw.get("abstract_number") or abstract.get("number")),
        title=clean_text(title_text),
        authors=_authors(raw.get("authors")),
        url=clean_text(raw.get("url")),
        doi=clean_text(raw.get("doi") or abstract.get("doi")),
        journal_citation=clean_text(raw.get("journal_citation") or abstract.get("journal_citation")),
        meeting_name=clean_text(meeting.get("name") or meeting.get("title")),
        meeting_year=clean_text(meeting.get("year")),
        meeting=meeting,
        session=dict(raw.get("session") or {}),
        abstract=abstract,
        source_metadata=dict(raw.get("source_metadata") or {}),
        raw=raw,
    )


def _authors(raw_authors: Any) -> tuple[MeetingAuthor, ...]:
    authors: list[MeetingAuthor] = []
    for item in raw_authors or []:
        if not isinstance(item, dict):
            continue
        affiliation = clean_text(item.get("affiliation"))
        location = clean_text(item.get("location"))
        city = clean_text(item.get("city"))
        country = clean_text(item.get("country"))
        authors.append(
            MeetingAuthor(
                name=clean_text(item.get("name")),
                affiliation=affiliation,
                location=location,
                city=city,
                country=country,
                order=item.get("order"),
                role=clean_text(item.get("role")),
            )
        )
    return tuple(authors)


def validate_jsonl(path: Path) -> tuple[int, list[str]]:
    checked = 0
    errors: list[str] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            checked += 1
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append(f"{path}:{line_number}: invalid JSON: {exc.msg}")
                continue
            for error in validate_json_record(raw):
                errors.append(f"{path}:{line_number}: {error}")
    return checked, errors


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)
    validate = subparsers.add_parser("validate", help="Validate meeting_record.v1 JSONL files")
    validate.add_argument("paths", nargs="+", type=Path, help="JSONL file(s) to validate")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.action == "validate":
        total_checked = 0
        all_errors: list[str] = []
        for path in args.paths:
            checked, errors = validate_jsonl(path)
            total_checked += checked
            all_errors.extend(errors)
        if all_errors:
            print("meeting_record.v1 validation: FAIL", file=sys.stderr)
            for error in all_errors:
                print(f"  - {error}", file=sys.stderr)
            print(f"Checked {total_checked} record(s)", file=sys.stderr)
            return 1
        print("meeting_record.v1 validation: PASS", file=sys.stderr)
        print(f"Checked {total_checked} record(s)", file=sys.stderr)
        return 0
    parser.error(f"Unknown action: {args.action}")  # pragma: no cover
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
