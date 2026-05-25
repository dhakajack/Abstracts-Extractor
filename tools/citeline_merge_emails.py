#!/usr/bin/env python3
"""Merge matched Citeline investigator emails into an early-author workbook."""

from __future__ import annotations

import argparse
import copy
import re
import sys
from pathlib import Path
from typing import Any, Iterable

import investigator_matcher as matcher
import excel_formatting
import citeline_aliases


OUTPUT_COLUMNS = [
    "citeline_email",
    "citeline_match_status",
    "citeline_candidate_count",
    "citeline_candidate_names",
    "citeline_candidate_organizations",
    "citeline_selected_name",
    "citeline_selected_organization",
    "citeline_selected_location",
    "citeline_match_reason",
    "citeline_match_warnings",
]
CUSTOMIZATION_COLUMN = "customization"


def clean_cell(value: Any) -> str:
    return matcher.clean_cell(value)


def normalized_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", clean_cell(value).casefold())


def normalize_person_name(value: str) -> str:
    return matcher.normalize_person_name(value)


def compact_key(value: str) -> str:
    return matcher.compact_key(value)


def citeline_compact_key(value: str) -> str:
    return matcher.citeline_compact_key(value)


def compound_last_name_prefix_key(first: str, last: str) -> str:
    first_tokens = matcher.normalize_person_name(first).split()
    last_tokens = matcher.normalize_person_name(last).split()
    if not first_tokens or len(last_tokens) < 2:
        return ""
    return citeline_compact_key(" ".join((first_tokens[0], last_tokens[0])))


def compound_last_name_suffix_key(first: str, last: str) -> str:
    first_tokens = matcher.normalize_person_name(first).split()
    last_tokens = matcher.normalize_person_name(last).split()
    if not first_tokens or len(last_tokens) < 2:
        return ""
    return matcher.compact_key(" ".join((first_tokens[0], last_tokens[-1])))


def initial_name_context_keys(first: str, last: str, display: str) -> set[str]:
    first_tokens = matcher.normalize_person_name(first).split()
    last_tokens = matcher.normalize_person_name(last).split()
    display_tokens = matcher.normalize_person_name(display).split()
    if not first_tokens or not last_tokens or not first_tokens[0]:
        return set()

    first_initial = first_tokens[0][0]
    keys = {matcher.compact_key(" ".join((first_initial, *last_tokens)))}
    if len(last_tokens) > 1:
        keys.add(matcher.compact_key(" ".join((first_initial, last_tokens[0]))))

    middle_tokens: list[str] = []
    if display_tokens and display_tokens[0] == first_tokens[0]:
        last_start = len(display_tokens) - len(last_tokens)
        if last_start > 1 and display_tokens[last_start:] == last_tokens:
            middle_tokens = display_tokens[1:last_start]
    middle_initials = [token[0] for token in middle_tokens if token]
    if middle_initials:
        keys.add(matcher.compact_key(" ".join((first_initial, *middle_initials, last_tokens[-1]))))
        keys.add(matcher.compact_key(" ".join((first_initial, *middle_initials, *last_tokens))))

    keys.discard("")
    return keys


def shortened_given_name_context_key(first: str, last: str) -> str:
    first_tokens = matcher.normalize_person_name(first).split()
    last_tokens = matcher.normalize_person_name(last).split()
    if len(first_tokens) < 2 or not last_tokens:
        return ""
    return matcher.compact_key(" ".join((first_tokens[0], *last_tokens)))


def context_required_record(
    record: matcher.SourceInvestigator,
    reason: str = "compound_last_name_prefix",
) -> matcher.SourceInvestigator:
    return matcher.SourceInvestigator(
        source_name=record.source_name,
        email=record.email,
        country=record.country,
        subdivision=record.subdivision,
        city=record.city,
        organizations=record.organizations,
        metadata={
            **record.metadata,
            "name_key_requires_context": True,
            "name_key_reason": reason,
        },
    )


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


