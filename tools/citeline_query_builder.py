#!/usr/bin/env python3
"""Build a supervised Citeline SiteTrove investigator query from early-author workbook rows."""

from __future__ import annotations

import argparse
import csv
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import citeline_aliases


DEFAULT_START_URL = "https://clinicalintelligence.citeline.com/investigators/results"


@dataclass(frozen=True)
class SearchName:
    name: str
    row_count: int


def clean_cell(value: Any) -> str:
    return str(value or "").strip()


def header_map(headers: list[Any]) -> dict[str, int]:
    return {clean_cell(value).casefold(): index for index, value in enumerate(headers)}


def add_search_name(value: str, counts: Counter[str], order: list[str], row_count: int = 1) -> None:
    if not value:
        return
    if value not in counts:
        order.append(value)
    counts[value] += row_count


def read_early_report_names(
    path: Path,
    alias_file: Path | None = citeline_aliases.DEFAULT_ALIAS_FILE,
    use_aliases: bool = True,
) -> list[SearchName]:
    """Return unique first-author display names in workbook order."""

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
        return []
    columns = header_map(headers)
    search_column = columns.get("paste_into_citeline")
    if search_column is None:
        raise ValueError(f"{path} must contain a paste_into_citeline column")

    aliases = citeline_aliases.load_aliases(alias_file, use_aliases)
    counts: Counter[str] = Counter()
    order: list[str] = []
    for row in rows:
        value = clean_cell(row[search_column] if search_column < len(row) else "")
        if not value:
            continue
        add_search_name(value, counts, order)
        for canonical_name in citeline_aliases.canonical_names_for(value, aliases):
            add_search_name(canonical_name, counts, order)
    return [SearchName(name=value, row_count=counts[value]) for value in order]


def write_names_tsv(names: list[SearchName], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["search_name", "early_report_row_count"], delimiter="\t")
        writer.writeheader()
        for item in names:
            writer.writerow({"search_name": item.name, "early_report_row_count": item.row_count})


def run_browser(args: argparse.Namespace, names: list[SearchName]) -> None:
    try:
        from playwright.sync_api import Error as PlaywrightError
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
        if args.start_url:
            page.goto(args.start_url, wait_until="domcontentloaded")

        print(
            "\nLog in if needed, open SiteTrove Query, and make sure the query builder is visible.",
            file=sys.stderr,
        )
        input("Press Enter here when the Citeline query page is ready...")

        if args.oncology_filter:
            if not try_add_oncology_filter(page, args.timeout_ms, PlaywrightTimeoutError, PlaywrightError):
                print(
                    "\nCould not add the Oncology filter automatically. Please add "
                    "TA/Disease/Patient Segment = Oncology in Citeline.",
                    file=sys.stderr,
                )
                input("Press Enter here after the Oncology filter has been added...")

        select_investigator_all_names(page, args.timeout_ms)
        print(f"Adding {len(names)} Investigator All Names terms...", file=sys.stderr)
        for index, item in enumerate(names, start=1):
            try:
                add_investigator_name(page, item.name, args.timeout_ms)
            except Exception as exc:
                print(f"\nStopped at {index}/{len(names)}: {item.name}", file=sys.stderr)
                print(f"Reason: {exc}", file=sys.stderr)
                print("Add this name manually or restore the Investigator All Names panel.", file=sys.stderr)
                input("Press Enter to retry this name...")
                select_investigator_all_names(page, args.timeout_ms)
                add_investigator_name(page, item.name, args.timeout_ms)
            if index % 10 == 0 or index == len(names):
                print(f"  added {index}/{len(names)} names", file=sys.stderr)
            if args.delay:
                time.sleep(args.delay)

        print(
            "\nQuery terms have been added. Review the result count, then use Citeline Export and select all columns.",
            file=sys.stderr,
        )
        input("Press Enter here to close the Playwright browser session...")
        context.close()


def try_add_oncology_filter(page: Any, timeout_ms: int, timeout_error: type[Exception], play_error: type[Exception]) -> bool:
    """Best-effort Citeline Oncology filter setup with manual fallback.

    These role/name selectors come from Playwright codegen on the live Citeline
    investigator results page. Login remains manual; this starts from the
    already authenticated/query-builder page.
    """

    try:
        page.get_by_role("button", name="TA / Disease / Patient Segment").click(timeout=timeout_ms)
        page.get_by_role("button", name="Oncology", exact=True).click(timeout=timeout_ms)
        return True
    except (timeout_error, play_error, AttributeError):
        return False


def select_investigator_all_names(page: Any, timeout_ms: int) -> None:
    page.get_by_role("button", name="Investigator All Names").click(timeout=timeout_ms)


def add_investigator_name(page: Any, name: str, timeout_ms: int) -> None:
    search_box = page.get_by_role("textbox", name="Search Investigator All Names")
    search_box.fill(name, timeout=timeout_ms)
    page.get_by_role("button", name="Add", exact=True).click(timeout=timeout_ms)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--early-report", type=Path, required=True, help="Early-author workbook")
    parser.add_argument("--profile-dir", type=Path, default=Path("data/citeline/playwright_profile"))
    parser.add_argument("--names-out", type=Path, help="Optional TSV of Citeline search names")
    parser.add_argument(
        "--alias-file",
        type=Path,
        default=citeline_aliases.DEFAULT_ALIAS_FILE,
        help="TSV with meeting_name and citeline_name columns",
    )
    parser.add_argument("--no-aliases", action="store_true", help="Do not add curated Citeline name aliases")
    parser.add_argument("--dry-run", action="store_true", help="Write/print names only; do not open Citeline")
    parser.add_argument("--start-url", default=DEFAULT_START_URL, help="Initial Citeline URL; use '' to open blank")
    parser.add_argument("--max-names", type=int, help="Limit names for a smoke test")
    parser.add_argument("--delay", type=float, default=0.15, help="Small delay between adding names")
    parser.add_argument("--timeout-ms", type=int, default=8000, help="Playwright selector timeout")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=900)
    parser.add_argument(
        "--skip-oncology-filter",
        dest="oncology_filter",
        action="store_false",
        help="Do not attempt to add TA/Disease/Patient Segment = Oncology",
    )
    parser.set_defaults(oncology_filter=True)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        names = read_early_report_names(args.early_report, args.alias_file, not args.no_aliases)
        if args.max_names is not None:
            names = names[: args.max_names]
        if args.names_out:
            write_names_tsv(names, args.names_out)
        print(f"Prepared {len(names)} unique Citeline investigator search names", file=sys.stderr)
        if args.dry_run:
            for item in names:
                print(item.name)
            return 0
        run_browser(args, names)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
