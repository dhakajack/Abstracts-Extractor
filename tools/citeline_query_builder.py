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
            "viewport": {"width": args.width, "height": args.height},
        }
        if args.browser_channel:
            launch_options["channel"] = args.browser_channel
        context = playwright.chromium.launch_persistent_context(str(args.profile_dir), **launch_options)
        page = context.pages[0] if context.pages else context.new_page()
        saved_downloads: list[Path] = []
        if args.capture_downloads:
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
            if args.wait_for_spinner_after_oncology:
                wait_for_loading_spinner(
                    page,
                    args.spinner_appear_timeout_ms,
                    args.spinner_gone_timeout_ms,
                    "after Oncology filter selection",
                )
        elif args.confirm_filters:
            print(
                "\nOncology filter automation was skipped. Add or verify "
                "TA/Disease/Patient Segment = Oncology in Citeline.",
                file=sys.stderr,
            )

        if args.confirm_filters:
            if has_oncology_filter(page, args.timeout_ms):
                print("Detected Oncology filter in Citeline; skipping manual filter confirmation.", file=sys.stderr)
            else:
                print(
                    "\nVerify the Citeline filters now. Expected: TA/Disease/Patient Segment = Oncology only.",
                    file=sys.stderr,
                )
                input("Press Enter here when the filters are correct...")

        if args.batch_size:
            run_browser_batches(page, args, names, PlaywrightTimeoutError, PlaywrightError)
            report_saved_downloads(saved_downloads)
            context.close()
            return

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
        report_saved_downloads(saved_downloads)
        context.close()


