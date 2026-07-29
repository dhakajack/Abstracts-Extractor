#!/usr/bin/env python3
"""Measure Citeline Investigator All Names bulk-upload spinner latency."""

from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import citeline_aliases
import citeline_query_builder as query


DEFAULT_LOG_OUT = Path("data/citeline/citeline_spinner_probe.tsv")
DEFAULT_INTERVAL_MINUTES = 15.0
DEFAULT_SPINNER_APPEAR_TIMEOUT_MS = query.SPINNER_APPEAR_TIMEOUT_MS
LOG_COLUMNS = (
    "started_at_local",
    "completed_at_local",
    "status",
    "batch_size",
    "batch_start",
    "spinner_seen",
    "elapsed_seconds",
    "timeout_seconds",
    "message",
)


@dataclass(frozen=True)
class ProbeConfig:
    profile_dir: Path
    log_out: Path
    start_url: str
    browser_channel: str | None
    batch_size: int
    batch_start: int
    interval_seconds: float
    timeout_ms: int
    spinner_appear_timeout_ms: int
    spinner_timeout_ms: int


@dataclass(frozen=True)
class ProbeResult:
    started_at_local: str
    completed_at_local: str
    status: str
    batch_size: int
    batch_start: int
    spinner_seen: bool
    elapsed_seconds: float | None
    timeout_seconds: float
    message: str


