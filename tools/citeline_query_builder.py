#!/usr/bin/env python3
"""Build a supervised Citeline SiteTrove investigator query from early-author workbook rows."""

from __future__ import annotations

import argparse
import csv
import math
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import citeline_aliases


DEFAULT_START_URL = "https://clinicalintelligence.citeline.com/investigators/results"
DEFAULT_BATCH_SIZE = 100
DEFAULT_BROWSER_CHANNEL = "chrome"
DEFAULT_PROFILE_DIR = Path("data/citeline/playwright_profile")
DEFAULT_VIEWPORT_WIDTH = 1440
DEFAULT_VIEWPORT_HEIGHT = 900
SPINNER_APPEAR_TIMEOUT_MS = 15000
CLEAR_SPINNER_APPEAR_TIMEOUT_MS = 2000
SPINNER_GONE_TIMEOUT_MS = 300000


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


def split_batches(names: list[SearchName], batch_size: int) -> list[list[SearchName]]:
    if batch_size <= 0:
        raise ValueError("--batch-size must be greater than zero")
    return [names[index : index + batch_size] for index in range(0, len(names), batch_size)]


def selected_batches(
    names: list[SearchName],
    batch_size: int,
    batch_start: int = 1,
    batch_limit: int | None = None,
) -> list[tuple[int, list[SearchName]]]:
    if batch_start < 1:
        raise ValueError("--batch-start is 1-based and must be greater than zero")
    if batch_limit is not None and batch_limit < 1:
        raise ValueError("--batch-limit must be greater than zero")
    batches = split_batches(names, batch_size)
    start_index = batch_start - 1
    end_index = None if batch_limit is None else start_index + batch_limit
    return list(enumerate(batches[start_index:end_index], start=batch_start))


def write_batch_names_tsvs(names: list[SearchName], batch_size: int, directory: Path, prefix: str) -> int:
    batches = split_batches(names, batch_size)
    directory.mkdir(parents=True, exist_ok=True)
    width = max(3, len(str(len(batches))))
    for index, batch in enumerate(batches, start=1):
        write_names_tsv(batch, directory / f"{prefix}_{index:0{width}d}.tsv")
    return len(batches)


def bulk_upload_text(names: list[SearchName]) -> str:
    return "\n".join(item.name for item in names)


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
        launch_options: dict[str, Any] = {
            "accept_downloads": True,
            "headless": False,
            "args": ["--disable-gpu"],
            "viewport": {"width": DEFAULT_VIEWPORT_WIDTH, "height": DEFAULT_VIEWPORT_HEIGHT},
        }
        if args.browser_channel:
            launch_options["channel"] = args.browser_channel
        context = playwright.chromium.launch_persistent_context(str(args.profile_dir), **launch_options)
        page = context.pages[0] if context.pages else context.new_page()
        saved_downloads: list[Path] = []
        args.download_dir.mkdir(parents=True, exist_ok=True)
        page.on("download", lambda download: save_download(download, args.download_dir, saved_downloads))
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
            wait_for_loading_spinner(
                page,
                SPINNER_APPEAR_TIMEOUT_MS,
                SPINNER_GONE_TIMEOUT_MS,
                "after Oncology filter selection",
            )
            if has_oncology_filter(page, args.timeout_ms):
                print("Detected Oncology filter in Citeline; skipping manual filter confirmation.", file=sys.stderr)
            else:
                print(
                    "\nVerify the Citeline filters now. Expected: TA/Disease/Patient Segment = Oncology only.",
                    file=sys.stderr,
                )
                input("Press Enter here when the filters are correct...")
        else:
            print("Oncology filter automation was skipped.", file=sys.stderr)

        run_browser_batches(page, args, names)
        report_saved_downloads(saved_downloads)
        context.close()


