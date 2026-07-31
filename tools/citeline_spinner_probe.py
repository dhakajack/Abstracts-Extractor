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
RESET_SETTLE_TIMEOUT_MS = 30000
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
    oncology_filter: bool
    batch_size: int
    batch_start: int
    interval_seconds: float
    timeout_ms: int
    spinner_appear_timeout_ms: int
    spinner_timeout_ms: int
    manual_recovery_prompt: bool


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
        oncology_filter=args.oncology_filter,
        batch_size=args.batch_size,
        batch_start=args.batch_start,
        interval_seconds=args.interval_minutes * 60,
        timeout_ms=args.timeout_ms,
        spinner_appear_timeout_ms=args.spinner_appear_timeout_ms,
        spinner_timeout_ms=args.spinner_timeout_ms,
        manual_recovery_prompt=args.manual_recovery_prompt,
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


def wait_for_optional_spinner(
    ui: Any,
    appear_timeout_ms: int,
    gone_timeout_ms: int,
    context: str,
) -> None:
    spinner_detected = ui.wait_for_loading_spinner(
        appear_timeout_ms,
        gone_timeout_ms,
        context,
    )
    if spinner_detected:
        print(f"Citeline loading spinner {context} disappeared.", file=sys.stderr)


def wait_for_page_settle(ui: Any, timeout_ms: int = RESET_SETTLE_TIMEOUT_MS) -> None:
    try:
        ui.page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
    except Exception:
        pass
    try:
        ui.page.wait_for_load_state("networkidle", timeout=timeout_ms)
    except Exception:
        pass


def navigate_to_clean_query_page(ui: Any, config: ProbeConfig) -> None:
    if config.start_url:
        ui.page.goto(
            config.start_url,
            wait_until="domcontentloaded",
            timeout=max(config.timeout_ms, RESET_SETTLE_TIMEOUT_MS),
        )
    else:
        ui.page.reload(
            wait_until="domcontentloaded",
            timeout=max(config.timeout_ms, RESET_SETTLE_TIMEOUT_MS),
        )
    wait_for_page_settle(ui)


def clear_all_query_groups(ui: Any) -> None:
    groups = ui.page.locator('[data-testid="query-panel-group"]')
    deadline = time.monotonic() + (ui.timeout_ms / 1000)
    while time.monotonic() < deadline:
        if groups.count() == 0:
            return
        groups.last.locator(
            'button.group-remove[title="Remove group"]'
        ).click(timeout=ui.timeout_ms)
        time.sleep(0.25)
    if groups.count() != 0:
        raise RuntimeError("Citeline query groups were still present after clearing filters")


def ensure_oncology_filter(
    ui: Any,
    config: ProbeConfig,
    spinner_timeout_error: type[Exception],
    input_func: Callable[[str], str] = input,
) -> None:
    if not config.oncology_filter:
        print("Oncology filter automation was skipped.", file=sys.stderr)
        return
    if ui.has_oncology_filter():
        print("Detected Oncology filter in Citeline.", file=sys.stderr)
        return

    try:
        ui.add_oncology_filter()
    except Exception as exc:
        print(
            "\nCould not add the Oncology filter automatically. Please add "
            "TA/Disease/Patient Segment = Oncology in Citeline.",
            file=sys.stderr,
        )
        print(f"Reason: {exc}", file=sys.stderr)
        if not config.manual_recovery_prompt:
            raise RuntimeError(f"Could not add the Oncology filter automatically: {exc}") from exc
        input_func("Press Enter here after the Oncology filter has been added...")

    try:
        wait_for_optional_spinner(
            ui,
            DEFAULT_SPINNER_APPEAR_TIMEOUT_MS,
            config.spinner_timeout_ms,
            "after Oncology filter selection",
        )
    except spinner_timeout_error as exc:
        print(f"\n{exc}.", file=sys.stderr)
        if not config.manual_recovery_prompt:
            raise
        input_func("Press Enter here after the Citeline spinner has cleared...")
        ui.verify_loading_spinner_gone("after Oncology filter selection")

    if ui.has_oncology_filter():
        print("Detected Oncology filter in Citeline.", file=sys.stderr)
        return

    print(
        "\nVerify the Citeline filters now. Expected: "
        "TA/Disease/Patient Segment = Oncology only.",
        file=sys.stderr,
    )
    if not config.manual_recovery_prompt:
        raise RuntimeError("Citeline Oncology filter was not detected")
    input_func("Press Enter here when the filters are correct...")
    if not ui.has_oncology_filter():
        raise RuntimeError("Citeline Oncology filter was not detected after manual confirmation")


