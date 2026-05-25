#!/usr/bin/env python3
"""Generate an Excel title-analysis report from meeting JSONL records."""

from __future__ import annotations

import argparse
import copy
import csv
import json
import re
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import meeting_records
import excel_formatting


REPORT_COLUMNS = [
    "abstract_number",
    "title",
    "first_author",
    "other_authors",
    "drugs",
    "record_id",
    "source_url",
    "journal_citation",
]


ILLEGAL_EXCEL_CHARACTERS_RE = re.compile(r"[\x00-\x08\x0B-\x0C\x0E-\x1F]")


@dataclass(frozen=True)
class DrugEntry:
    name: str
    aliases: tuple[str, ...]

    @property
    def terms(self) -> tuple[str, ...]:
        return (self.name, *self.aliases)


@dataclass(frozen=True)
class DrugPattern:
    canonical_name: str
    term: str
    pattern: re.Pattern[str]


@dataclass(frozen=True)
class DrugMatch:
    canonical_name: str
    term: str
    start: int
    end: int


def load_drugs(path: Path) -> list[DrugEntry]:
    """Load a user-maintained CSV/TSV drug file.

    Required column: name
    Optional column: aliases, separated by semicolons.
    """

    with path.open("r", encoding="utf-8", newline="") as handle:
        sample = handle.read(4096)
        handle.seek(0)
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t")
        reader = csv.DictReader(handle, dialect=dialect)
        if not reader.fieldnames or "name" not in reader.fieldnames:
            raise ValueError(f"{path} must contain a 'name' column")

        entries: list[DrugEntry] = []
        seen: set[str] = set()
        for row_number, row in enumerate(reader, start=2):
            name = clean_cell(row.get("name"))
            if not name:
                continue
            key = name.casefold()
            if key in seen:
                raise ValueError(f"Duplicate drug name on row {row_number}: {name}")
            seen.add(key)
            aliases = tuple(
                alias
                for alias in (clean_cell(value) for value in clean_cell(row.get("aliases")).split(";"))
                if alias
            )
            entries.append(DrugEntry(name=name, aliases=aliases))
    return entries


def load_drugs_from_sqlite(path: Path) -> list[DrugEntry]:
    with sqlite3.connect(path) as connection:
        connection.row_factory = sqlite3.Row
        entries: list[DrugEntry] = []
        for drug in connection.execute(
            """
            SELECT chembl_id, name
            FROM drugs
            WHERE include_for_matching = 1
            ORDER BY lower(name), chembl_id
            """
        ):
            name = clean_cell(drug["name"])
            if not name:
                continue
            aliases = tuple(
                clean_cell(row["alias"])
                for row in connection.execute(
                    """
                    SELECT alias
                    FROM drug_aliases
                    WHERE chembl_id = ?
                      AND include_for_matching = 1
                    ORDER BY lower(alias), alias
                    """,
                    (drug["chembl_id"],),
                )
                if clean_cell(row["alias"])
            )
            entries.append(DrugEntry(name=name, aliases=aliases))
    return entries


def load_drug_entries(args: argparse.Namespace) -> list[DrugEntry]:
    if bool(args.drug_db) == bool(args.drugs):
        raise ValueError("Provide exactly one vocabulary source: --drug-db SQLite or --drugs CSV/TSV")
    if args.drug_db:
        return load_drugs_from_sqlite(args.drug_db)
    return load_drugs(args.drugs)


def clean_cell(value: Any | None) -> str:
    return ILLEGAL_EXCEL_CHARACTERS_RE.sub("", str(value or "")).strip()


def compile_drug_patterns(entries: Iterable[DrugEntry]) -> list[DrugPattern]:
    patterns: list[DrugPattern] = []
    seen_terms: set[str] = set()
    for entry in entries:
        for term in entry.terms:
            normalized = term.strip()
            if not normalized:
                continue
            term_key = normalized.casefold()
            if term_key in seen_terms:
                continue
            seen_terms.add(term_key)
            patterns.append(
                DrugPattern(
                    canonical_name=entry.name,
                    term=normalized,
                    pattern=re.compile(boundary_pattern(normalized), re.IGNORECASE),
                )
            )
    patterns.sort(key=lambda item: len(item.term), reverse=True)
    return patterns


def boundary_pattern(term: str) -> str:
    """Return a case-insensitive-safe term regex with word-ish boundaries.

    Drug names often contain hyphens, slashes, digits, and Greek letters. A
    custom alphanumeric boundary avoids matching short aliases inside longer
    tokens while allowing punctuation inside the term itself.
    """

    return rf"(?<![\w-]){re.escape(term)}(?![\w-])"


