#!/usr/bin/env python3
"""Build a supervised Citeline SiteTrove investigator query from early-author workbook rows."""

from __future__ import annotations

import argparse
import csv
import math
import re
import sys
from collections.abc import Sequence
from collections import Counter
from dataclasses import dataclass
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


@dataclass(frozen=True)
class CitelineBatch:
    number: int
    names: tuple[SearchName, ...]


@dataclass(frozen=True)
class CitelineRunConfig:
    profile_dir: Path
    download_dir: Path
    export_prefix: str
    start_url: str
    browser_channel: str | None
    batch_size: int
    timeout_ms: int
    export_timeout_ms: int
    oncology_filter: bool


def clean_cell(value: Any) -> str:
    return str(value or "").strip()


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def run_config_from_args(args: argparse.Namespace) -> CitelineRunConfig:
    """Resolve browser workflow configuration from parsed CLI arguments."""

    export_prefix = (
        f"citeline-{args.batch_size}"
        if args.export_prefix is None
        else args.export_prefix
    )
    if not clean_cell(export_prefix):
        raise ValueError("--export-prefix must not be empty")
    download_dir = args.download_dir or args.early_report.parent / "download"
    return CitelineRunConfig(
        profile_dir=args.profile_dir,
        download_dir=download_dir,
        export_prefix=export_prefix,
        start_url=args.start_url,
        browser_channel=args.browser_channel,
        batch_size=args.batch_size,
        timeout_ms=args.timeout_ms,
        export_timeout_ms=args.export_timeout_ms,
        oncology_filter=args.oncology_filter,
    )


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
    try:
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
    finally:
        workbook.close()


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


def build_batch_plan(
    names: list[SearchName],
    batch_size: int,
    batch_start: int = 1,
    batch_limit: int | None = None,
) -> tuple[CitelineBatch, ...]:
    return tuple(
        CitelineBatch(number=number, names=tuple(batch))
        for number, batch in selected_batches(names, batch_size, batch_start, batch_limit)
    )


def write_batch_names_tsvs(names: list[SearchName], batch_size: int, directory: Path, prefix: str) -> int:
    batches = split_batches(names, batch_size)
    directory.mkdir(parents=True, exist_ok=True)
    width = max(3, len(str(len(batches))))
    for index, batch in enumerate(batches, start=1):
        write_names_tsv(batch, directory / f"{prefix}_{index:0{width}d}.tsv")
    return len(batches)


def bulk_upload_text(names: Sequence[SearchName]) -> str:
    return "\n".join(item.name for item in names)


def run_browser(
    config: CitelineRunConfig,
    batches: tuple[CitelineBatch, ...],
    total_name_count: int,
) -> None:
    try:
        from citeline_browser import CitelinePage, CitelineStateError, LoadingSpinnerTimeoutError
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "playwright is required. Install dependencies, then run: "
            ".venv/bin/python -m playwright install chromium"
        ) from exc

    recoverable_errors = (PlaywrightError, CitelineStateError, OSError)
    config.profile_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        launch_options: dict[str, Any] = {
            "accept_downloads": True,
            "headless": False,
            "args": ["--disable-gpu"],
            "viewport": {"width": DEFAULT_VIEWPORT_WIDTH, "height": DEFAULT_VIEWPORT_HEIGHT},
        }
        if config.browser_channel:
            launch_options["channel"] = config.browser_channel
        context = None
        saved_downloads: list[Path] = []
        config.download_dir.mkdir(parents=True, exist_ok=True)
        try:
            context = playwright.chromium.launch_persistent_context(
                str(config.profile_dir),
                **launch_options,
            )
            page = context.pages[0] if context.pages else context.new_page()
            ui = CitelinePage(page, config.timeout_ms)
            if config.start_url:
                page.goto(config.start_url, wait_until="domcontentloaded")

            print(
                "\nLog in if needed, open SiteTrove Query, and make sure the query builder is visible.",
                file=sys.stderr,
            )
            input("Press Enter here when the Citeline query page is ready...")

            if config.oncology_filter:
                try:
                    ui.add_oncology_filter()
                except PlaywrightError as exc:
                    print(
                        "\nCould not add the Oncology filter automatically. Please add "
                        "TA/Disease/Patient Segment = Oncology in Citeline.",
                        file=sys.stderr,
                    )
                    print(f"Reason: {exc}", file=sys.stderr)
                    input("Press Enter here after the Oncology filter has been added...")
                wait_for_loading_spinner_with_manual_fallback(
                    ui,
                    SPINNER_APPEAR_TIMEOUT_MS,
                    SPINNER_GONE_TIMEOUT_MS,
                    "after Oncology filter selection",
                    LoadingSpinnerTimeoutError,
                )
                if ui.has_oncology_filter():
                    print(
                        "Detected Oncology filter in Citeline; skipping manual filter confirmation.",
                        file=sys.stderr,
                    )
                else:
                    print(
                        "\nVerify the Citeline filters now. Expected: "
                        "TA/Disease/Patient Segment = Oncology only.",
                        file=sys.stderr,
                    )
                    input("Press Enter here when the filters are correct...")
            else:
                print("Oncology filter automation was skipped.", file=sys.stderr)

            run_browser_batches(
                ui,
                config,
                batches,
                total_name_count,
                saved_downloads,
                recoverable_errors,
                LoadingSpinnerTimeoutError,
            )
        finally:
            report_saved_downloads(saved_downloads)
            if context is not None:
                context.close()