def run_browser_batches(
    page: Any,
    args: argparse.Namespace,
    names: list[SearchName],
) -> None:
    batches = selected_batches(names, args.batch_size, args.batch_start, args.batch_limit)
    total_batches = math.ceil(len(names) / args.batch_size) if names else 0
    if not batches:
        print("\nNo batches selected.", file=sys.stderr)
        input("Press Enter here to close the Playwright browser session...")
        return

    print(
        f"\nRunning {len(batches)} selected batch(es) of {args.batch_size} names "
        f"from {len(names)} total names.",
        file=sys.stderr,
    )
    for batch_number, batch in batches:
        first_name_index = (batch_number - 1) * args.batch_size + 1
        last_name_index = first_name_index + len(batch) - 1
        print(
            f"\nBatch {batch_number}/{total_batches}: names {first_name_index}-{last_name_index} "
            f"({len(batch)} names)",
            file=sys.stderr,
        )
        select_investigator_all_names_with_manual_retry(page, args.timeout_ms)
        bulk_upload_investigator_names_with_manual_fallback(page, batch, args.timeout_ms)
        wait_for_loading_spinner(page, SPINNER_APPEAR_TIMEOUT_MS, SPINNER_GONE_TIMEOUT_MS, "after name entry")

        print(
            "Export this batch from Citeline with all columns. "
            "Use a filename such as "
            f"{args.export_prefix}_{batch_number:03d}.xlsx.",
            file=sys.stderr,
        )
        auto_export_all_columns_with_manual_fallback(page, args.timeout_ms, args.export_timeout_ms)

        if batch_number != batches[-1][0]:
            clear_investigator_name_set_with_manual_fallback(page, args.timeout_ms)
            wait_for_loading_spinner(
                page,
                CLEAR_SPINNER_APPEAR_TIMEOUT_MS,
                SPINNER_GONE_TIMEOUT_MS,
                "after clearing Investigator All Names",
            )

    print(
        "\nSelected batches are done. Combine the downloaded Citeline workbooks, then run "
        "tools/citeline_merge_emails.py as usual.",
        file=sys.stderr,
    )
    input("Press Enter here to close the Playwright browser session...")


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


def has_oncology_filter(page: Any, timeout_ms: int) -> bool:
    try:
        page.locator("span.value").filter(has_text=re.compile(r"^\s*Oncology\s*$")).first.wait_for(timeout=timeout_ms)
        return True
    except Exception:
        return False


def investigator_all_names_button(page: Any) -> Any:
    return page.locator("button.text-filter-button").filter(has_text=re.compile(r"Investigator All Names")).first


def investigator_all_names_input_panel(page: Any) -> Any:
    return page.locator("span.user-import button.user-import-button, button.user-import-button, input.text-filter-input#text-filter")


def wait_for_investigator_all_names_input_panel(page: Any, timeout_ms: int) -> None:
    investigator_all_names_input_panel(page).first.wait_for(state="visible", timeout=timeout_ms)


def ensure_query_panel_open(page: Any, timeout_ms: int) -> None:
    button = investigator_all_names_button(page)
    try:
        button.wait_for(state="visible", timeout=min(timeout_ms, 1000))
        return
    except Exception:
        pass

    click_first_available(
        page,
        [
            page.get_by_role("link", name=re.compile(r"^Query$", re.IGNORECASE)),
            page.get_by_role("button", name=re.compile(r"^Query$", re.IGNORECASE)),
            page.get_by_text(re.compile(r"^Query$", re.IGNORECASE)),
        ],
        timeout_ms,
    )
    button.wait_for(state="visible", timeout=timeout_ms)


def select_investigator_all_names(page: Any, timeout_ms: int) -> None:
    ensure_query_panel_open(page, timeout_ms)
    button = investigator_all_names_button(page)
    last_error: Exception | None = None
    for click_action in (
        lambda: button.click(timeout=timeout_ms),
        lambda: button.click(timeout=timeout_ms, force=True),
        lambda: button.evaluate("(element) => element.click()", timeout=timeout_ms),
    ):
        try:
            click_action()
            wait_for_investigator_all_names_input_panel(page, timeout_ms)
            return
        except Exception as exc:
            last_error = exc
    if last_error:
        raise last_error
    raise RuntimeError("Could not open Investigator All Names input panel")


def select_investigator_all_names_with_manual_retry(page: Any, timeout_ms: int) -> None:
    try:
        select_investigator_all_names(page, timeout_ms)
    except Exception as exc:
        print("\nCould not open Investigator All Names automatically.", file=sys.stderr)
        print(f"Reason: {exc}", file=sys.stderr)
        print(
            "Open or position the Citeline query panel so Investigator All Names is usable, "
            "then press Enter to retry.",
            file=sys.stderr,
        )
        input("Press Enter to retry Investigator All Names...")
        select_investigator_all_names(page, timeout_ms)


