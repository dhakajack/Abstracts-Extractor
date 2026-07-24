import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import combine_excel_workbooks as combine


def write_workbook(path: Path, rows: list[list[object]]) -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(row)
    workbook.save(path)


class CombineExcelWorkbooksTest(unittest.TestCase):
    def test_combines_workbooks_once_and_drops_later_headers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "AACR_250.xlsx"
            second = root / "AACR_500.xlsx"
            out = root / "combined.xlsx"
            write_workbook(first, [["Name", "Email"], ["A", "a@example.test"]])
            write_workbook(second, [["Name", "Email"], ["B", "b@example.test"], ["C", "c@example.test"]])

            row_count = combine.combine_workbooks([first, second], out)

            from openpyxl import load_workbook

            rows = list(load_workbook(out, read_only=True).active.iter_rows(values_only=True))

        self.assertEqual(row_count, 3)
        self.assertEqual(rows, [
            ("Name", "Email"),
            ("A", "a@example.test"),
            ("B", "b@example.test"),
            ("C", "c@example.test"),
        ])

    def test_expand_inputs_accepts_quoted_globs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "AACR_250.xlsx"
            second = root / "AACR_500.xlsx"
            first.touch()
            second.touch()

            self.assertEqual(combine.expand_inputs([str(root / "AACR_*.xlsx")]), [first, second])

    def test_header_mismatch_fails_fast(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "AACR_250.xlsx"
            second = root / "AACR_500.xlsx"
            out = root / "combined.xlsx"
            write_workbook(first, [["Name", "Email"], ["A", "a@example.test"]])
            write_workbook(second, [["Name", "Organization"], ["B", "Cancer Center"]])

            with self.assertRaisesRegex(ValueError, "header mismatch at column 2"):
                combine.combine_workbooks([first, second], out)


if __name__ == "__main__":
    unittest.main()
