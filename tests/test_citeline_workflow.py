import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import citeline_merge_emails as merge
import citeline_query_builder as query


def write_workbook(path: Path, headers: list[str], rows: list[list[object]]) -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    workbook.save(path)


class CitelineWorkflowTest(unittest.TestCase):
    def test_query_builder_extracts_unique_first_author_names(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "early.xlsx"
            write_workbook(
                path,
                ["first_author", "drug_name"],
                [
                    ["Alice Smith", "DrugA"],
                    ["", "DrugB"],
                    ["Bob Jones", "DrugC"],
                    ["Alice Smith", "DrugD"],
                ],
            )

            names = query.read_early_report_names(path)

        self.assertEqual([item.name for item in names], ["Alice Smith", "Bob Jones"])
        self.assertEqual([item.row_count for item in names], [2, 1])

    def test_query_builder_writes_names_tsv(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "names.tsv"
            query.write_names_tsv([query.SearchName("Alice Smith", 2)], path)

            text = path.read_text(encoding="utf-8")

        self.assertIn("search_name\tearly_report_row_count", text)
        self.assertIn("Alice Smith\t2", text)

    def test_merge_emails_statuses_and_preserves_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "drug_name"],
                [
                    ["Alice Smith", "DrugA"],
                    ["Bob Jones", "DrugB"],
                    ["Carol Lee", "DrugC"],
                    ["Dana Ng", "DrugD"],
                    ["Eve Patel", "DrugE"],
                ],
            )
            write_workbook(
                citeline_path,
                ["First Name", "Last Name", "Investigator Full Name", "Email Address", "All Affiliations"],
                [
                    ["Alice", "Smith", "Alice Smith", "alice@example.test", "Cancer Center"],
                    ["Bob", "Jones", "Bob Jones", "", "Hospital A"],
                    ["Carol", "Lee", "Carol Lee", "carol.one@example.test", "Hospital B"],
                    ["Carol", "Lee", "Carol Lee", "carol.two@example.test", "Hospital C"],
                    ["Frank", "Miller", "Frank Miller", "frank@example.test", "Hospital D"],
                ],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)

            from openpyxl import load_workbook

            workbook = load_workbook(out_path, read_only=True)
            sheet = workbook.active
            rows = list(sheet.iter_rows(values_only=True))
            headers = list(rows[0])
            status_index = headers.index("citeline_match_status")
            email_index = headers.index("citeline_email")
            count_index = headers.index("citeline_candidate_count")

        self.assertEqual(matched, 1)
        self.assertEqual([row[0] for row in rows[1:]], ["Alice Smith", "Bob Jones", "Carol Lee", "Dana Ng", "Eve Patel"])
        self.assertEqual(rows[1][email_index], "alice@example.test")
        self.assertEqual(rows[1][status_index], "matched_email")
        self.assertEqual(rows[2][status_index], "matched_no_email")
        self.assertEqual(rows[3][status_index], "multiple_matches")
        self.assertEqual(rows[3][count_index], 2)
        self.assertEqual(rows[4][status_index], "no_match")
        self.assertEqual(rows[5][status_index], "no_match")

    def test_name_normalization_handles_last_comma_first(self):
        self.assertEqual(merge.compact_key("Van Laethem, Jean-Luc"), merge.compact_key("Jean Luc Van Laethem"))


if __name__ == "__main__":
    unittest.main()
