#!/usr/bin/env python3
"""Look up ASCO member-directory emails and merge them into an author workbook."""

from __future__ import annotations

import argparse
import copy
import html
import json
import re
import sqlite3
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Iterable

import investigator_matcher as matcher
import excel_formatting


DEFAULT_START_URL = "https://myconnection.asco.org/members"
VISIBLE_INPUT_COLUMNS = 10
ALL_EMAIL_COLUMN_INDEX = VISIBLE_INPUT_COLUMNS + 1
ALL_EMAIL_COLUMN = "all_email_addresses"
ASCO_AUDIT_COLUMNS = [
    "asco_member_email",
    "asco_member_match_status",
    "asco_member_candidate_count",
    "asco_member_candidate_names",
    "asco_member_candidate_organizations",
    "asco_member_selected_name",
    "asco_member_selected_organization",
    "asco_member_selected_location",
    "asco_member_profile_url",
    "asco_member_match_reason",
    "asco_member_match_warnings",
]
OUTPUT_COLUMNS = ASCO_AUDIT_COLUMNS + [ALL_EMAIL_COLUMN]


class AscoDirectoryParser(HTMLParser):
    """Extract result rows from the Higher Logic member directory HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: dict[str, dict[str, Any]] = {}
        self.captures: list[tuple[str, str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {key: value or "" for key, value in attrs}
        element_id = attr.get("id", "")
        capture = self.capture_for(element_id)
        if capture:
            row_id, field = capture
            row = self.rows.setdefault(row_id, {"address_parts": []})
            if field == "name":
                profile_url = attr.get("href", "")
                if profile_url:
                    row["profile_url"] = profile_url
                    user_key = user_key_from_url(profile_url)
                    if user_key:
                        row["user_key"] = user_key
                if attr.get("biobubblekey"):
                    row["user_key"] = attr["biobubblekey"]
            if field == "email":
                email = email_from_attrs(attr)
                if email:
                    row["email"] = email
            self.captures.append((tag, row_id, field))
            return

        picture = re.search(r"Contacts_PictureLink_(\d+)$", element_id)
        if picture:
            row = self.rows.setdefault(picture.group(1), {"address_parts": []})
            profile_url = attr.get("href", "")
            if profile_url:
                row["profile_url"] = profile_url
                user_key = user_key_from_url(profile_url)
                if user_key:
                    row["user_key"] = user_key
            if attr.get("biobubblekey"):
                row["user_key"] = attr["biobubblekey"]

    def handle_endtag(self, tag: str) -> None:
        if self.captures and self.captures[-1][0] == tag:
            self.captures.pop()

    def handle_data(self, data: str) -> None:
        if not self.captures:
            return
        _, row_id, field = self.captures[-1]
        cleaned = clean_cell(data)
        if not cleaned:
            return
        row = self.rows.setdefault(row_id, {"address_parts": []})
        if field.startswith("address"):
            row.setdefault("address_parts", []).append(cleaned)
            row[field] = clean_cell(" ".join(part for part in (row.get(field, ""), cleaned) if part))
        elif field == "email" and row.get("email"):
            return
        else:
            row[field] = clean_cell(" ".join(part for part in (row.get(field, ""), cleaned) if part))

    @staticmethod
    def capture_for(element_id: str) -> tuple[str, str] | None:
        patterns = (
            (r"Contacts_DisplayName_(\d+)$", "name"),
            (r"Contacts_EmailAddress_(\d+)$", "email"),
            (r"Contacts_CompanyNamePanel_(\d+)$", "organization"),
        )
        for pattern, field in patterns:
            match = re.search(pattern, element_id)
            if match:
                return match.group(1), field
        address = re.search(r"Contacts_Addr1Panel([1-5])_(\d+)$", element_id)
        if address:
            return address.group(2), f"address{address.group(1)}"
        return None


def clean_cell(value: Any) -> str:
    return matcher.clean_cell(value)


def normalized_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", clean_cell(value).casefold())


def user_key_from_url(value: str) -> str:
    match = re.search(r"[?&]UserKey=([^&#]+)", value)
    return match.group(1) if match else ""


def email_from_attrs(attrs: dict[str, str]) -> str:
    for value in (attrs.get("href", ""), attrs.get("title", "")):
        match = re.search(r"mailto:([^?]+)", value, re.IGNORECASE)
        if match:
            return html.unescape(match.group(1)).strip()
        if "@" in value and not value.lower().startswith("mailto:"):
            return html.unescape(value).strip()
    return ""


def parse_asco_member_directory_html(text: str) -> list[matcher.SourceInvestigator]:
    parser = AscoDirectoryParser()
    parser.feed(text)
    records: list[matcher.SourceInvestigator] = []
    for row_id in sorted(parser.rows, key=lambda value: int(value) if value.isdigit() else value):
        row = parser.rows[row_id]
        name = clean_cell(row.get("name"))
        if not name:
            continue
        address_parts = unique_values(row.get("address_parts", []))
        city = clean_cell(row.get("address4")) or (address_parts[0] if address_parts else "")
        country = clean_cell(row.get("address5")) or (address_parts[-1] if len(address_parts) >= 2 else "")
        subdivision = clean_cell(row.get("address3")) or (address_parts[-2] if len(address_parts) >= 3 else "")
        organization = clean_cell(row.get("organization"))
        records.append(
            matcher.SourceInvestigator(
                source_name=name,
                email=clean_cell(row.get("email")),
                country=country,
                subdivision=subdivision,
                city=city,
                organizations=(organization,) if organization else (),
                metadata={
                    "source": "asco_member",
                    "profile_url": clean_cell(row.get("profile_url")),
                    "user_key": clean_cell(row.get("user_key")),
                    "address": "; ".join(address_parts),
                },
            )
        )
    return records


def unique_values(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    found: list[str] = []
    for value in values:
        cleaned = clean_cell(value)
        key = cleaned.casefold()
        if not cleaned or key in seen:
            continue
        seen.add(key)
        found.append(cleaned)
    return found


def records_by_name(records: Iterable[matcher.SourceInvestigator]) -> dict[str, list[matcher.SourceInvestigator]]:
    by_key: dict[str, list[matcher.SourceInvestigator]] = {}
    for record in records:
        key = matcher.compact_key(record.source_name)
        if key:
            by_key.setdefault(key, []).append(record)
    return by_key


def source_to_json(record: matcher.SourceInvestigator) -> dict[str, Any]:
    data = asdict(record)
    data["organizations"] = list(record.organizations)
    return data


def source_from_json(data: dict[str, Any]) -> matcher.SourceInvestigator:
    return matcher.SourceInvestigator(
        source_name=clean_cell(data.get("source_name")),
        email=clean_cell(data.get("email")),
        country=clean_cell(data.get("country")),
        subdivision=clean_cell(data.get("subdivision")),
        city=clean_cell(data.get("city")),
        organizations=tuple(clean_cell(value) for value in data.get("organizations", []) if clean_cell(value)),
        metadata=dict(data.get("metadata") or {}),
    )


class LookupCache:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS asco_member_lookup (
                name_key TEXT PRIMARY KEY,
                search_name TEXT NOT NULL,
                fetched_at TEXT NOT NULL,
                html TEXT NOT NULL,
                parsed_json TEXT NOT NULL
            )
            """
        )
        self.connection.commit()

    def get(self, name_key: str) -> tuple[str, list[matcher.SourceInvestigator]] | None:
        row = self.connection.execute(
            "SELECT html, parsed_json FROM asco_member_lookup WHERE name_key = ?", (name_key,)
        ).fetchone()
        if not row:
            return None
        records = [source_from_json(item) for item in json.loads(row[1])]
        return row[0], records

    def put(self, name_key: str, search_name: str, html_text: str, records: list[matcher.SourceInvestigator]) -> None:
        self.connection.execute(
            """
            INSERT OR REPLACE INTO asco_member_lookup
                (name_key, search_name, fetched_at, html, parsed_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                name_key,
                search_name,
                datetime.now(timezone.utc).isoformat(),
                html_text,
                json.dumps([source_to_json(record) for record in records], ensure_ascii=False),
            ),
        )
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()


def read_unique_queries(path: Path, max_names: int | None = None) -> tuple[list[matcher.QueryInvestigator], dict[str, matcher.QueryInvestigator]]:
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
        return [], {}
    columns = {normalized_header(value): index for index, value in enumerate(headers)}
    if "firstauthor" not in columns:
        raise ValueError(f"{path} must contain a first_author column")

    order: list[str] = []
    queries_by_key: dict[str, matcher.QueryInvestigator] = {}
    for row in rows:
        author = row_value(row, columns, "firstauthor")
        key = matcher.compact_key(author)
        if not key or key in queries_by_key:
            continue
        country = row_value(row, columns, "firstauthorcountry")
        affiliation = row_value(row, columns, "firstauthoraffiliation")
        location = row_value(row, columns, "firstauthorlocation")
        queries_by_key[key] = matcher.QueryInvestigator(
            name=author,
            country=country,
            affiliation=affiliation,
            location=location,
            subdivision=matcher.infer_subdivision(location or affiliation, country),
        )
        order.append(key)
        if max_names is not None and len(order) >= max_names:
            break
    return [queries_by_key[key] for key in order], queries_by_key


def row_value(row: tuple[Any, ...], columns: dict[str, int], column: str) -> str:
    index = columns.get(column)
    if index is None or index >= len(row):
        return ""
    return clean_cell(row[index])


def search_name_parts(name: str) -> tuple[str, str]:
    cleaned = clean_cell(name)
    if "," in cleaned:
        left, right = cleaned.split(",", 1)
        first = right.strip().split()[0] if right.strip() else ""
        last = left.strip()
        return first, last
    parts = cleaned.split()
    if len(parts) <= 1:
        return cleaned, ""
    return parts[0], parts[-1]


def lookup_queries(
    queries: list[matcher.QueryInvestigator],
    cache: LookupCache,
    search: Callable[[matcher.QueryInvestigator], str],
    delay: float = 0.5,
) -> dict[str, list[matcher.SourceInvestigator]]:
    results: dict[str, list[matcher.SourceInvestigator]] = {}
    for index, query in enumerate(queries, start=1):
        key = matcher.compact_key(query.name)
        cached = cache.get(key)
        if cached:
            _, records = cached
            results[key] = records
            print(f"  cached {index}/{len(queries)} {query.name}: {len(records)} candidates", file=sys.stderr)
            continue
        html_text = search(query)
        records = parse_asco_member_directory_html(html_text)
        cache.put(key, query.name, html_text, records)
        results[key] = records
        print(f"  searched {index}/{len(queries)} {query.name}: {len(records)} candidates", file=sys.stderr)
        if delay:
            time.sleep(delay)
    return results


def run_browser_searches(args: argparse.Namespace, queries: list[matcher.QueryInvestigator], cache: LookupCache) -> dict[str, list[matcher.SourceInvestigator]]:
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "playwright is required. Install dependencies, then run: "
            ".venv/bin/python -m playwright install chromium"
        ) from exc

    args.profile_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            str(args.profile_dir),
            headless=False,
            args=["--disable-gpu"],
            viewport={"width": args.width, "height": args.height},
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(args.start_url, wait_until="domcontentloaded")
        print("\nLog in to ASCO myConnection and complete 2FA if needed.", file=sys.stderr)
        input("Press Enter here when the Member Directory search page is ready...")

        def search(query: matcher.QueryInvestigator) -> str:
            first, last = search_name_parts(query.name)
            fill_if_present(page, "#MainCopy_ctl06_FindFirstName", first, args.timeout_ms)
            fill_if_present(page, "#MainCopy_ctl06_FindLastName", last, args.timeout_ms)
            fill_if_present(page, "#MainCopy_ctl06_FindCompanyName", "", args.timeout_ms)
            fill_if_present(page, "#MainCopy_ctl06_EmailAddress", "", args.timeout_ms)
            click_find_members(page, args.timeout_ms, PlaywrightTimeoutError)
            page.wait_for_load_state("domcontentloaded", timeout=args.timeout_ms)
            return page.content()

        try:
            return lookup_queries(queries, cache, search, delay=args.delay)
        finally:
            context.close()


def fill_if_present(page: Any, selector: str, value: str, timeout_ms: int) -> None:
    locator = page.locator(selector)
    if locator.count():
        locator.first.fill(value, timeout=timeout_ms)


def click_find_members(page: Any, timeout_ms: int, timeout_error: type[Exception]) -> None:
    dismiss_member_overlay(page, timeout_error)
    button = page.locator("#MainCopy_ctl11_FindContacts")
    if not button.count():
        button = page.get_by_role("button", name="Find Members")
    try:
        button.first.click(timeout=timeout_ms)
    except timeout_error:
        dismiss_member_overlay(page, timeout_error)
        button.first.click(timeout=timeout_ms, force=True)


def dismiss_member_overlay(page: Any, timeout_error: type[Exception]) -> None:
    try:
        page.keyboard.press("Escape")
        page.locator(".ui-widget-overlay").first.wait_for(state="hidden", timeout=1000)
    except timeout_error:
        pass


def selected_organization(record: matcher.SourceInvestigator | None) -> str:
    if not record:
        return ""
    return next((value for value in record.organizations if clean_cell(value)), "")


def selected_location(record: matcher.SourceInvestigator | None) -> str:
    if not record:
        return ""
    return ", ".join(part for part in (record.city, record.subdivision, record.country) if clean_cell(part))


def profile_url(record: matcher.SourceInvestigator | None) -> str:
    if not record:
        return ""
    return clean_cell(record.metadata.get("profile_url"))


def combine_emails(*values: str) -> str:
    emails: list[str] = []
    seen: set[str] = set()
    for value in values:
        for email_value in re.split(r";|,", clean_cell(value)):
            cleaned = email_value.strip()
            key = cleaned.casefold()
            if not cleaned or key in seen:
                continue
            seen.add(key)
            emails.append(cleaned)
    return "; ".join(emails)


def merge_asco_member_results(
    input_path: Path,
    out_path: Path,
    results_by_key: dict[str, list[matcher.SourceInvestigator]],
) -> int:
    try:
        from openpyxl import load_workbook
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: .venv/bin/pip install -r requirements.txt") from exc

    workbook = load_workbook(input_path)
    sheet = workbook.active
    headers = [cell.value for cell in sheet[1]]
    original_header_count = len(headers)
    columns = {normalized_header(value): index + 1 for index, value in enumerate(headers)}
    if "firstauthor" not in columns:
        raise ValueError(f"{input_path} must contain a first_author column")

    sheet.insert_cols(ALL_EMAIL_COLUMN_INDEX)
    all_email_header = sheet.cell(row=1, column=ALL_EMAIL_COLUMN_INDEX, value=ALL_EMAIL_COLUMN)
    all_email_header.font = Font(bold=True)

    columns = {
        normalized_header(sheet.cell(row=1, column=index).value): index
        for index in range(1, sheet.max_column + 1)
        if normalized_header(sheet.cell(row=1, column=index).value)
    }
    audit_start_column = max(original_header_count + 2, ALL_EMAIL_COLUMN_INDEX + 1)
    for offset, column in enumerate(ASCO_AUDIT_COLUMNS, start=audit_start_column):
        cell = sheet.cell(row=1, column=offset, value=column)
        cell.font = Font(bold=True)

    matched_count = 0
    for row_number in range(2, sheet.max_row + 1):
        query = query_from_sheet_row(sheet, row_number, columns)
        candidates = results_by_key.get(matcher.compact_key(query.name), [])
        decision = matcher.match_investigator(query, records_by_name(candidates))
        selected = decision.selected
        if decision.status == "matched_email":
            matched_count += 1
        asco_email = selected.email if selected else ""
        values = {
            "asco_member_email": asco_email,
            "asco_member_match_status": decision.status,
            "asco_member_candidate_count": len(decision.candidates),
            "asco_member_candidate_names": join_unique(record.source_name for record in decision.candidates),
            "asco_member_candidate_organizations": join_unique(
                selected_organization(record) for record in decision.candidates
            ),
            "asco_member_selected_name": selected.source_name if selected else "",
            "asco_member_selected_organization": selected_organization(selected),
            "asco_member_selected_location": selected_location(selected),
            "asco_member_profile_url": profile_url(selected),
            "asco_member_match_reason": decision.reason,
            "asco_member_match_warnings": "; ".join(decision.warnings),
            ALL_EMAIL_COLUMN: combine_emails(asco_email, cell_value(sheet, row_number, columns, "citelineemail")),
        }
        generated_cells = [(ALL_EMAIL_COLUMN_INDEX, ALL_EMAIL_COLUMN)] + list(
            enumerate(ASCO_AUDIT_COLUMNS, start=audit_start_column)
        )
        for offset, column in generated_cells:
            target = sheet.cell(row=row_number, column=offset, value=values[column])
            alignment = copy.copy(target.alignment)
            alignment.wrap_text = True
            alignment.vertical = "top"
            target.alignment = alignment

    sheet.auto_filter.ref = sheet.dimensions
    if not excel_formatting.collapse_columns_after_header(sheet, "title"):
        diagnostic_start = ALL_EMAIL_COLUMN_INDEX + 1
        diagnostic_end = sheet.max_column
        if diagnostic_start <= diagnostic_end:
            start_letter = get_column_letter(diagnostic_start)
            end_letter = get_column_letter(diagnostic_end)
            collapsed_letter = get_column_letter(diagnostic_end + 1)
            sheet.column_dimensions.group(start_letter, end_letter, outline_level=1, hidden=True)
            sheet.column_dimensions[collapsed_letter].collapsed = True
            sheet.sheet_properties.outlinePr.summaryRight = True
        make_columns_visible(sheet, 1, ALL_EMAIL_COLUMN_INDEX, get_column_letter)
    excel_formatting.set_standard_row_heights(sheet)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(out_path)
    return matched_count


def make_columns_visible(sheet: Any, start: int, end: int, get_column_letter: Callable[[int], str]) -> None:
    for index in range(start, end + 1):
        dimension = sheet.column_dimensions[get_column_letter(index)]
        dimension.hidden = False
        dimension.outlineLevel = 0
        dimension.collapsed = False
        dimension.min = index
        dimension.max = index


def query_from_sheet_row(sheet: Any, row_number: int, columns: dict[str, int]) -> matcher.QueryInvestigator:
    country = cell_value(sheet, row_number, columns, "firstauthorcountry")
    affiliation = cell_value(sheet, row_number, columns, "firstauthoraffiliation")
    location = cell_value(sheet, row_number, columns, "firstauthorlocation")
    return matcher.QueryInvestigator(
        name=cell_value(sheet, row_number, columns, "firstauthor"),
        country=country,
        affiliation=affiliation,
        location=location,
        subdivision=matcher.infer_subdivision(location or affiliation, country),
    )


def cell_value(sheet: Any, row_number: int, columns: dict[str, int], column: str) -> str:
    index = columns.get(column)
    if not index:
        return ""
    return clean_cell(sheet.cell(row=row_number, column=index).value)


def join_unique(values: Iterable[str], limit: int = 5) -> str:
    return " | ".join(unique_values(values)[:limit])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Citeline-enriched outreach workbook")
    parser.add_argument("--out", type=Path, required=True, help="Output workbook with ASCO/member emails")
    parser.add_argument("--profile-dir", type=Path, default=Path("data/asco_member/playwright_profile"))
    parser.add_argument("--cache-db", type=Path, default=Path("data/asco_member/asco_member_lookup.sqlite"))
    parser.add_argument("--start-url", default=DEFAULT_START_URL)
    parser.add_argument("--max-names", type=int, help="Limit unique names for a smoke test")
    parser.add_argument("--delay", type=float, default=0.5, help="Small delay between uncached searches")
    parser.add_argument("--timeout-ms", type=int, default=10000, help="Playwright selector timeout")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=900)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    cache = LookupCache(args.cache_db)
    try:
        queries, _ = read_unique_queries(args.input, max_names=args.max_names)
        print(f"Prepared {len(queries)} unique ASCO member-directory search names", file=sys.stderr)
        results_by_key = run_browser_searches(args, queries, cache)
        count = merge_asco_member_results(args.input, args.out, results_by_key)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        cache.close()
    print(f"Wrote {args.out} with {count} rows matched to a unique ASCO member email", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