def bulk_upload_investigator_names(page: Any, names: list[SearchName], timeout_ms: int) -> None:
    text = bulk_upload_text(names)
    wait_for_investigator_all_names_input_panel(page, timeout_ms)
    click_first_available(
        page,
        [
            page.locator("span.user-import button.user-import-button"),
            page.locator("button.user-import-button"),
            page.get_by_role("button", name=re.compile(r"upload|import", re.IGNORECASE)),
        ],
        timeout_ms,
    )
    textarea = page.locator("textarea[placeholder*='Keyword']").last
    textarea.fill(text, timeout=timeout_ms)
    contains = page.locator("input.mdl-radio__button[name='operator'][value='contains']").last
    try:
        contains.check(timeout=timeout_ms)
    except Exception:
        contains.click(timeout=timeout_ms, force=True)
    click_first_available(
        page,
        [
            page.locator("button.confirm").filter(has_text=re.compile(r"^Import$", re.IGNORECASE)),
            page.get_by_role("button", name=re.compile(r"^Import$", re.IGNORECASE)),
        ],
        timeout_ms,
    )
    page.locator('[data-testid="query-panel-filter"]').filter(has_text=names[0].name).first.wait_for(timeout=timeout_ms)


def bulk_upload_investigator_names_with_manual_fallback(page: Any, names: list[SearchName], timeout_ms: int) -> None:
    try:
        print(f"Bulk uploading {len(names)} Investigator All Names terms...", file=sys.stderr)
        bulk_upload_investigator_names(page, names, timeout_ms)
        print(f"  bulk uploaded {len(names)} names", file=sys.stderr)
    except Exception as exc:
        print("\nAutomatic bulk upload failed.", file=sys.stderr)
        print(f"Reason: {exc}", file=sys.stderr)
        print("Fix Citeline or import this batch manually in the browser, then continue.", file=sys.stderr)
        input("Press Enter here after the names have been imported...")


def wait_for_loading_spinner(page: Any, appear_timeout_ms: int, gone_timeout_ms: int, context: str) -> None:
    spinner = page.locator("div.mdl-spinner__circle:visible").first
    try:
        spinner.wait_for(state="visible", timeout=appear_timeout_ms)
        print(f"Detected Citeline loading spinner {context}; waiting for it to disappear...", file=sys.stderr)
    except Exception:
        print(
            f"No visible Citeline loading spinner detected {context} "
            f"within {appear_timeout_ms / 1000:g}s; continuing.",
            file=sys.stderr,
        )
        return
    try:
        spinner.wait_for(state="hidden", timeout=gone_timeout_ms)
        print("Citeline loading spinner disappeared.", file=sys.stderr)
    except Exception as exc:
        print(
            f"Citeline loading spinner did not disappear within {gone_timeout_ms / 1000:g}s: {exc}",
            file=sys.stderr,
        )
        print("Continuing anyway; use a fixed post-action wait if this is too early.", file=sys.stderr)


def click_first_available(page: Any, candidates: list[Any], timeout_ms: int) -> None:
    last_error: Exception | None = None
    for locator in candidates:
        try:
            locator.click(timeout=timeout_ms)
            return
        except Exception as exc:
            last_error = exc
        try:
            locator.click(timeout=timeout_ms, force=True)
            return
        except Exception as exc:
            last_error = exc
    if last_error:
        raise last_error
    raise RuntimeError("No click candidates were provided")


