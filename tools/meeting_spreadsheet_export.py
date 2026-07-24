#!/usr/bin/env python3
"""Export meeting_record.v1 JSONL collector output to a searchable Excel workbook."""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any, Iterable

import excel_formatting
import meeting_records


REPORT_COLUMNS = [
    "source",
    "record_id",
    "abstract_number",
    "title",
    "url",
    "doi",
    "journal_citation",
    "meeting_name",
    "meeting_year",
    "meeting_type",
    "session_name",
    "session_type",
    "session_location",
    "abstract_text",
    "first_author_name",
    "first_author_affiliation",
    "first_author_location",
    "first_author_city",
    "first_author_country",
    "all_authors",
    "all_author_affiliations",
    "presentation_type",
    "poster_board_number",
    "tracks",
    "sub_track",
    "funding_source",
    "clinical_trial_registry_number",
    "source_status",
    "authors_json",
    "meeting_json",
    "session_json",
    "abstract_json",
    "source_metadata_json",
]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on {path}:{line_number}: {exc}") from exc
            try:
                meeting_records.from_json_record(raw)
            except ValueError as exc:
                raise ValueError(f"{path}:{line_number}: {exc}") from exc
            records.append(raw)
    return records


def build_rows(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = [make_report_row(record) for record in records]
    rows.sort(key=abstract_sort_key)
    return rows


def make_report_row(record: dict[str, Any]) -> dict[str, Any]:
    meeting_record = meeting_records.from_json_record(record)
    first_author = meeting_record.first_author
    source_metadata = meeting_record.source_metadata
    return {
        "source": meeting_record.source,
        "record_id": meeting_record.record_id,
        "abstract_number": meeting_record.abstract_number,
        "title": meeting_record.title,
        "url": meeting_record.url,
        "doi": meeting_record.doi,
        "journal_citation": meeting_record.journal_citation,
        "meeting_name": meeting_record.meeting_name,
        "meeting_year": meeting_record.meeting_year,
        "meeting_type": first_present_value(meeting_record.meeting, ("type_name", "type")),
        "session_name": first_present_value(meeting_record.session, ("name", "title")),
        "session_type": first_present_value(meeting_record.session, ("type", "session_type")),
        "session_location": first_present_value(meeting_record.session, ("location", "room")),
        "abstract_text": meeting_records.clean_text(meeting_record.abstract.get("text")),
        "first_author_name": first_author.name,
        "first_author_affiliation": first_author.affiliation,
        "first_author_location": first_author.location,
        "first_author_city": first_author.city,
        "first_author_country": first_author.country,
        "all_authors": "; ".join(author.name for author in meeting_record.authors if author.name),
        "all_author_affiliations": "; ".join(
            unique_values(author.affiliation for author in meeting_record.authors if author.affiliation)
        ),
        "presentation_type": first_present_value(source_metadata, ("presentation_type", "presentationType")),
        "poster_board_number": first_present_value(source_metadata, ("poster_board_number", "posterBoardNumber")),
        "tracks": display_tracks(source_metadata.get("tracks")),
        "sub_track": display_track(source_metadata.get("sub_track")),
        "funding_source": first_present_value(source_metadata, ("funding_source", "additional_funding_source")),
        "clinical_trial_registry_number": first_present_value(source_metadata, ("clinical_trial_registry_number",)),
        "source_status": first_present_value(source_metadata, ("source_status", "status")),
        "authors_json": json_cell(record.get("authors")),
        "meeting_json": json_cell(record.get("meeting")),
        "session_json": json_cell(record.get("session")),
        "abstract_json": json_cell(record.get("abstract")),
        "source_metadata_json": json_cell(record.get("source_metadata")),
    }


def first_present_value(mapping: dict[str, Any], keys: Iterable[str]) -> str:
    for key in keys:
        value = mapping.get(key)
        cleaned = display_value(value)
        if cleaned:
            return cleaned
    return ""


def display_tracks(value: Any) -> str:
    if isinstance(value, list):
        return "; ".join(display_track(item) for item in value if display_track(item))
    return display_value(value)


def display_track(value: Any) -> str:
    if isinstance(value, dict):
        return first_present_value(
            value,
            (
                "track",
                "subTrack",
                "name",
                "title",
                "label",
            ),
        )
    return display_value(value)


def display_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json_cell(value)
    return meeting_records.clean_text(value)


def json_cell(value: Any) -> str:
    if value in (None, "", [], {}):
        return ""
    return meeting_records.clean_text(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ": ")))


def unique_values(values: Iterable[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = meeting_records.clean_text(value)
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            found.append(cleaned)
    return found


def abstract_sort_key(row: dict[str, Any]) -> tuple[int, int, str]:
    value = str(row.get("abstract_number") or "")
    digits = "".join(character for character in value if character.isdigit())
    if digits:
        return (0, int(digits), value.casefold())
    return (1, 0, value.casefold())


def write_xlsx(rows: list[dict[str, Any]], path: Path) -> None:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: .venv/bin/pip install -r requirements.txt") from exc

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Meeting records"
    sheet.append(REPORT_COLUMNS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)

    for row in rows:
        sheet.append([row[column] for column in REPORT_COLUMNS])

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    widths_by_column = {
        "source": 12,
        "record_id": 18,
        "abstract_number": 16,
        "title": 80,
        "url": 45,
        "doi": 28,
        "journal_citation": 38,
        "meeting_name": 38,
        "meeting_year": 14,
        "meeting_type": 26,
        "session_name": 45,
        "session_type": 22,
        "session_location": 28,
        "abstract_text": 90,
        "first_author_name": 28,
        "first_author_affiliation": 45,
        "first_author_location": 30,
        "first_author_city": 22,
        "first_author_country": 22,
        "all_authors": 60,
        "all_author_affiliations": 70,
        "presentation_type": 22,
        "poster_board_number": 18,
        "tracks": 40,
        "sub_track": 30,
        "funding_source": 38,
        "clinical_trial_registry_number": 28,
        "source_status": 18,
        "authors_json": 60,
        "meeting_json": 45,
        "session_json": 45,
        "abstract_json": 70,
        "source_metadata_json": 70,
    }
    for index, column_name in enumerate(REPORT_COLUMNS, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = widths_by_column[column_name]

    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            alignment = copy.copy(cell.alignment)
            alignment.wrap_text = True
            alignment.vertical = "top"
            cell.alignment = alignment

    excel_formatting.set_standard_row_heights(sheet)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="meeting_record.v1 JSONL input file")
    parser.add_argument("--out", type=Path, required=True, help="Output .xlsx workbook path")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        records = read_jsonl(args.input)
    except ValueError as exc:
        parser.error(str(exc))
    rows = build_rows(records)
    write_xlsx(rows, args.out)
    print(f"Wrote {len(rows)} rows to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
