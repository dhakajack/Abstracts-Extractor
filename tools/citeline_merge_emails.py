#!/usr/bin/env python3
"""Merge uniquely matched Citeline investigator emails into an ASCO workbook."""

from __future__ import annotations

import argparse
import copy
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


OUTPUT_COLUMNS = [
    "citeline_email",
    "citeline_match_status",
    "citeline_candidate_count",
    "citeline_candidate_names",
    "citeline_candidate_organizations",
]


@dataclass(frozen=True)
class CitelineRecord:
    name_key: str
    display_name: str
    email: str
    organization: str


def clean_cell(value: Any) -> str:
    return str(value or "").strip()


def normalized_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", clean_cell(value).casefold())


def normalize_person_name(value: str) -> str:
    value = clean_cell(value)
    if "," in value:
        left, right = value.split(",", 1)
        value = f"{right.strip()} {left.strip()}"
    value = unicodedata.normalize("NFKD", value)
    value = "".join(character for character in value if not unicodedata.combining(character))
    value = re.sub(r"[^A-Za-z0-9]+", " ", value)
    return " ".join(value.casefold().split())


def compact_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", normalize_person_name(value))


def first_present(row: tuple[Any, ...], columns: dict[str, int], candidates: Iterable[str]) -> str:
    for candidate in candidates:
        index = columns.get(candidate)
        if index is None or index >= len(row):
            continue
        value = clean_cell(row[index])
        if value:
            return value
    return ""


def find_column(columns: dict[str, int], candidates: Iterable[str], contains: Iterable[str] = ()) -> str | None:
    for candidate in candidates:
        if candidate in columns:
            return candidate
    contains = tuple(contains)
    if contains:
        for header in columns:
            if any(fragment in header for fragment in contains):
                return header
    return None


def load_citeline_records(path: Path) -> dict[str, list[CitelineRecord]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: .venv/bin/pip install -r requirements.txt") from exc

    workbook = load_workbook(path, read_only=True, data_only=True)
    sheet = workbook.active
    rows = sheet.iter_rows(values_only=True)
    try:
        headers = list(next(rows))
    except StopIteration:
        return {}
    columns = {normalized_header(value): index for index, value in enumerate(headers)}

    first_col = find_column(columns, ("firstname", "investigatorfirstname"))
    last_col = find_column(columns, ("lastname", "investigatorlastname"))
    full_col = find_column(columns, ("investigatorfullname", "fullname", "name"))
    email_col = find_column(
        columns,
        ("email", "emailaddress", "investigatoremail", "investigatoremailaddress", "primaryemail"),
        contains=("email",),
    )
    org_col = find_column(
        columns,
        (
            "investigatorprimaryorganizationname",
            "allaffiliatedsite",
            "allaffiliations",
            "organizationname",
            "organization",
            "institution",
            "site",
            "affiliation",
        ),
        contains=("affiliation", "organization", "institution"),
    )
    if not full_col and not (first_col and last_col):
        raise ValueError(f"{path} must contain investigator full name or first/last name columns")

    by_key: dict[str, list[CitelineRecord]] = {}
    for row in rows:
        first = clean_cell(row[columns[first_col]]) if first_col and columns[first_col] < len(row) else ""
        last = clean_cell(row[columns[last_col]]) if last_col and columns[last_col] < len(row) else ""
        full = clean_cell(row[columns[full_col]]) if full_col and columns[full_col] < len(row) else ""
        display = full or " ".join(part for part in (first, last) if part)
        email = clean_cell(row[columns[email_col]]) if email_col and columns[email_col] < len(row) else ""
        organization = clean_cell(row[columns[org_col]]) if org_col and columns[org_col] < len(row) else ""

        keys = {compact_key(display)}
        if first or last:
            keys.add(compact_key(" ".join(part for part in (first, last) if part)))
        keys.discard("")
        for key in keys:
            by_key.setdefault(key, []).append(
                CitelineRecord(name_key=key, display_name=display, email=email, organization=organization)
            )
    return by_key


def match_status(candidates: list[CitelineRecord]) -> tuple[str, str]:
    if not candidates:
        return ("no_match", "")
    if len(candidates) > 1:
        return ("multiple_matches", "")
    email = candidates[0].email
    if not email:
        return ("matched_no_email", "")
    return ("matched_email", email)


def join_unique(values: Iterable[str], limit: int = 5) -> str:
    seen: set[str] = set()
    found: list[str] = []
    for value in values:
        cleaned = clean_cell(value)
        key = cleaned.casefold()
        if not cleaned or key in seen:
            continue
        seen.add(key)
        found.append(cleaned)
        if len(found) >= limit:
            break
    return " | ".join(found)


def merge_emails(early_report: Path, citeline_export: Path, out: Path) -> int:
    try:
        from openpyxl import load_workbook
        from openpyxl.styles import Font
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: .venv/bin/pip install -r requirements.txt") from exc

    citeline_records = load_citeline_records(citeline_export)
    workbook = load_workbook(early_report)
    sheet = workbook.active
    headers = [cell.value for cell in sheet[1]]
    columns = {normalized_header(value): index + 1 for index, value in enumerate(headers)}
    first_author_col = columns.get("firstauthor")
    if not first_author_col:
        raise ValueError(f"{early_report} must contain a first_author column")

    for offset, column in enumerate(OUTPUT_COLUMNS, start=len(headers) + 1):
        cell = sheet.cell(row=1, column=offset, value=column)
        cell.font = Font(bold=True)

    matched_email_count = 0
    for row_number in range(2, sheet.max_row + 1):
        author = clean_cell(sheet.cell(row=row_number, column=first_author_col).value)
        candidates = citeline_records.get(compact_key(author), [])
        status, email = match_status(candidates)
        if status == "matched_email":
            matched_email_count += 1
        values = {
            "citeline_email": email,
            "citeline_match_status": status,
            "citeline_candidate_count": len(candidates),
            "citeline_candidate_names": join_unique(item.display_name for item in candidates),
            "citeline_candidate_organizations": join_unique(item.organization for item in candidates),
        }
        for offset, column in enumerate(OUTPUT_COLUMNS, start=len(headers) + 1):
            target = sheet.cell(row=row_number, column=offset, value=values[column])
            alignment = copy.copy(target.alignment)
            alignment.wrap_text = True
            alignment.vertical = "top"
            target.alignment = alignment

    sheet.auto_filter.ref = sheet.dimensions
    out.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(out)
    return matched_email_count


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--early-report", type=Path, required=True, help="ASCO early-author workbook")
    parser.add_argument("--citeline-export", type=Path, required=True, help="Citeline investigator export workbook")
    parser.add_argument("--out", type=Path, required=True, help="Output enriched workbook")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        count = merge_emails(args.early_report, args.citeline_export, args.out)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {args.out} with {count} rows matched to a unique Citeline email", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