def run_browser_batches(
    ui: Any,
    config: CitelineRunConfig,
    batches: tuple[CitelineBatch, ...],
    total_name_count: int,
    saved_downloads: list[Path],
    recoverable_errors: tuple[type[Exception], ...],
    spinner_timeout_error: type[Exception],
) -> None:
    total_batches = math.ceil(total_name_count / config.batch_size) if total_name_count else 0
    if not batches:
        raise ValueError("No Citeline batches were selected")

    print(
        f"\nRunning {len(batches)} selected batch(es) of {config.batch_size} names "
        f"from {total_name_count} total names.",
        file=sys.stderr,
    )
    ensure_query_panel_open_with_manual_retry(ui, recoverable_errors)
    clear_investigator_name_set_with_manual_fallback(ui, recoverable_errors)
    wait_for_loading_spinner_with_manual_fallback(
        ui,
        CLEAR_SPINNER_APPEAR_TIMEOUT_MS,
        SPINNER_GONE_TIMEOUT_MS,
        "after clearing any pre-existing Investigator All Names group",
        spinner_timeout_error,
    )
    for batch in batches:
        first_name_index = (batch.number - 1) * config.batch_size + 1
        last_name_index = first_name_index + len(batch.names) - 1
        print(
            f"\nBatch {batch.number}/{total_batches}: names {first_name_index}-{last_name_index} "
            f"({len(batch.names)} names)",
            file=sys.stderr,
        )
        select_investigator_all_names_with_manual_retry(ui, recoverable_errors)
        bulk_upload_investigator_names_with_manual_fallback(ui, batch.names, recoverable_errors)
        wait_for_loading_spinner_with_manual_fallback(
            ui,
            SPINNER_APPEAR_TIMEOUT_MS,
            SPINNER_GONE_TIMEOUT_MS,
            "after name entry",
            spinner_timeout_error,
        )

        print(
            f"Exporting this batch with all columns as "
            f"{config.export_prefix}_{batch.number:03d}.xlsx.",
            file=sys.stderr,
        )
        export_all_columns_with_manual_fallback(
            ui,
            config.export_timeout_ms,
            config.download_dir,
            config.export_prefix,
            batch.number,
            saved_downloads,
            recoverable_errors,
        )

        clear_investigator_name_set_with_manual_fallback(ui, recoverable_errors)
        wait_for_loading_spinner_with_manual_fallback(
            ui,
            CLEAR_SPINNER_APPEAR_TIMEOUT_MS,
            SPINNER_GONE_TIMEOUT_MS,
            "after clearing Investigator All Names",
            spinner_timeout_error,
        )

    print(
        "\nSelected batches are done. Combine the downloaded Citeline workbooks, then run "
        "tools/citeline_merge_emails.py as usual.",
        file=sys.stderr,
    )
    input("Press Enter here to close the Playwright browser session...")


