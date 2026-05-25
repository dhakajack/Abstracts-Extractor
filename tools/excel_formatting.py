"""Shared Excel workbook formatting helpers."""

from __future__ import annotations

import re
from typing import Any


STANDARD_ROW_HEIGHT_POINTS = 15


def normalized_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").strip().casefold())


def set_standard_row_heights(sheet: Any, height: float = STANDARD_ROW_HEIGHT_POINTS) -> None:
    for row_number in range(1, sheet.max_row + 1):
        sheet.row_dimensions[row_number].height = height


def reset_column_outlines(sheet: Any) -> None:
    from openpyxl.utils import get_column_letter

    for index in range(1, sheet.max_column + 2):
        dimension = sheet.column_dimensions[get_column_letter(index)]
        dimension.hidden = False
        dimension.outlineLevel = 0
        dimension.collapsed = False
        dimension.min = index
        dimension.max = index


def column_index_for_header(sheet: Any, header_name: str) -> int | None:
    wanted = normalized_header(header_name)
    for index in range(1, sheet.max_column + 1):
        if normalized_header(sheet.cell(row=1, column=index).value) == wanted:
            return index
    return None


def collapse_columns_after_header(sheet: Any, header_name: str) -> bool:
    from openpyxl.utils import get_column_letter

    boundary = column_index_for_header(sheet, header_name)
    if boundary is None:
        return False

    reset_column_outlines(sheet)
    if boundary < sheet.max_column:
        start_letter = get_column_letter(boundary + 1)
        end_letter = get_column_letter(sheet.max_column)
        collapsed_letter = get_column_letter(sheet.max_column + 1)
        sheet.column_dimensions.group(start_letter, end_letter, outline_level=1, hidden=True)
        sheet.column_dimensions[collapsed_letter].collapsed = True
        sheet.sheet_properties.outlinePr.summaryRight = True
    return True