def positive_float(value: str) -> float:
    parsed = float(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def config_from_args(args: argparse.Namespace) -> ProbeConfig:
    return ProbeConfig(
        profile_dir=args.profile_dir,
        log_out=args.log_out,
        start_url=args.start_url,
        browser_channel=args.browser_channel,
        batch_size=args.batch_size,
        batch_start=args.batch_start,
        interval_seconds=args.interval_minutes * 60,
        timeout_ms=args.timeout_ms,
        spinner_appear_timeout_ms=args.spinner_appear_timeout_ms,
        spinner_timeout_ms=args.spinner_timeout_ms,
    )


def fixed_probe_batch(
    names: Sequence[query.SearchName],
    batch_size: int,
    batch_start: int,
) -> tuple[query.SearchName, ...]:
    batches = query.build_batch_plan(list(names), batch_size, batch_start, 1)
    if not batches:
        raise ValueError(
            f"No Citeline batch {batch_start} exists in {len(names)} prepared name(s)"
        )
    batch = batches[0].names
    if len(batch) != batch_size:
        raise ValueError(
            f"Citeline batch {batch_start} has {len(batch)} name(s); "
            f"the spinner probe requires exactly {batch_size}"
        )
    return batch


def probe_upload_text(names: Sequence[query.SearchName]) -> str:
    return query.bulk_upload_text(names)


def append_probe_result(path: Path, result: ProbeResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=LOG_COLUMNS, delimiter="\t")
        if write_header:
            writer.writeheader()
        writer.writerow(
            {
                "started_at_local": result.started_at_local,
                "completed_at_local": result.completed_at_local,
                "status": result.status,
                "batch_size": result.batch_size,
                "batch_start": result.batch_start,
                "spinner_seen": "true" if result.spinner_seen else "false",
                "elapsed_seconds": format_seconds(result.elapsed_seconds),
                "timeout_seconds": format_seconds(result.timeout_seconds),
                "message": result.message,
            }
        )


def format_seconds(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:.3f}"


def local_timestamp(clock: Callable[[], datetime] = datetime.now) -> str:
    return clock().astimezone().isoformat(timespec="seconds")


def is_spinner_visible(ui: Any, spinner_timeout_error: type[Exception]) -> bool:
    try:
        ui.verify_loading_spinner_gone("before spinner probe upload")
        return False
    except spinner_timeout_error:
        return True


def click_import_and_measure_spinner(
    ui: Any,
    names: Sequence[query.SearchName],
    appear_timeout_ms: int,
    gone_timeout_ms: int,
    spinner_timeout_error: type[Exception],
    monotonic: Callable[[], float] = time.monotonic,
) -> tuple[str, bool, float | None, str]:
    if not names:
        raise ValueError("Cannot upload an empty Investigator All Names batch")

    ui.investigator_all_names_input_panel().wait_for(
        state="visible",
        timeout=ui.timeout_ms,
    )
    ui.page.locator("span.user-import button.user-import-button").click(timeout=ui.timeout_ms)
    ui.page.locator("textarea[placeholder*='Keyword']").last.fill(
        probe_upload_text(names),
        timeout=ui.timeout_ms,
    )
    ui.page.locator(
        "input.mdl-radio__button[name='operator'][value='contains']"
    ).last.check(timeout=ui.timeout_ms)
    import_button = ui.page.locator("button.confirm").filter(
        has_text=re.compile(r"^Import$", re.IGNORECASE)
    )
    import_button.click(timeout=ui.timeout_ms)

    started = monotonic()
    try:
        spinner_seen = ui.wait_for_loading_spinner(
            appear_timeout_ms,
            gone_timeout_ms,
            "after spinner probe name entry",
        )
    except spinner_timeout_error as exc:
        return ("timeout", True, gone_timeout_ms / 1000, str(exc))

    if not spinner_seen:
        return (
            "no_spinner_seen",
            False,
            None,
            f"No visible Citeline loading spinner detected within {appear_timeout_ms / 1000:g}s",
        )
    return ("ok", True, monotonic() - started, "Citeline loading spinner disappeared")


def run_probe_trial(
    ui: Any,
    names: Sequence[query.SearchName],
    config: ProbeConfig,
    spinner_timeout_error: type[Exception],
    now: Callable[[], str] = local_timestamp,
    monotonic: Callable[[], float] = time.monotonic,
) -> ProbeResult:
    started_at = now()
    if is_spinner_visible(ui, spinner_timeout_error):
        return ProbeResult(
            started_at,
            now(),
            "blocked_still_spinning",
            len(names),
            config.batch_start,
            True,
            None,
            config.spinner_timeout_ms / 1000,
            "Citeline spinner was still visible before this scheduled upload",
        )

    try:
        ui.clear_investigator_name_set()
    except Exception as exc:
        return ProbeResult(
            started_at,
            now(),
            "clear_error",
            len(names),
            config.batch_start,
            False,
            None,
            config.spinner_timeout_ms / 1000,
            str(exc),
        )

    try:
        ui.open_investigator_all_names()
        status, spinner_seen, elapsed, message = click_import_and_measure_spinner(
            ui,
            names,
            config.spinner_appear_timeout_ms,
            config.spinner_timeout_ms,
            spinner_timeout_error,
            monotonic,
        )
    except Exception as exc:
        return ProbeResult(
            started_at,
            now(),
            "upload_error",
            len(names),
            config.batch_start,
            False,
            None,
            config.spinner_timeout_ms / 1000,
            str(exc),
        )

    result = ProbeResult(
        started_at,
        now(),
        status,
        len(names),
        config.batch_start,
        spinner_seen,
        elapsed,
        config.spinner_timeout_ms / 1000,
        message,
    )
    if status == "timeout":
        return result

    try:
        ui.clear_investigator_name_set()
    except Exception as exc:
        return ProbeResult(
            result.started_at_local,
            now(),
            "clear_error",
            len(names),
            config.batch_start,
            spinner_seen,
            elapsed,
            config.spinner_timeout_ms / 1000,
            str(exc),
        )
    return result


def sleep_until_next_trial(
    next_start: float,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> None:
    remaining = next_start - monotonic()
    if remaining > 0:
        sleep(remaining)


def prompt_for_manual_recovery(
    ui: Any,
    reason: str,
    input_func: Callable[[str], str] = input,
) -> None:
    while True:
        print("\a", end="", file=sys.stderr, flush=True)
        print(
            "\nCiteline probe needs manual browser recovery.",
            file=sys.stderr,
        )
        print(f"Reason: {reason}", file=sys.stderr)
        print(
            "Log back in if needed, open SiteTrove Query, and make sure the "
            "query builder is visible.",
            file=sys.stderr,
        )
        input_func("Press Enter here when the Citeline query page is ready to resume...")
        try:
            ui.ensure_query_panel_open()
            ui.verify_loading_spinner_gone("after manual recovery")
            return
        except Exception as exc:
            reason = f"Manual recovery verification failed: {exc}"


def result_needs_manual_recovery(result: ProbeResult) -> bool:
    return result.status in {"upload_error", "clear_error"}


def run_probe_loop(
    ui: Any,
    names: Sequence[query.SearchName],
    config: ProbeConfig,
    spinner_timeout_error: type[Exception],
) -> None:
    print(
        f"Writing Citeline spinner probe results to {config.log_out}",
        file=sys.stderr,
    )
    next_start = time.monotonic()
    while True:
        sleep_until_next_trial(next_start)
        result = run_probe_trial(ui, names, config, spinner_timeout_error)
        append_probe_result(config.log_out, result)
        print(
            f"{result.completed_at_local}: {result.status} "
            f"elapsed={format_seconds(result.elapsed_seconds) or 'n/a'}s",
            file=sys.stderr,
        )
        if result_needs_manual_recovery(result):
            prompt_for_manual_recovery(ui, result.message)
            next_start = time.monotonic()
            continue
        next_start += config.interval_seconds


def run_browser(config: ProbeConfig, names: Sequence[query.SearchName]) -> None:
    try:
        from citeline_browser import CitelinePage, LoadingSpinnerTimeoutError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "playwright is required. Install dependencies, then run: "
            ".venv/bin/python -m playwright install chromium"
        ) from exc

    config.profile_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        launch_options: dict[str, Any] = {
            "accept_downloads": True,
            "headless": False,
            "args": ["--disable-gpu"],
            "viewport": {
                "width": query.DEFAULT_VIEWPORT_WIDTH,
                "height": query.DEFAULT_VIEWPORT_HEIGHT,
            },
        }
        if config.browser_channel:
            launch_options["channel"] = config.browser_channel
        context = playwright.chromium.launch_persistent_context(
            str(config.profile_dir),
            **launch_options,
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            ui = CitelinePage(page, config.timeout_ms)
            if config.start_url:
                page.goto(config.start_url, wait_until="domcontentloaded")

            print(
                "\nLog in if needed, open SiteTrove Query, and make sure the query builder is visible.",
                file=sys.stderr,
            )
            input("Press Enter here when the Citeline query page is ready...")
            ui.ensure_query_panel_open()
            run_probe_loop(ui, names, config, LoadingSpinnerTimeoutError)
        finally:
            context.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--early-report", type=Path, required=True, help="Early-author workbook")
    parser.add_argument("--profile-dir", type=Path, default=query.DEFAULT_PROFILE_DIR)
    parser.add_argument("--log-out", type=Path, default=DEFAULT_LOG_OUT)
    parser.add_argument(
        "--alias-file",
        type=Path,
        default=citeline_aliases.DEFAULT_ALIAS_FILE,
        help="TSV with meeting_name and citeline_name columns",
    )
    parser.add_argument("--no-aliases", action="store_true", help="Do not add curated Citeline name aliases")
    parser.add_argument("--start-url", default=query.DEFAULT_START_URL, help="Initial Citeline URL; use '' to open blank")
    parser.add_argument(
        "--batch-size",
        type=query.positive_int,
        default=query.DEFAULT_BATCH_SIZE,
        help=f"Fixed Investigator All Names upload size. Default: {query.DEFAULT_BATCH_SIZE}",
    )
    parser.add_argument("--batch-start", type=query.positive_int, default=1, help="1-based fixed batch number to probe")
    parser.add_argument(
        "--interval-minutes",
        type=positive_float,
        default=DEFAULT_INTERVAL_MINUTES,
        help=f"Minutes between scheduled uploads. Default: {DEFAULT_INTERVAL_MINUTES:g}",
    )
    parser.add_argument("--timeout-ms", type=query.positive_int, default=8000, help="Playwright selector timeout")
    parser.add_argument(
        "--spinner-appear-timeout-ms",
        type=query.positive_int,
        default=DEFAULT_SPINNER_APPEAR_TIMEOUT_MS,
        help="Maximum time to wait for the spinner to appear after Import",
    )
    parser.add_argument(
        "--spinner-timeout-ms",
        type=query.positive_int,
        default=query.SPINNER_GONE_TIMEOUT_MS,
        help="Maximum time to wait for the spinner to disappear",
    )
    parser.add_argument(
        "--browser-channel",
        default=query.DEFAULT_BROWSER_CHANNEL,
        help=f"Playwright browser channel. Default: {query.DEFAULT_BROWSER_CHANNEL}",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        config = config_from_args(args)
        names = query.read_early_report_names(
            args.early_report,
            args.alias_file,
            not args.no_aliases,
        )
        batch = fixed_probe_batch(names, config.batch_size, config.batch_start)
        print(
            f"Prepared fixed Citeline spinner probe batch {config.batch_start} "
            f"with {len(batch)} names.",
            file=sys.stderr,
        )
        run_browser(config, batch)
    except KeyboardInterrupt:
        print("\nCiteline spinner probe stopped by user.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