def find_drugs(title: str | None, patterns: Iterable[DrugPattern]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for match in find_drug_matches(title, patterns):
        key = match.canonical_name.casefold()
        if key not in seen:
            seen.add(key)
            found.append(match.canonical_name)
    return found


def find_drug_matches(title: str | None, patterns: Iterable[DrugPattern]) -> list[DrugMatch]:
    title = title or ""
    matches: list[DrugMatch] = []
    for item in patterns:
        for match in item.pattern.finditer(title):
            matches.append(
                DrugMatch(
                    canonical_name=item.canonical_name,
                    term=item.term,
                    start=match.start(),
                    end=match.end(),
                )
            )

    kept: list[DrugMatch] = []
    for item in sorted(matches, key=lambda value: (-(value.end - value.start), value.start, value.term.casefold())):
        if any(item.start >= kept_item.start and item.end <= kept_item.end for kept_item in kept):
            continue
        kept.append(item)

    kept.sort(key=lambda value: (value.start, -(value.end - value.start), value.term.casefold()))
    return kept


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on {path}:{line_number}: {exc}") from exc
    return records


def author_names(record: dict[str, Any]) -> list[str]:
    meeting_record = meeting_records.from_json_record(record)
    return [author.name for author in meeting_record.authors if author.name]


def make_report_row(record: dict[str, Any], patterns: list[DrugPattern]) -> dict[str, Any]:
    meeting_record = meeting_records.from_json_record(record)
    authors = [author.name for author in meeting_record.authors if author.name]
    title = meeting_record.title
    drugs = find_drugs(title, patterns)
    return {
        "abstract_number": meeting_record.abstract_number,
        "title": title,
        "first_author": authors[0] if authors else "",
        "other_authors": "; ".join(authors[1:]),
        "drugs": "; ".join(drugs),
        "record_id": meeting_record.record_id,
        "source_url": meeting_record.url,
        "journal_citation": meeting_record.journal_citation,
        "_all_authors": authors,
        "_drug_names": drugs,
    }


def abstract_sort_key(row: dict[str, Any]) -> tuple[int, int, str]:
    value = str(row.get("abstract_number") or "")
    match = re.search(r"\d+", value)
    if match:
        return (0, int(match.group()), value.casefold())
    return (1, 0, value.casefold())


def filter_rows(
    rows: Iterable[dict[str, Any]],
    first_author: str | None = None,
    author: str | None = None,
    drug: str | None = None,
) -> list[dict[str, Any]]:
    first_author_key = first_author.casefold() if first_author else None
    author_key = author.casefold() if author else None
    drug_key = drug.casefold() if drug else None

    filtered: list[dict[str, Any]] = []
    for row in rows:
        if first_author_key and first_author_key not in row["first_author"].casefold():
            continue
        if author_key and not any(author_key in name.casefold() for name in row["_all_authors"]):
            continue
        if drug_key and not any(drug_key in name.casefold() for name in row["_drug_names"]):
            continue
        filtered.append(row)
    return filtered


def write_xlsx(rows: list[dict[str, Any]], path: Path) -> None:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: .venv/bin/pip install -r requirements.txt") from exc

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Meeting titles"
    sheet.append(REPORT_COLUMNS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)

    for row in rows:
        sheet.append([row[column] for column in REPORT_COLUMNS])

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    widths = {
        "A": 16,
        "B": 80,
        "C": 28,
        "D": 60,
        "E": 35,
        "F": 18,
        "G": 45,
        "H": 38,
    }
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            alignment = copy.copy(cell.alignment)
            alignment.wrap_text = True
            alignment.vertical = "top"
            cell.alignment = alignment

    excel_formatting.set_standard_row_heights(sheet)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def build_rows(records: list[dict[str, Any]], drug_entries: list[DrugEntry], args: argparse.Namespace) -> list[dict[str, Any]]:
    patterns = compile_drug_patterns(drug_entries)
    rows = [make_report_row(record, patterns) for record in records]
    rows = filter_rows(rows, first_author=args.first_author, author=args.author, drug=args.drug)
    rows.sort(key=abstract_sort_key)
    return rows


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Meeting JSONL input file")
    parser.add_argument("--drug-db", type=Path, help="SQLite drug vocabulary database")
    parser.add_argument("--drugs", type=Path, help="CSV/TSV drug file with name and optional aliases columns")
    parser.add_argument("--out", type=Path, required=True, help="Output .xlsx workbook path")
    parser.add_argument("--first-author", help="Case-insensitive substring filter on first author")
    parser.add_argument("--author", help="Case-insensitive substring filter on any author")
    parser.add_argument("--drug", help="Case-insensitive substring filter on matched canonical drug names")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    records = read_jsonl(args.input)
    try:
        drug_entries = load_drug_entries(args)
    except ValueError as exc:
        parser.error(str(exc))
    rows = build_rows(records, drug_entries, args)
    write_xlsx(rows, args.out)
    print(f"Wrote {len(rows)} rows to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
