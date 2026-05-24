#!/usr/bin/env python3
"""Meeting-neutral abstract record helpers.

The current ASCO collector writes an ASCO-shaped JSONL record. Future meeting
collectors can write the normalized ``meeting_record.v1`` shape directly. This
module gives downstream reports one stable view over both formats.
"""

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
    if raw.get("schema_version") == SCHEMA_VERSION:
        return _from_normalized_record(raw)
    return _from_asco_record(raw)


def _from_normalized_record(raw: dict[str, Any]) -> MeetingRecord:
    title = raw.get("title")
    if isinstance(title, dict):
        title_text = title.get("text") or title.get("title_text") or title.get("html") or ""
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
        url=clean_text(raw.get("url") or raw.get("source_url")),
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


def _from_asco_record(raw: dict[str, Any]) -> MeetingRecord:
    meeting = dict(raw.get("meeting") or {})
    abstract = {
        "id": raw.get("abstract_id"),
        "number": raw.get("abstract_number"),
        "temp_id": raw.get("temp_abstract_id"),
        "type": raw.get("abstract_type"),
        "html": raw.get("abstract_html"),
        "text": raw.get("abstract_text"),
        "doi": raw.get("doi"),
        "journal_citation": raw.get("journal_citation"),
    }
    source_metadata = {
        "uid": raw.get("uid"),
        "doi_url": raw.get("doi_url"),
        "jco_url": raw.get("jco_url"),
        "presentation_type": raw.get("presentation_type"),
        "poster_board_number": raw.get("poster_board_number"),
        "clinical_trial_registry_number": raw.get("clinical_trial_registry_number"),
        "funding_source": raw.get("funding_source"),
        "additional_funding_source": raw.get("additional_funding_source"),
        "tracks": raw.get("tracks"),
        "sub_track": raw.get("sub_track"),
        "taxonomy": raw.get("taxonomy"),
        "search_hit": raw.get("search_hit"),
        "source_status": raw.get("source_status"),
        "source_errors": raw.get("source_errors"),
    }
    return MeetingRecord(
        source="asco",
        record_id=clean_text(raw.get("presentation_id") or raw.get("record_id")),
        abstract_number=clean_text(raw.get("abstract_number")),
        title=clean_text(raw.get("title_text") or raw.get("title_html")),
        authors=_authors(raw.get("authors")),
        url=clean_text(raw.get("asco_url") or raw.get("source_url")),
        doi=clean_text(raw.get("doi")),
        journal_citation=clean_text(raw.get("journal_citation")),
        meeting_name=clean_text(meeting.get("title") or meeting.get("type_name") or meeting.get("short_title")),
        meeting_year=clean_text(meeting.get("year")),
        meeting=meeting,
        session=dict(raw.get("session") or {}),
        abstract=abstract,
        source_metadata={key: value for key, value in source_metadata.items() if value not in (None, "", [], {})},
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