def load_citeline_records(path: Path) -> tuple[dict[str, list[matcher.SourceInvestigator]], tuple[str, ...]]:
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
        return {}, ("missing_source_name_fields",)
    columns = {normalized_header(value): index for index, value in enumerate(headers)}

    first_col = find_column(columns, ("firstname", "investigatorfirstname"))
    last_col = find_column(columns, ("lastname", "investigatorlastname"))
    full_col = find_column(columns, ("investigatorfullname", "fullname", "name"))
    email_col = find_column(
        columns,
        ("email", "emailaddress", "investigatoremail", "investigatoremailaddress", "primaryemail"),
        contains=("email",),
    )
    primary_org_col = find_column(
        columns,
        (
            "investigatorprimaryorganizationname",
            "organizationname",
            "organization",
            "institution",
            "affiliation",
        ),
        contains=("affiliation", "organization", "institution"),
    )
    all_sites_col = find_column(columns, ("allaffiliatedsite", "allaffiliations", "allaffiliatedsites"))
    parent_org_col = find_column(
        columns,
        (
            "investigatorprimaryorganizationsparentorganizationname",
            "primaryorganizationparentorganizationname",
            "parentorganizationname",
        ),
        contains=("parentorganization",),
    )
    country_col = find_column(columns, ("investigatorcountry", "country"))
    subdivision_col = find_column(columns, ("investigatorstate", "state", "province", "region"))
    city_col = find_column(columns, ("investigatorcity", "city"))

    warnings: list[str] = []
    if not full_col and not (first_col and last_col):
        warnings.append("missing_source_name_fields")
    if not email_col:
        warnings.append("missing_source_email")
    if not country_col:
        warnings.append("missing_source_country")
    if not subdivision_col:
        warnings.append("missing_source_subdivision")
    if not (primary_org_col or all_sites_col or parent_org_col):
        warnings.append("missing_source_organization")

    by_key: dict[str, list[matcher.SourceInvestigator]] = {}
    if "missing_source_name_fields" in warnings:
        return by_key, tuple(warnings)
    for row in rows:
        first = clean_cell(row[columns[first_col]]) if first_col and columns[first_col] < len(row) else ""
        last = clean_cell(row[columns[last_col]]) if last_col and columns[last_col] < len(row) else ""
        full = clean_cell(row[columns[full_col]]) if full_col and columns[full_col] < len(row) else ""
        display = full or " ".join(part for part in (first, last) if part)
        email = clean_cell(row[columns[email_col]]) if email_col and columns[email_col] < len(row) else ""
        organizations = tuple(
            value
            for value in (
                first_present(row, columns, [candidate for candidate in (primary_org_col,) if candidate]),
                first_present(row, columns, [candidate for candidate in (parent_org_col,) if candidate]),
                first_present(row, columns, [candidate for candidate in (all_sites_col,) if candidate]),
            )
            if value
        )
        country = clean_cell(row[columns[country_col]]) if country_col and columns[country_col] < len(row) else ""
        subdivision = (
            clean_cell(row[columns[subdivision_col]]) if subdivision_col and columns[subdivision_col] < len(row) else ""
        )
        city = clean_cell(row[columns[city_col]]) if city_col and columns[city_col] < len(row) else ""
        record = matcher.SourceInvestigator(
            source_name=display,
            email=email,
            country=country,
            subdivision=subdivision,
            city=city,
            organizations=organizations,
            metadata={"source": "citeline"},
        )

        keys = {citeline_compact_key(display)}
        if first or last:
            keys.add(citeline_compact_key(" ".join(part for part in (first, last) if part)))
        keys.discard("")
        for key in keys:
            by_key.setdefault(key, []).append(record)
        weak_key = compound_last_name_prefix_key(first, last)
        if weak_key and weak_key not in keys:
            by_key.setdefault(weak_key, []).append(context_required_record(record))
        weak_key = compound_last_name_suffix_key(first, last)
        if weak_key and weak_key not in keys:
            by_key.setdefault(weak_key, []).append(context_required_record(record, "compound_last_name_suffix"))
        for weak_key in sorted(initial_name_context_keys(first, last, display) - keys):
            by_key.setdefault(weak_key, []).append(context_required_record(record, "initial_name_variant"))
        weak_key = shortened_given_name_context_key(first, last)
        if weak_key and weak_key not in keys:
            by_key.setdefault(weak_key, []).append(context_required_record(record, "shortened_given_name"))
    return by_key, tuple(warnings)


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


def selected_organization(record: matcher.SourceInvestigator | None) -> str:
    if not record:
        return ""
    return next((value for value in record.organizations if clean_cell(value)), "")


def selected_location(record: matcher.SourceInvestigator | None) -> str:
    if not record:
        return ""
    return ", ".join(part for part in (record.city, record.subdivision, record.country) if clean_cell(part))


def cell_value(sheet: Any, row_number: int, columns: dict[str, int], column: str) -> str:
    index = columns.get(column)
    return clean_cell(sheet.cell(row=row_number, column=index).value) if index else ""


def query_from_row(sheet: Any, row_number: int, columns: dict[str, int]) -> matcher.QueryInvestigator:
    country = cell_value(sheet, row_number, columns, "firstauthorcountry")
    affiliation = cell_value(sheet, row_number, columns, "firstauthoraffiliation")
    location = cell_value(sheet, row_number, columns, "firstauthorlocation")
    return matcher.QueryInvestigator(
        name=matcher.citeline_name_variant(cell_value(sheet, row_number, columns, "firstauthor")),
        country=country,
        affiliation=affiliation,
        location=location,
        subdivision=matcher.infer_subdivision(location or affiliation, country),
    )


def alias_names_from_row(
    sheet: Any,
    row_number: int,
    columns: dict[str, int],
    aliases: dict[str, tuple[str, ...]],
) -> tuple[str, ...]:
    names: list[str] = []
    seen: set[str] = set()
    for column in ("firstauthor", "pasteintociteline"):
        for name in citeline_aliases.canonical_names_for(cell_value(sheet, row_number, columns, column), aliases):
            key = matcher.compact_key(name)
            if key and key not in seen:
                seen.add(key)
                names.append(name)
    return tuple(names)


