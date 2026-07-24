#!/usr/bin/env python3
"""Combine same-schema Excel workbooks into one worksheet."""

from __future__ import annotations

import argparse
import glob
import sys
from pathlib import Path
from typing import Any, Iterable


def clean_header_value(value: Any | None) -> str:
    return str(value or "").strip()


def expand_inputs(patterns: Iterable[str]) -> list[Path]:
    paths: list[Path] = []
    for pattern in patterns:
        if glob.has_magic(pattern):
            matches = sorted(Path(match) for match in glob.glob(pattern))
            if not matches:
                raise ValueError(f"Input pattern matched no files: {pattern}")
            paths.extend(matches)
        else:
            path = Path(pattern)
            if not path.exists():
                raise ValueError(f"Input file does not exist: {path}")
            paths.append(path)
    if not paths:
        raise ValueError("At least one input workbook is required")
    return paths


def load_rows(path: Path, sheet_name: str | None = None) -> tuple[tuple[str, ...], list[tuple[Any, ...]]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: .venv/bin/pip install -r requirements.txt") from exc

    workbook = load_workbook(path, read_only=True, data_only=False)
    try:
        if sheet_name:
            if sheet_name not in workbook.sheetnames:
                raise ValueError(f"{path}: sheet not found: {sheet_name}")
            sheet = workbook[sheet_name]
        else:
            sheet = workbook.active

        row_iter = sheet.iter_rows(values_only=True)
        try:
            header_row = next(row_iter)
        except StopIteration as exc:
            raise ValueError(f"{path}: worksheet is empty") from exc

        header = tuple(clean_header_value(value) for value in header_row)
        if not any(header):
            raise ValueError(f"{path}: header row is empty")

        rows = [tuple(row) for row in row_iter]
        return header, rows
    finally:
        workbook.close()


def header_mismatch_message(expected: tuple[str, ...], actual: tuple[str, ...], path: Path) -> str:
    max_len = max(len(expected), len(actual))
    for index in range(max_len):
        expected_value = expected[index] if index < len(expected) else "<missing>"
        actual_value = actual[index] if index < len(actual) else "<missing>"
        if expected_value != actual_value:
            return (
                f"{path}: header mismatch at column {index + 1}: "
                f"expected {expected_value!r}, got {actual_value!r}"
            )
    return f"{path}: header mismatch"


def combine_workbooks(inputs: list[Path], out_path: Path, sheet_name: str | None = None, output_sheet_name: str = "Combined") -> int:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: .venv/bin/pip install -r requirements.txt") from exc

    output = Workbook()
    output_sheet = output.active
    output_sheet.title = output_sheet_name[:31]

    expected_header: tuple[str, ...] | None = None
    row_count = 0
    for path in inputs:
        header, rows = load_rows(path, sheet_name)
        if expected_header is None:
            expected_header = header
            output_sheet.append(list(header))
            for cell in output_sheet[1]:
                cell.font = Font(bold=True)
        elif header != expected_header:
            raise ValueError(header_mismatch_message(expected_header, header, path))

        for row in rows:
            output_sheet.append(list(row))
            row_count += 1

    output_sheet.freeze_panes = "A2"
    output_sheet.auto_filter.ref = output_sheet.dimensions
    out_path.parent.mkdir(parents=True, exist_ok=True)
    output.save(out_path)
    return row_count


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", help="Input .xlsx files or glob patterns")
    parser.add_argument("--out", type=Path, required=True, help="Combined output .xlsx path")
    parser.add_argument("--sheet", help="Input sheet name. Defaults to each workbook's active sheet.")
    parser.add_argument("--output-sheet-name", default="Combined", help='Output sheet name. Default: "Combined"')
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        inputs = expand_inputs(args.inputs)
        row_count = combine_workbooks(inputs, args.out, args.sheet, args.output_sheet_name)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Combined {len(inputs)} workbook(s), {row_count} data row(s) into {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