def ensure_query_panel_open_with_manual_retry(
    ui: Any,
    recoverable_errors: tuple[type[Exception], ...],
) -> None:
    try:
        ui.ensure_query_panel_open()
    except recoverable_errors as exc:
        print("\nCould not open the Citeline query panel automatically.", file=sys.stderr)
        print(f"Reason: {exc}", file=sys.stderr)
        input("Open the Query panel, then press Enter here to verify it...")
        ui.ensure_query_panel_open()


def select_investigator_all_names_with_manual_retry(
    ui: Any,
    recoverable_errors: tuple[type[Exception], ...],
) -> None:
    try:
        ui.open_investigator_all_names()
    except recoverable_errors as exc:
        print("\nCould not open Investigator All Names automatically.", file=sys.stderr)
        print(f"Reason: {exc}", file=sys.stderr)
        print(
            "Open the Citeline query panel and select Investigator All Names, "
            "then press Enter to verify the bulk upload control.",
            file=sys.stderr,
        )
        input("Press Enter here when Investigator All Names is open...")
        ui.investigator_all_names_input_panel().wait_for(
            state="visible",
            timeout=ui.timeout_ms,
        )


def bulk_upload_investigator_names_with_manual_fallback(
    ui: Any,
    names: tuple[SearchName, ...],
    recoverable_errors: tuple[type[Exception], ...],
) -> None:
    if not names:
        raise ValueError("Cannot upload an empty Investigator All Names batch")
    try:
        print(f"Bulk uploading {len(names)} Investigator All Names terms...", file=sys.stderr)
        ui.upload_investigator_names(bulk_upload_text(names), names[0].name)
        print(f"  bulk uploaded {len(names)} names", file=sys.stderr)
    except recoverable_errors as exc:
        print("\nAutomatic bulk upload failed.", file=sys.stderr)
        print(f"Reason: {exc}", file=sys.stderr)
        print("Import this batch manually in the browser, then continue.", file=sys.stderr)
        input("Press Enter here after the names have been imported...")
        ui.wait_for_uploaded_investigator_names(names[0].name)


def wait_for_loading_spinner_with_manual_fallback(
    ui: Any,
    appear_timeout_ms: int,
    gone_timeout_ms: int,
    context: str,
    spinner_timeout_error: type[Exception],
) -> None:
    try:
        spinner_detected = ui.wait_for_loading_spinner(
            appear_timeout_ms,
            gone_timeout_ms,
            context,
        )
        if spinner_detected:
            print(
                f"Citeline loading spinner {context} disappeared.",
                file=sys.stderr,
            )
        else:
            print(
                f"No visible Citeline loading spinner detected {context} "
                f"within {appear_timeout_ms / 1000:g}s; continuing.",
                file=sys.stderr,
            )
    except spinner_timeout_error as exc:
        print(f"\n{exc}.", file=sys.stderr)
        print(
            "Do not continue while Citeline is still loading. Wait for the spinner to clear; "
            "if it remains stuck, stop this run and retry with a smaller batch.",
            file=sys.stderr,
        )
        input("Press Enter here after the Citeline spinner has cleared...")
        ui.verify_loading_spinner_gone(context)


def export_all_columns_with_manual_fallback(
    ui: Any,
    export_timeout_ms: int,
    download_dir: Path,
    export_prefix: str,
    batch_number: int,
    saved_downloads: list[Path],
    recoverable_errors: tuple[type[Exception], ...],
) -> Path:
    try:
        print("Attempting automatic Citeline export with all columns...", file=sys.stderr)
        download = ui.export_all_columns(export_timeout_ms)
        target = save_batch_download(download, download_dir, export_prefix, batch_number, saved_downloads)
        print("Citeline export download was saved.", file=sys.stderr)
        return target
    except recoverable_errors as exc:
        print("\nAutomatic Citeline export failed.", file=sys.stderr)
        print(f"Reason: {exc}", file=sys.stderr)
        print(
            "Export this batch manually with all columns. The download must complete before continuing.",
            file=sys.stderr,
        )

    try:
        download = ui.capture_manual_download(
            lambda: input("Press Enter here after this batch export has downloaded..."),
            export_timeout_ms,
        )
        return save_batch_download(
            download,
            download_dir,
            export_prefix,
            batch_number,
            saved_downloads,
        )
    except recoverable_errors as exc:
        raise RuntimeError(f"Manual Citeline export was not captured and saved: {exc}") from exc