def context_required_candidates_for_alias(
    records_by_name: dict[str, list[matcher.SourceInvestigator]],
    alias_name: str,
) -> dict[str, list[matcher.SourceInvestigator]]:
    query_name = matcher.citeline_name_variant(alias_name)
    key = matcher.compact_key(query_name)
    return {
        key: [
            context_required_record(record, "curated_name_alias")
            for record in records_by_name.get(key, [])
        ]
    }


def alias_decision(
    query: matcher.QueryInvestigator,
    alias_name: str,
    records_by_name: dict[str, list[matcher.SourceInvestigator]],
    source_warnings: tuple[str, ...],
) -> matcher.MatchDecision:
    alias_query = matcher.QueryInvestigator(
        name=matcher.citeline_name_variant(alias_name),
        country=query.country,
        affiliation=query.affiliation,
        location=query.location,
        subdivision=query.subdivision,
    )
    decision = matcher.match_investigator(
        alias_query,
        context_required_candidates_for_alias(records_by_name, alias_name),
        source_warnings,
    )
    reason = decision.reason
    if decision.candidates:
        reason = f"curated_name_alias:{reason}"
    return matcher.MatchDecision(decision.status, decision.selected, decision.candidates, reason, decision.warnings)


def choose_decision(
    primary: matcher.MatchDecision,
    aliases: Iterable[matcher.MatchDecision],
) -> matcher.MatchDecision:
    if primary.status == "matched_email":
        return primary
    best = primary
    for decision in aliases:
        if decision.status == "matched_email":
            return decision
        if best.status == "no_match" and decision.candidates:
            best = decision
        elif best.status not in {"matched_no_email", "matched_email"} and decision.status == "matched_no_email":
            best = decision
    return best


def ensure_customization_column(sheet: Any) -> None:
    try:
        from openpyxl.styles import Font
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: .venv/bin/pip install -r requirements.txt") from exc

    headers = [sheet.cell(row=1, column=index).value for index in range(1, sheet.max_column + 1)]
    if any(normalized_header(value) == normalized_header(CUSTOMIZATION_COLUMN) for value in headers):
        return
    sheet.insert_cols(1)
    cell = sheet.cell(row=1, column=1, value=CUSTOMIZATION_COLUMN)
    cell.font = Font(bold=True)


def merge_emails(
    early_report: Path,
    citeline_export: Path,
    out: Path,
    alias_file: Path | None = citeline_aliases.DEFAULT_ALIAS_FILE,
    use_aliases: bool = True,
) -> int:
    try:
        from openpyxl import load_workbook
        from openpyxl.styles import Font
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: .venv/bin/pip install -r requirements.txt") from exc

    citeline_records, source_warnings = load_citeline_records(citeline_export)
    aliases = citeline_aliases.load_aliases(alias_file, use_aliases)
    workbook = load_workbook(early_report)
    sheet = workbook.active
    ensure_customization_column(sheet)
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
        query = query_from_row(sheet, row_number, columns)
        primary_decision = matcher.match_investigator(query, citeline_records, source_warnings)
        alias_decisions = (
            alias_decision(query, name, citeline_records, source_warnings)
            for name in alias_names_from_row(sheet, row_number, columns, aliases)
        )
        decision = choose_decision(primary_decision, alias_decisions)
        selected = decision.selected
        if decision.status == "matched_email":
            matched_email_count += 1
        values = {
            "citeline_email": selected.email if selected else "",
            "citeline_match_status": decision.status,
            "citeline_candidate_count": len(decision.candidates),
            "citeline_candidate_names": join_unique(item.source_name for item in decision.candidates),
            "citeline_candidate_organizations": join_unique(
                selected_organization(item) for item in decision.candidates
            ),
            "citeline_selected_name": selected.source_name if selected else "",
            "citeline_selected_organization": selected_organization(selected),
            "citeline_selected_location": selected_location(selected),
            "citeline_match_reason": decision.reason,
            "citeline_match_warnings": "; ".join(decision.warnings),
        }
        for offset, column in enumerate(OUTPUT_COLUMNS, start=len(headers) + 1):
            target = sheet.cell(row=row_number, column=offset, value=values[column])
            alignment = copy.copy(target.alignment)
            alignment.wrap_text = True
            alignment.vertical = "top"
            target.alignment = alignment

    sheet.auto_filter.ref = sheet.dimensions
    excel_formatting.collapse_columns_after_header(sheet, "title")
    excel_formatting.set_standard_row_heights(sheet)
    out.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(out)
    return matched_email_count


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--early-report", type=Path, required=True, help="Early-author workbook")
    parser.add_argument("--citeline-export", type=Path, required=True, help="Citeline investigator export workbook")
    parser.add_argument("--out", type=Path, required=True, help="Output enriched workbook")
    parser.add_argument(
        "--alias-file",
        type=Path,
        default=citeline_aliases.DEFAULT_ALIAS_FILE,
        help="TSV with meeting_name and citeline_name columns",
    )
    parser.add_argument("--no-aliases", action="store_true", help="Do not use curated Citeline name aliases")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        count = merge_emails(args.early_report, args.citeline_export, args.out, args.alias_file, not args.no_aliases)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {args.out} with {count} rows matched to a unique Citeline email", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