def reset_query_for_next_upload(
    ui: Any,
    config: ProbeConfig,
    spinner_timeout_error: type[Exception],
) -> None:
    print("Resetting Citeline query page before the next spinner probe upload.", file=sys.stderr)
    navigate_to_clean_query_page(ui, config)
    ui.ensure_query_panel_open()

    clear_all_query_groups(ui)
    wait_for_optional_spinner(
        ui,
        query.CLEAR_SPINNER_APPEAR_TIMEOUT_MS,
        config.timeout_ms,
        "after timeout reset clear",
    )
    ensure_oncology_filter(ui, config, spinner_timeout_error)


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
    reset_before_upload: bool = False,
    now: Callable[[], str] = local_timestamp,
    monotonic: Callable[[], float] = time.monotonic,
) -> ProbeResult:
    started_at = now()
    if reset_before_upload:
        try:
            reset_query_for_next_upload(ui, config, spinner_timeout_error)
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
    sleep: Callable[[float], None] | None = None,
    monotonic: Callable[[], float] | None = None,
) -> None:
    sleep_func = time.sleep if sleep is None else sleep
    monotonic_func = time.monotonic if monotonic is None else monotonic
    remaining = next_start - monotonic_func()
    if remaining > 0:
        sleep_func(remaining)


def prompt_for_manual_recovery(
    ui: Any,
    config: ProbeConfig,
    spinner_timeout_error: type[Exception],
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
            ensure_oncology_filter(ui, config, spinner_timeout_error, input_func)
            return
        except Exception as exc:
            reason = f"Manual recovery verification failed: {exc}"


def result_needs_manual_recovery(result: ProbeResult) -> bool:
    return result.status in {"upload_error", "clear_error"}


def should_prompt_for_manual_recovery(result: ProbeResult, attempted_timeout_reset: bool) -> bool:
    return result_needs_manual_recovery(result) and not attempted_timeout_reset


def result_needs_autonomous_reset(result: ProbeResult, attempted_timeout_reset: bool) -> bool:
    return result.status == "timeout" or (
        result.status in {"upload_error", "clear_error", "blocked_still_spinning"}
        and attempted_timeout_reset
    )


def report_unattended_recovery(result: ProbeResult) -> None:
    print("\a", end="", file=sys.stderr, flush=True)
    print(
        "Citeline probe will retry a full query reset at the next scheduled upload.",
        file=sys.stderr,
    )
    print(f"Reason: {result.message}", file=sys.stderr)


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
    reset_before_upload = False
    while True:
        sleep_until_next_trial(next_start)
        attempted_timeout_reset = reset_before_upload
        result = run_probe_trial(
            ui,
            names,
            config,
            spinner_timeout_error,
            reset_before_upload=reset_before_upload,
        )
        reset_before_upload = False
        append_probe_result(config.log_out, result)
        print(
            f"{result.completed_at_local}: {result.status} "
            f"elapsed={format_seconds(result.elapsed_seconds) or 'n/a'}s",
            file=sys.stderr,
        )
        if (
            config.manual_recovery_prompt
            and should_prompt_for_manual_recovery(result, attempted_timeout_reset)
        ):
            prompt_for_manual_recovery(ui, config, spinner_timeout_error, result.message)
            next_start = time.monotonic()
            continue
        if result_needs_autonomous_reset(result, attempted_timeout_reset) or (
            result_needs_manual_recovery(result) and not config.manual_recovery_prompt
        ):
            if result_needs_manual_recovery(result) and not config.manual_recovery_prompt:
                report_unattended_recovery(result)
            reset_before_upload = True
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
            ensure_oncology_filter(ui, config, LoadingSpinnerTimeoutError)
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
        "--skip-oncology-filter",
        dest="oncology_filter",
        action="store_false",
        help="Do not attempt to add TA/Disease/Patient Segment = Oncology",
    )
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
    parser.add_argument(
        "--manual-recovery-prompt",
        action="store_true",
        help="Pause for console confirmation after upload or clear errors",
    )
    parser.set_defaults(oncology_filter=True)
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