def clear_investigator_name_set_with_manual_fallback(
    ui: Any,
    recoverable_errors: tuple[type[Exception], ...],
) -> None:
    try:
        print("Attempting to clear the Investigator All Names set...", file=sys.stderr)
        ui.clear_investigator_name_set()
        print("Investigator All Names set cleared.", file=sys.stderr)
    except recoverable_errors as exc:
        print("\nAutomatic Investigator All Names clear failed.", file=sys.stderr)
        print(f"Reason: {exc}", file=sys.stderr)
        print("Remove the Investigator All Names set manually, leaving Oncology in place.", file=sys.stderr)
        input("Press Enter here when the query is ready for the next batch...")
        if not ui.wait_for_investigator_group_removed():
            raise RuntimeError("Investigator All Names set is still present after manual clear")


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


def batch_export_filename(export_prefix: str, batch_number: int, suggested_filename: str) -> str:
    suffix = Path(safe_filename(suggested_filename)).suffix or ".xlsx"
    return f"{safe_filename(export_prefix)}_{batch_number:03d}{suffix}"


def save_batch_download(
    download: Any,
    directory: Path,
    export_prefix: str,
    batch_number: int,
    saved_downloads: list[Path],
) -> Path:
    filename = batch_export_filename(export_prefix, batch_number, download.suggested_filename)
    target = unique_path(directory, filename)
    download.save_as(target)
    saved_downloads.append(target)
    print(f"Saved Citeline download: {target}", file=sys.stderr)
    return target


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
    parser.add_argument("--max-names", type=positive_int, help="Limit names for a smoke test")
    parser.add_argument(
        "--batch-size",
        type=positive_int,
        default=DEFAULT_BATCH_SIZE,
        help=f"Bulk upload names to Citeline in batches. Default: {DEFAULT_BATCH_SIZE}",
    )
    parser.add_argument("--batch-start", type=positive_int, default=1, help="1-based batch number to start from")
    parser.add_argument("--batch-limit", type=positive_int, help="Maximum number of batches to process")
    parser.add_argument(
        "--batch-names-dir",
        type=Path,
        help="Optional directory for per-batch TSV name files",
    )
    parser.add_argument("--batch-names-prefix", default="citeline_names_batch")
    parser.add_argument("--export-prefix", help="Saved export filename prefix. Default: citeline-<batch-size>")
    parser.add_argument(
        "--download-dir",
        type=Path,
        help="Directory where exported files are saved. Default: <early-report directory>/download",
    )
    parser.add_argument(
        "--export-timeout-ms",
        type=positive_int,
        default=900000,
        help="Maximum time to wait for an automatic Citeline export download",
    )
    parser.add_argument("--timeout-ms", type=positive_int, default=8000, help="Playwright selector timeout")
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
        config = run_config_from_args(args)
        names = read_early_report_names(args.early_report, args.alias_file, not args.no_aliases)
        if args.max_names is not None:
            names = names[: args.max_names]
        batches = build_batch_plan(names, args.batch_size, args.batch_start, args.batch_limit)
        if not args.dry_run and not batches:
            raise ValueError(
                f"No Citeline batches selected from {len(names)} prepared names; "
                "check --batch-start and the early report"
            )
        if args.names_out:
            write_names_tsv(names, args.names_out)
        if args.batch_names_dir:
            count = write_batch_names_tsvs(names, args.batch_size, args.batch_names_dir, args.batch_names_prefix)
            print(f"Wrote {count} batch name TSV file(s) to {args.batch_names_dir}", file=sys.stderr)
        print(f"Prepared {len(names)} unique Citeline investigator search names", file=sys.stderr)
        if args.dry_run:
            for item in names:
                print(item.name)
            return 0
        run_browser(config, batches, len(names))
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