def run_browser_batches(
    page: Any,
    args: argparse.Namespace,
    names: list[SearchName],
    timeout_error: type[Exception],
    play_error: type[Exception],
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
        focus_page_for_query_input(page, args.focus_x, args.focus_y, args.focus_delay, args.focus_escape)
        select_investigator_all_names_with_manual_retry(page, args.timeout_ms)
        if args.name_entry_mode == "bulk":
            bulk_upload_investigator_names_with_manual_fallback(page, batch, args.timeout_ms)
        else:
            add_investigator_names(
                page,
                batch,
                args.timeout_ms,
                args.delay,
                args.entry_retry_count,
                args.entry_retry_delay,
            )
        if args.post_entry_wait_seconds:
            print(
                f"Waiting {args.post_entry_wait_seconds:g}s after name entry before result/export handling...",
                file=sys.stderr,
            )
            time.sleep(args.post_entry_wait_seconds)
        if args.wait_for_spinner_after_entry:
            wait_for_loading_spinner(
                page,
                args.spinner_appear_timeout_ms,
                args.spinner_gone_timeout_ms,
                "after name entry",
            )
        if args.wait_for_results:
            if args.wait_for_url_settle:
                print(
                    f"Waiting for the Citeline URL to stop changing for {args.url_stable_ms / 1000:g} second(s)...",
                    file=sys.stderr,
                )
                if not wait_for_url_to_settle(
                    page,
                    args.url_stable_ms,
                    args.result_timeout_ms,
                    args.url_initial_change_timeout_ms,
                ):
                    print(
                        "The URL did not settle before the timeout. "
                        "Wait until Citeline results are ready before exporting.",
                        file=sys.stderr,
                    )
            result_text = wait_for_investigator_count(page, args.result_timeout_ms, timeout_error, play_error)
            if result_text:
                print(f"Citeline result count detected: {result_text}", file=sys.stderr)
            else:
                print(
                    "Could not detect a fresh investigator result count automatically. "
                    "Wait until Citeline results are ready before exporting.",
                    file=sys.stderr,
                )

        print(
            "Export this batch from Citeline with all columns. "
            "Use a filename such as "
            f"{args.export_prefix}_{batch_number:03d}.xlsx.",
            file=sys.stderr,
        )
        if args.auto_export:
            auto_export_all_columns_with_manual_fallback(page, args.timeout_ms, args.export_timeout_ms)
        else:
            input("Press Enter here after this batch export has downloaded...")
        if args.post_export_wait_seconds:
            print(f"Waiting {args.post_export_wait_seconds:g}s after export...", file=sys.stderr)
            time.sleep(args.post_export_wait_seconds)

        if batch_number != batches[-1][0]:
            if args.auto_clear_name_set:
                clear_investigator_name_set_with_manual_fallback(
                    page,
                    args.timeout_ms,
                    args.clear_set_x,
                    args.clear_set_y,
                )
                if args.wait_for_spinner_after_clear:
                    wait_for_loading_spinner(
                        page,
                        args.clear_spinner_appear_timeout_ms,
                        args.spinner_gone_timeout_ms,
                        "after clearing Investigator All Names",
                    )
            else:
                print(
                    "Remove the Investigator All Names set from the query by clicking its X, "
                    "then keep the Oncology filter in place. The query side panel may be open or closed.",
                    file=sys.stderr,
                )
                input("Press Enter here when the query is ready for the next batch...")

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


def add_investigator_name(page: Any, name: str, timeout_ms: int) -> None:
    try:
        page.locator("input.text-filter-input#text-filter").fill(name, timeout=timeout_ms)
    except Exception:
        page.get_by_role("textbox", name="Search Investigator All Names").fill(name, timeout=timeout_ms)
    click_first_available(
        page,
        [
            page.locator("button.text-filter-add"),
            page.get_by_role("button", name="Add", exact=True),
        ],
        timeout_ms,
    )


def focus_page_for_query_input(page: Any, x: int | None, y: int | None, delay: float, press_escape: bool) -> None:
    try:
        page.bring_to_front()
        if press_escape:
            page.keyboard.press("Escape")
        if x is not None and y is not None:
            page.mouse.click(x, y)
        if delay:
            time.sleep(delay)
    except Exception:
        return


def add_investigator_names(
    page: Any,
    names: list[SearchName],
    timeout_ms: int,
    delay: float,
    retry_count: int,
    retry_delay: float,
) -> None:
    print(f"Adding {len(names)} Investigator All Names terms...", file=sys.stderr)
    for index, item in enumerate(names, start=1):
        last_error: Exception | None = None
        for attempt in range(1, retry_count + 2):
            try:
                add_investigator_name(page, item.name, timeout_ms)
                last_error = None
                break
            except Exception as exc:
                last_error = exc
                if attempt <= retry_count:
                    print(
                        f"  retrying {item.name} after Citeline input miss "
                        f"({attempt}/{retry_count})...",
                        file=sys.stderr,
                    )
                    focus_page_for_query_input(page, None, None, retry_delay, False)
                    select_investigator_all_names_with_manual_retry(page, timeout_ms)
                    continue
        if last_error is not None:
            print(f"\nStopped at {index}/{len(names)} in this batch: {item.name}", file=sys.stderr)
            print(f"Reason: {last_error}", file=sys.stderr)
            print(
                "Click once in Citeline, make sure the query side panel is open, "
                "and restore the Investigator All Names panel if needed.",
                file=sys.stderr,
            )
            input("Press Enter to retry this name...")
            focus_page_for_query_input(page, None, None, 0, False)
            select_investigator_all_names(page, timeout_ms)
            add_investigator_name(page, item.name, timeout_ms)
        if index % 10 == 0 or index == len(names):
            print(f"  added {index}/{len(names)} names", file=sys.stderr)
        if delay:
            time.sleep(delay)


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


def wait_for_investigator_count(
    page: Any,
    timeout_ms: int,
    timeout_error: type[Exception],
    play_error: type[Exception],
) -> str:
    pattern = re.compile(r"\b\d[\d,]*\s+investigators?\b", re.IGNORECASE)
    try:
        locator = page.get_by_text(pattern).first
        locator.wait_for(timeout=timeout_ms)
        return clean_cell(locator.inner_text(timeout=5000))
    except (timeout_error, play_error, AttributeError):
        return ""


def wait_for_url_to_settle(page: Any, stable_ms: int, timeout_ms: int, initial_change_timeout_ms: int) -> bool:
    if stable_ms <= 0:
        return True
    start = time.monotonic()
    deadline = time.monotonic() + (timeout_ms / 1000)
    initial_change_deadline = time.monotonic() + (initial_change_timeout_ms / 1000)
    last_url = page.url
    saw_change = False
    while time.monotonic() < deadline and time.monotonic() < initial_change_deadline:
        time.sleep(0.5)
        current_url = page.url
        if current_url != last_url:
            last_url = current_url
            saw_change = True
            break
    if not saw_change:
        print(
            f"The URL did not change within {(time.monotonic() - start):.0f}s after names were added; "
            "waiting for result-count text instead.",
            file=sys.stderr,
        )
        return True

    stable_since = time.monotonic()
    while time.monotonic() < deadline:
        time.sleep(0.5)
        current_url = page.url
        if current_url != last_url:
            last_url = current_url
            stable_since = time.monotonic()
            continue
        if (time.monotonic() - stable_since) * 1000 >= stable_ms:
            print(
                f"Citeline URL observed changing, then stable for {stable_ms / 1000:g}s "
                f"after {(time.monotonic() - start):.0f}s.",
                file=sys.stderr,
            )
            return True
    return False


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


def clear_investigator_name_set(
    page: Any,
    timeout_ms: int,
    clear_set_x: int | None = None,
    clear_set_y: int | None = None,
) -> None:
    groups = page.locator('[data-testid="query-panel-group"]').filter(has_text=re.compile("Investigator All Names"))
    if groups.count() == 0:
        return
    filters = page.locator('[data-testid="query-panel-filter"]').filter(has_text=re.compile("Investigator All Names"))
    if filters.count() == 0:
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

        try:
            if clear_set_x is not None and clear_set_y is not None:
                page.mouse.click(clear_set_x, clear_set_y)
            else:
                target = filters.first
                box = target.bounding_box(timeout=timeout_ms)
                if box:
                    viewport = page.viewport_size or {}
                    set_x = viewport.get("width", 1440) - 40
                    page.mouse.click(set_x, box["y"] + 14)
        except Exception as exc:
            last_error = exc
        if wait_for_investigator_group_removed(groups, timeout_ms):
            return
    if last_error:
        raise RuntimeError(f"Investigator All Names filter was still present after clear attempts: {last_error}")
    raise RuntimeError("Investigator All Names filter was still present after clear attempts")


def wait_for_investigator_filter_removed(filters: Any, timeout_ms: int) -> bool:
    deadline = time.monotonic() + (timeout_ms / 1000)
    while time.monotonic() < deadline:
        try:
            if filters.count() == 0:
                return True
        except Exception:
            return True
        time.sleep(0.25)
    return False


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


def clear_investigator_name_set_with_manual_fallback(
    page: Any,
    timeout_ms: int,
    clear_set_x: int | None = None,
    clear_set_y: int | None = None,
) -> None:
    try:
        print("Attempting to clear the Investigator All Names set...", file=sys.stderr)
        clear_investigator_name_set(page, timeout_ms, clear_set_x, clear_set_y)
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
    parser.add_argument(
        "--batch-size",
        type=int,
        help="Add names to Citeline in batches, pausing for export and query reset after each batch",
    )
    parser.add_argument("--batch-start", type=int, default=1, help="1-based batch number to start from")
    parser.add_argument("--batch-limit", type=int, help="Maximum number of batches to process")
    parser.add_argument(
        "--batch-names-dir",
        type=Path,
        help="Optional directory for per-batch TSV name files",
    )
    parser.add_argument("--batch-names-prefix", default="citeline_names_batch")
    parser.add_argument("--export-prefix", default="citeline_export_batch")
    parser.add_argument(
        "--download-dir",
        type=Path,
        default=Path("data/citeline/downloads"),
        help="Directory where Playwright download events are copied before the browser closes",
    )
    parser.add_argument(
        "--no-capture-downloads",
        dest="capture_downloads",
        action="store_false",
        help="Do not copy Playwright download events into --download-dir",
    )
    parser.add_argument(
        "--no-wait-for-results",
        dest="wait_for_results",
        action="store_false",
        help="Do not wait for visible Citeline result-count text before the export prompt",
    )
    parser.add_argument(
        "--result-timeout-ms",
        type=int,
        default=300000,
        help="Maximum time to wait for Citeline result-count text in batch mode",
    )
    parser.add_argument(
        "--no-wait-for-url-settle",
        dest="wait_for_url_settle",
        action="store_false",
        help="Do not wait for the browser URL to stop changing before the result-count check",
    )
    parser.add_argument(
        "--wait-for-url-settle",
        dest="wait_for_url_settle",
        action="store_true",
        help="Wait for page.url to stop changing before the result-count check. Off by default.",
    )
    parser.add_argument(
        "--url-stable-ms",
        type=int,
        default=30000,
        help="How long the Citeline URL must remain unchanged before results are treated as settled",
    )
    parser.add_argument(
        "--entry-retry-count",
        type=int,
        default=2,
        help="Automatic retries for Citeline investigator-name entry before prompting manually",
    )
    parser.add_argument(
        "--entry-retry-delay",
        type=float,
        default=2.0,
        help="Delay before automatic Citeline name-entry retries",
    )
    parser.add_argument(
        "--name-entry-mode",
        choices=("bulk", "individual"),
        default="bulk",
        help="How to add batch names to Citeline. Default: bulk upload.",
    )
    parser.add_argument(
        "--post-entry-wait-seconds",
        type=float,
        default=0,
        help="Fixed wait after name entry before result/export handling",
    )
    parser.add_argument(
        "--wait-for-spinner-after-entry",
        action="store_true",
        help="Wait for Citeline's visible loading spinner to appear and disappear after name entry",
    )
    parser.add_argument(
        "--no-wait-for-spinner-after-oncology",
        dest="wait_for_spinner_after_oncology",
        action="store_false",
        help="Do not wait for Citeline's visible loading spinner after adding the Oncology filter",
    )
    parser.add_argument(
        "--no-wait-for-spinner-after-clear",
        dest="wait_for_spinner_after_clear",
        action="store_false",
        help="Do not wait for Citeline's visible loading spinner after clearing Investigator All Names",
    )
    parser.add_argument(
        "--clear-spinner-appear-timeout-ms",
        type=int,
        default=2000,
        help="How long to wait for the Citeline loading spinner to appear after clearing Investigator All Names",
    )
    parser.add_argument(
        "--spinner-appear-timeout-ms",
        type=int,
        default=15000,
        help="How long to wait for the Citeline loading spinner to appear after a query action",
    )
    parser.add_argument(
        "--spinner-gone-timeout-ms",
        type=int,
        default=300000,
        help="How long to wait for the Citeline loading spinner to disappear after it appears",
    )
    parser.add_argument(
        "--auto-export",
        action="store_true",
        help="Experimental: click Export, choose All Columns, click Continue, and wait for download",
    )
    parser.add_argument(
        "--export-timeout-ms",
        type=int,
        default=900000,
        help="Maximum time to wait for an automatic Citeline export download",
    )
    parser.add_argument(
        "--post-export-wait-seconds",
        type=float,
        default=0,
        help="Fixed wait after export/download before clearing names or starting the next batch",
    )
    parser.add_argument(
        "--auto-clear-name-set",
        action="store_true",
        help="Experimental: clear the Investigator All Names filter set between batches",
    )
    parser.add_argument("--clear-set-x", type=int, help="Optional viewport X coordinate for the set-level clear X")
    parser.add_argument("--clear-set-y", type=int, help="Optional viewport Y coordinate for the set-level clear X")
    parser.add_argument("--focus-x", type=int, help="Optional viewport X coordinate clicked before each batch")
    parser.add_argument("--focus-y", type=int, help="Optional viewport Y coordinate clicked before each batch")
    parser.add_argument("--focus-delay", type=float, default=0.5, help="Delay after refocusing the page")
    parser.add_argument(
        "--focus-escape",
        action="store_true",
        help="Press Escape before each batch. Off by default because Citeline may close the query side panel.",
    )
    parser.add_argument("--delay", type=float, default=0.15, help="Small delay between adding names")
    parser.add_argument("--timeout-ms", type=int, default=8000, help="Playwright selector timeout")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=900)
    parser.add_argument(
        "--browser-channel",
        help="Playwright browser channel, for example 'chrome' to use the system Chrome install",
    )
    parser.add_argument(
        "--skip-oncology-filter",
        dest="oncology_filter",
        action="store_false",
        help="Do not attempt to add TA/Disease/Patient Segment = Oncology",
    )
    parser.add_argument(
        "--no-confirm-filters",
        dest="confirm_filters",
        action="store_false",
        help="Do not pause after Oncology filter setup for manual filter verification",
    )
    parser.add_argument(
        "--url-initial-change-timeout-ms",
        type=int,
        default=90000,
        help="How long to wait for the Citeline URL to start changing after names are added",
    )
    parser.set_defaults(oncology_filter=True)
    parser.set_defaults(confirm_filters=True)
    parser.set_defaults(wait_for_results=True)
    parser.set_defaults(wait_for_url_settle=False)
    parser.set_defaults(capture_downloads=True)
    parser.set_defaults(wait_for_spinner_after_oncology=True)
    parser.set_defaults(wait_for_spinner_after_clear=True)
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
        if args.batch_names_dir:
            if not args.batch_size:
                raise ValueError("--batch-names-dir requires --batch-size")
            count = write_batch_names_tsvs(names, args.batch_size, args.batch_names_dir, args.batch_names_prefix)
            print(f"Wrote {count} batch name TSV file(s) to {args.batch_names_dir}", file=sys.stderr)
        if args.auto_export and not args.post_entry_wait_seconds and not args.wait_for_spinner_after_entry:
            print(
                "Warning: --auto-export is more reliable with --wait-for-spinner-after-entry "
                "or --post-entry-wait-seconds because Citeline can update results after "
                "the first result count appears.",
                file=sys.stderr,
            )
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