def choose_export_all_columns(page: Any, timeout_ms: int) -> None:
    selector = "input.mdl-radio__button[name='exportColumnOptions'][value='allColumns']"
    radio = page.locator(selector).last
    quick_timeout_ms = min(timeout_ms, 2000)
    last_error: Exception | None = None

    def continue_is_enabled() -> bool:
        try:
            return export_continue_button(page).is_enabled(timeout=500)
        except Exception:
            return False

    attempts = [
        (
            "native label click",
            lambda: radio.evaluate(
                """(element) => {
                    const label = element.closest("label")
                        || Array.from(document.querySelectorAll("label")).find((candidate) => candidate.htmlFor === element.id);
                    if (label) {
                        label.click();
                    } else {
                        element.click();
                    }
                }""",
                timeout=quick_timeout_ms,
            ),
        ),
        (
            "labeled control click",
            lambda: page.get_by_label(re.compile(r"^all columns$", re.IGNORECASE)).click(timeout=quick_timeout_ms),
        ),
        (
            "text click",
            lambda: page.get_by_text(re.compile(r"^all columns$", re.IGNORECASE)).click(timeout=quick_timeout_ms),
        ),
        ("radio check", lambda: radio.check(timeout=quick_timeout_ms)),
        (
            "role check",
            lambda: page.get_by_role("radio", name=re.compile(r"^all columns$", re.IGNORECASE)).check(
                timeout=quick_timeout_ms
            ),
        ),
    ]
    for _description, action in attempts:
        try:
            action()
            if continue_is_enabled():
                return
        except Exception as exc:
            last_error = exc

    try:
        radio.check(timeout=timeout_ms)
        return
    except Exception as exc:
        last_error = exc
    if last_error:
        raise last_error
    raise RuntimeError("Could not select All Columns in the Citeline export dialog")


def export_continue_button(page: Any) -> Any:
    return page.locator("button.confirm").filter(has_text=re.compile(r"^Continue$", re.IGNORECASE)).last


def wait_for_export_continue_enabled(page: Any, timeout_ms: int) -> None:
    button = export_continue_button(page)
    button.wait_for(state="visible", timeout=timeout_ms)
    deadline = time.monotonic() + (timeout_ms / 1000)
    while time.monotonic() < deadline:
        try:
            if button.is_enabled(timeout=1000):
                return
        except Exception:
            pass
        time.sleep(0.25)
    raise RuntimeError("Citeline export Continue button did not become enabled after selecting All Columns")


def auto_export_all_columns(page: Any, timeout_ms: int, export_timeout_ms: int) -> None:
    click_first_available(
        page,
        [
            page.locator("div.ResultsTableExport-component__wrapper button.export-button"),
            page.locator("button.export-button"),
            page.get_by_role("button", name=re.compile(r"\bexport\b", re.IGNORECASE)),
            page.get_by_text(re.compile(r"\bexport\b", re.IGNORECASE)),
        ],
        timeout_ms,
    )
    choose_export_all_columns(page, timeout_ms)
    wait_for_export_continue_enabled(page, timeout_ms)
    with page.expect_download(timeout=export_timeout_ms):
        click_first_available(
            page,
            [
                export_continue_button(page),
                page.get_by_role("button", name=re.compile(r"^continue$", re.IGNORECASE)),
                page.get_by_text(re.compile(r"^continue$", re.IGNORECASE)),
            ],
            timeout_ms,
        )

def auto_export_all_columns_with_manual_fallback(page: Any, timeout_ms: int, export_timeout_ms: int) -> None:
    try:
        print("Attempting automatic Citeline export with all columns...", file=sys.stderr)
        auto_export_all_columns(page, timeout_ms, export_timeout_ms)
        print("Citeline export download was detected.", file=sys.stderr)
    except Exception as exc:
        print("\nAutomatic Citeline export failed.", file=sys.stderr)
        print(f"Reason: {exc}", file=sys.stderr)
        print("Export this batch manually with all columns.", file=sys.stderr)
        input("Press Enter here after this batch export has downloaded...")


def clear_investigator_name_set(page: Any, timeout_ms: int) -> None:
    groups = page.locator('[data-testid="query-panel-group"]').filter(has_text=re.compile("Investigator All Names"))
    if groups.count() == 0:
        return
    last_error: Exception | None = None
    for _ in range(2):
        target = groups.last
        try:
            click_first_available(
                page,
                [
                    target.locator('button.group-remove[title="Remove group"]').last,
                    target.locator('button.group-remove').last,
                    target.get_by_role("button", name=re.compile(r"close|clear|remove|delete", re.IGNORECASE)),
                    target.locator('[aria-label*="Close" i]').last,
                    target.locator('[aria-label*="Remove" i]').last,
                    target.locator('[aria-label*="Delete" i]').last,
                    target.locator('button').last,
                ],
                timeout_ms,
            )
        except Exception as exc:
            last_error = exc
        if wait_for_investigator_group_removed(groups, timeout_ms):
            return
    if last_error:
        raise RuntimeError(f"Investigator All Names filter was still present after clear attempts: {last_error}")
    raise RuntimeError("Investigator All Names filter was still present after clear attempts")


