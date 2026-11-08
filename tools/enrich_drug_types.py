#!/usr/bin/env python3
"""Refine placeholder drug types in an outreach workbook using sourced web research."""

from __future__ import annotations

import argparse
import copy
import json
import sqlite3
import sys
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

import drug_type_enrichment_core as core


def create_schema(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS drug_type_enrichments (
            request_key TEXT PRIMARY KEY,
            drug_key TEXT NOT NULL,
            drug_name TEXT NOT NULL,
            model TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            input_json TEXT NOT NULL,
            status TEXT NOT NULL,
            proposed_drug_type TEXT NOT NULL,
            confidence TEXT NOT NULL,
            identity_is_unambiguous INTEGER NOT NULL,
            evidence_supports_description INTEGER NOT NULL,
            reason TEXT NOT NULL,
            sources_json TEXT NOT NULL,
            web_search_used INTEGER NOT NULL,
            raw_response_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    connection.commit()


def result_to_record(result: core.EnrichmentResult) -> dict[str, Any]:
    return {
        "status": result.status,
        "proposed_drug_type": result.proposed_drug_type,
        "confidence": result.confidence,
        "identity_is_unambiguous": result.identity_is_unambiguous,
        "evidence_supports_description": result.evidence_supports_description,
        "reason": result.reason,
        "sources": [source.__dict__ for source in result.sources],
        "web_search_used": result.web_search_used,
        "model": result.model,
        "created_at": result.created_at,
        "raw_response": result.raw_response or {},
    }


def result_from_record(record: dict[str, Any]) -> core.EnrichmentResult:
    return core.EnrichmentResult(
        proposed_drug_type=core.clean_text(record.get("proposed_drug_type")),
        confidence=core.clean_text(record.get("confidence")),
        identity_is_unambiguous=bool(record.get("identity_is_unambiguous")),
        evidence_supports_description=bool(record.get("evidence_supports_description")),
        reason=core.clean_text(record.get("reason")),
        sources=core.parse_sources(record.get("sources")),
        web_search_used=bool(record.get("web_search_used")),
        status=core.clean_text(record.get("status")),
        model=core.clean_text(record.get("model")),
        created_at=core.clean_text(record.get("created_at")),
        raw_response=record.get("raw_response") if isinstance(record.get("raw_response"), dict) else {},
    )


def load_cached_result(connection: sqlite3.Connection, key: str) -> core.EnrichmentResult | None:
    connection.row_factory = sqlite3.Row
    row = connection.execute(
        "SELECT * FROM drug_type_enrichments WHERE request_key = ?", (key,)
    ).fetchone()
    if row is None:
        return None
    return result_from_record({
        "status": row["status"],
        "proposed_drug_type": row["proposed_drug_type"],
        "confidence": row["confidence"],
        "identity_is_unambiguous": bool(row["identity_is_unambiguous"]),
        "evidence_supports_description": bool(row["evidence_supports_description"]),
        "reason": row["reason"],
        "sources": json.loads(row["sources_json"]),
        "web_search_used": bool(row["web_search_used"]),
        "model": row["model"],
        "created_at": row["created_at"],
        "raw_response": json.loads(row["raw_response_json"]),
    })


def store_result(connection: sqlite3.Connection, key: str, item: core.DrugResearchInput,
                 result: core.EnrichmentResult) -> None:
    connection.execute(
        """
        INSERT OR REPLACE INTO drug_type_enrichments (
            request_key, drug_key, drug_name, model, prompt_version, input_json,
            status, proposed_drug_type, confidence, identity_is_unambiguous,
            evidence_supports_description, reason, sources_json, web_search_used,
            raw_response_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            key, item.drug_key, item.drug_name, result.model, core.PROMPT_VERSION,
            json.dumps(core.request_payload(item), ensure_ascii=False, sort_keys=True),
            result.status, result.proposed_drug_type, result.confidence,
            int(result.identity_is_unambiguous), int(result.evidence_supports_description),
            result.reason,
            json.dumps([source.__dict__ for source in result.sources], ensure_ascii=False),
            int(result.web_search_used),
            json.dumps(result.raw_response or {}, ensure_ascii=False), result.created_at,
        ),
    )
    connection.commit()


def cache_path(cache_dir: Path, key: str) -> Path:
    return cache_dir / f"{key}.json"


def write_raw_cache(path: Path, result: core.EnrichmentResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result_to_record(result), ensure_ascii=False, indent=2), encoding="utf-8")


def read_raw_cache(path: Path) -> core.EnrichmentResult:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Invalid enrichment cache object: {path}")
    return result_from_record(value)


def header_columns(sheet: Any) -> dict[str, int]:
    columns: dict[str, int] = {}
    for index, cell in enumerate(sheet[1], start=1):
        name = core.clean_text(cell.value)
        if not name:
            continue
        if name in columns:
            raise ValueError(f"Duplicate workbook column: {name}")
        columns[name] = index
    return columns


def ensure_audit_columns(sheet: Any, columns: dict[str, int]) -> dict[str, int]:
    template = sheet.cell(row=1, column=sheet.max_column)
    for name in core.AUDIT_COLUMNS:
        if name in columns:
            continue
        column = sheet.max_column + 1
        cell = sheet.cell(row=1, column=column, value=name)
        if template.value is not None:
            cell._style = copy.copy(template._style)
        columns[name] = column
    return columns


def row_context(sheet: Any, row_number: int, columns: dict[str, int]) -> dict[str, str]:
    context: dict[str, str] = {}
    for name in core.RELEVANT_COLUMNS:
        column = columns.get(name)
        if column is None:
            continue
        value = core.clean_text(sheet.cell(row=row_number, column=column).value)
        if value:
            context[name] = value
    return context


def collect_inputs(sheet: Any, columns: dict[str, int], max_contexts_per_drug: int
                   ) -> tuple[list[core.DrugResearchInput], dict[str, list[int]]]:
    if "drug_type" not in columns:
        raise ValueError("Required workbook column is missing: drug_type")
    if "drug_name" not in columns:
        raise ValueError("Required workbook column is missing: drug_name")
    names: dict[str, str] = {}
    contexts: dict[str, list[dict[str, str]]] = {}
    context_keys: dict[str, set[str]] = {}
    rows_by_key: dict[str, list[int]] = {}
    for row_number in range(2, sheet.max_row + 1):
        if not core.is_placeholder(sheet.cell(row=row_number, column=columns["drug_type"]).value):
            continue
        drug_name = core.clean_text(sheet.cell(row=row_number, column=columns["drug_name"]).value)
        drug_key = core.normalize_drug_key(drug_name)
        if not drug_key:
            continue
        names.setdefault(drug_key, drug_name)
        rows_by_key.setdefault(drug_key, []).append(row_number)
        context = row_context(sheet, row_number, columns)
        serialized = json.dumps(context, ensure_ascii=False, sort_keys=True)
        seen = context_keys.setdefault(drug_key, set())
        if serialized not in seen and len(contexts.setdefault(drug_key, [])) < max_contexts_per_drug:
            seen.add(serialized)
            contexts[drug_key].append(context)
    items = [core.DrugResearchInput(key, names[key], tuple(contexts[key])) for key in names]
    return items, rows_by_key


def apply_result(sheet: Any, row_numbers: Iterable[int], columns: dict[str, int],
                 result: core.EnrichmentResult) -> None:
    source_text = "; ".join(source.url for source in result.sources)
    for row_number in row_numbers:
        original_cell = sheet.cell(row=row_number, column=columns["drug_type"])
        original = core.clean_text(original_cell.value)
        sheet.cell(row=row_number, column=columns["drug_type_original"], value=original)
        if result.should_update:
            original_cell.value = result.proposed_drug_type
        values = {
            "drug_type_enrichment_status": result.status,
            "drug_type_enrichment_confidence": result.confidence,
            "drug_type_enrichment_reason": result.reason,
            "drug_type_enrichment_sources": source_text,
            "drug_type_enrichment_web_used": result.web_search_used,
            "drug_type_enrichment_model": result.model,
            "drug_type_enrichment_at": result.created_at,
        }
        for name, value in values.items():
            sheet.cell(row=row_number, column=columns[name], value=value)


def error_result(model: str, message: str) -> core.EnrichmentResult:
    return core.EnrichmentResult(
        "", "low", False, False, core.clean_text(message), (), False, "error",
        model, datetime.now(timezone.utc).isoformat(),
    )


def research_parallel(
    items: Iterable[core.DrugResearchInput],
    model: str,
    researcher: Callable[[core.DrugResearchInput, str], core.EnrichmentResult],
    concurrency: int,
    delay: float,
) -> Iterator[tuple[core.DrugResearchInput, core.EnrichmentResult | Exception]]:
    """Yield research outcomes as a bounded rolling worker pool completes."""
    item_iterator = iter(items)
    executor = ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="drug-type")
    pending: dict[Future[core.EnrichmentResult], core.DrugResearchInput] = {}
    last_submission: float | None = None

    def submit_next() -> bool:
        nonlocal last_submission
        try:
            item = next(item_iterator)
        except StopIteration:
            return False
        if delay > 0 and last_submission is not None:
            remaining = delay - (time.monotonic() - last_submission)
            if remaining > 0:
                time.sleep(remaining)
        pending[executor.submit(researcher, item, model)] = item
        last_submission = time.monotonic()
        return True

    try:
        for _ in range(concurrency):
            if not submit_next():
                break
        while pending:
            completed, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in completed:
                item = pending.pop(future)
                try:
                    outcome: core.EnrichmentResult | Exception = future.result()
                except Exception as exc:
                    outcome = exc
                yield item, outcome
                submit_next()
    finally:
        for future in pending:
            future.cancel()
        executor.shutdown(wait=True, cancel_futures=True)


def run(args: argparse.Namespace,
        researcher: Callable[[core.DrugResearchInput, str], core.EnrichmentResult] = core.call_openai,
        ) -> tuple[int, int, int, int]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: .venv/bin/pip install -r requirements.txt") from exc
    if args.input.resolve() == args.out.resolve():
        raise ValueError("--out must differ from --input; the source workbook is never modified in place")
    workbook = load_workbook(args.input)
    sheet = workbook[args.sheet] if args.sheet else workbook.active
    columns = ensure_audit_columns(sheet, header_columns(sheet))
    items, rows_by_key = collect_inputs(sheet, columns, args.max_contexts_per_drug)
    if args.limit is not None:
        items = items[:args.limit]

    args.analysis_db.parent.mkdir(parents=True, exist_ok=True)
    updated = unchanged = errors = 0
    with sqlite3.connect(args.analysis_db) as connection:
        create_schema(connection)
        uncached: list[tuple[int, core.DrugResearchInput, str, Path]] = []

        def finish(number: int, item: core.DrugResearchInput, result: core.EnrichmentResult,
                   source: str) -> None:
            nonlocal updated, unchanged, errors
            apply_result(sheet, rows_by_key[item.drug_key], columns, result)
            if result.should_update:
                updated += 1
            elif result.status == "error":
                errors += 1
            else:
                unchanged += 1
            print(f"Drug {number}/{len(items)}: {item.drug_name} -> {result.status} ({source})",
                  file=sys.stderr)

        for number, item in enumerate(items, start=1):
            key = core.request_key(item, args.model)
            result = load_cached_result(connection, key) if args.resume else None
            raw_path = cache_path(args.cache_dir, key)
            if result is None and args.resume and raw_path.exists():
                result = read_raw_cache(raw_path)
                store_result(connection, key, item, result)
                finish(number, item, result, "raw cache")
            elif result is not None:
                finish(number, item, result, "database cache")
            else:
                uncached.append((number, item, key, raw_path))

        jobs_by_drug_key = {item.drug_key: (number, key, raw_path)
                            for number, item, key, raw_path in uncached}

        def finish_research(item: core.DrugResearchInput,
                            outcome: core.EnrichmentResult | Exception) -> None:
            number, key, raw_path = jobs_by_drug_key[item.drug_key]
            if isinstance(outcome, Exception):
                result = error_result(args.model, str(outcome))
            else:
                result = outcome
                store_result(connection, key, item, result)
                write_raw_cache(raw_path, result)
            finish(number, item, result, "OpenAI + required web search")

        remaining = uncached
        if args.concurrency > 1 and uncached:
            _, warm_item, _, _ = uncached[0]
            try:
                warm_outcome: core.EnrichmentResult | Exception = researcher(warm_item, args.model)
            except Exception as exc:
                warm_outcome = exc
            finish_research(warm_item, warm_outcome)
            remaining = uncached[1:]
            if remaining and args.delay > 0:
                time.sleep(args.delay)

        parallel_items = (item for _, item, _, _ in remaining)
        for item, outcome in research_parallel(
            parallel_items, args.model, researcher, args.concurrency, args.delay
        ):
            finish_research(item, outcome)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(args.out)
    return len(items), updated, unchanged, errors


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Input outreach .xlsx workbook")
    parser.add_argument("--out", type=Path, required=True, help="New enriched .xlsx workbook")
    parser.add_argument("--analysis-db", type=Path, default=Path("data/drug_type_enrichment.sqlite"),
                        help="SQLite result and audit cache")
    parser.add_argument("--cache-dir", type=Path,
                        default=Path("data/raw/openai_drug_type_enrichment"),
                        help="Raw structured-response cache directory")
    parser.add_argument("--model", default=core.DEFAULT_MODEL,
                        help=f"OpenAI model (default: {core.DEFAULT_MODEL})")
    parser.add_argument("--sheet", help="Worksheet name; defaults to the active sheet")
    parser.add_argument("--limit", type=int, help="Limit unique placeholder drugs for a smoke run")
    parser.add_argument("--resume", action="store_true", help="Reuse matching cached research results")
    parser.add_argument("--concurrency", type=int, default=1,
                        help="Maximum simultaneous uncached model calls (default: 1)")
    parser.add_argument("--delay", type=float, default=0.0,
                        help="Minimum seconds between uncached model-call launches")
    parser.add_argument("--max-contexts-per-drug", type=int, default=20,
                        help="Maximum distinct meeting-row contexts sent for one drug (default: 20)")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    if args.delay < 0:
        parser.error("--delay must not be negative")
    if args.concurrency < 1:
        parser.error("--concurrency must be at least 1")
    if args.max_contexts_per_drug < 1:
        parser.error("--max-contexts-per-drug must be at least 1")
    try:
        total, updated, unchanged, errors = run(args)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Processed {total} unique placeholder drugs: {updated} updated, "
          f"{unchanged} unchanged, {errors} errors. Wrote {args.out}", file=sys.stderr)
    return 0 if errors == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
