#!/usr/bin/env python3
"""Meeting-neutral abstract record helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import pycountry


SCHEMA_VERSION = "meeting_record.v1"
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


def from_json_record(raw: dict[str, Any]) -> MeetingRecord:
    if raw.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"Unsupported meeting record schema: {raw.get('schema_version')!r}")
    title = raw.get("title")
    if isinstance(title, dict):
        title_text = title.get("text") or title.get("html") or ""
    else:
        title_text = title or ""

    meeting = dict(raw.get("meeting") or {})
    abstract = dict(raw.get("abstract") or {})
    return MeetingRecord(
        source=clean_text(raw.get("source")),
        record_id=clean_text(raw.get("record_id") or raw.get("id")),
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
        affiliation = clean_text(
            item.get("affiliation")
            or item.get("publicationOrganization")
            or item.get("organization")
            or item.get("organization_name")
        )
        location = clean_text(item.get("location"))
        city = clean_text(item.get("city"))
        country = clean_text(item.get("country"))
        authors.append(
            MeetingAuthor(
                name=clean_text(item.get("name") or item.get("displayName") or item.get("display_name")),
                affiliation=affiliation,
                location=location,
                city=city,
                country=country,
                order=item.get("order"),
                role=clean_text(item.get("role")),
            )
        )
    return tuple(authors)