def wait_for_investigator_group_removed(groups: Any, timeout_ms: int) -> bool:
    deadline = time.monotonic() + (timeout_ms / 1000)
    while time.monotonic() < deadline:
        try:
            if groups.count() == 0:
                return True
        except Exception:
            return True
        time.sleep(0.25)
    return False


def clear_investigator_name_set_with_manual_fallback(page: Any, timeout_ms: int) -> None:
    try:
        print("Attempting to clear the Investigator All Names set...", file=sys.stderr)
        clear_investigator_name_set(page, timeout_ms)
        print("Investigator All Names set cleared.", file=sys.stderr)
    except Exception as exc:
        print("\nAutomatic Investigator All Names clear failed.", file=sys.stderr)
        print(f"Reason: {exc}", file=sys.stderr)
        print("Remove the Investigator All Names set manually, leaving Oncology in place.", file=sys.stderr)
        input("Press Enter here when the query is ready for the next batch...")


def safe_filename(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", clean_cell(value))
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned or "citeline_download"


def unique_path(directory: Path, filename: str) -> Path:
    candidate = directory / filename
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    for index in range(2, 1000):
        numbered = directory / f"{stem}_{index}{suffix}"
        if not numbered.exists():
            return numbered
    raise RuntimeError(f"Could not choose a unique download path for {candidate}")


def save_download(download: Any, directory: Path, saved_downloads: list[Path]) -> None:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{timestamp}_{safe_filename(download.suggested_filename)}"
    target = unique_path(directory, filename)
    try:
        download.save_as(target)
        saved_downloads.append(target)
        print(f"Saved Citeline download: {target}", file=sys.stderr)
    except Exception as exc:
        print(f"Warning: could not save Citeline download {filename}: {exc}", file=sys.stderr)


def report_saved_downloads(saved_downloads: list[Path]) -> None:
    if not saved_downloads:
        return
    print("\nSaved download files:", file=sys.stderr)
    for path in saved_downloads:
        print(f"  {path}", file=sys.stderr)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--early-report", type=Path, required=True, help="Early-author workbook")
    parser.add_argument("--profile-dir", type=Path, default=DEFAULT_PROFILE_DIR)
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
    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help=f"Bulk upload names to Citeline in batches. Default: {DEFAULT_BATCH_SIZE}",
    )
    parser.add_argument("--batch-start", type=int, default=1, help="1-based batch number to start from")
    parser.add_argument("--batch-limit", type=int, help="Maximum number of batches to process")
    parser.add_argument(
        "--batch-names-dir",
        type=Path,
        help="Optional directory for per-batch TSV name files",
    )
    parser.add_argument("--batch-names-prefix", default="citeline_names_batch")
    parser.add_argument("--export-prefix", help="Downloaded export filename prefix. Default: citeline-<batch-size>")
    parser.add_argument(
        "--download-dir",
        type=Path,
        help="Directory where Playwright download events are copied. Default: <early-report directory>/download",
    )
    parser.add_argument(
        "--export-timeout-ms",
        type=int,
        default=900000,
        help="Maximum time to wait for an automatic Citeline export download",
    )
    parser.add_argument("--timeout-ms", type=int, default=8000, help="Playwright selector timeout")
    parser.add_argument(
        "--browser-channel",
        default=DEFAULT_BROWSER_CHANNEL,
        help=f"Playwright browser channel. Default: {DEFAULT_BROWSER_CHANNEL}",
    )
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
        if args.export_prefix is None:
            args.export_prefix = f"citeline-{args.batch_size}"
        if args.download_dir is None:
            args.download_dir = args.early_report.parent / "download"
        names = read_early_report_names(args.early_report, args.alias_file, not args.no_aliases)
        if args.max_names is not None:
            names = names[: args.max_names]
        if args.names_out:
            write_names_tsv(names, args.names_out)
        if args.batch_names_dir:
            if not args.batch_size:
                raise ValueError("--batch-names-dir requires --batch-size")
            count = write_batch_names_tsvs(names, args.batch_size, args.batch_names_dir, args.batch_names_prefix)
            print(f"Wrote {count} batch name TSV file(s) to {args.batch_names_dir}", file=sys.stderr)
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
