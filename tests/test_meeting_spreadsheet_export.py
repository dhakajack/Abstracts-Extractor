import json
import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import meeting_spreadsheet_export as export


def normalized_record(record):
    value = {
        "url": "",
        "meeting": {},
        "session": {},
        "abstract": {},
        "source_metadata": {},
        **record,
    }
    value["authors"] = [normalized_author(author, index + 1) for index, author in enumerate(value.get("authors", []))]
    return value


def normalized_author(author, order):
    return {
        "name": "",
        "affiliation": "",
        "location": "",
        "city": "",
        "country": "",
        "order": order,
        "role": "",
        **author,
    }


class MeetingSpreadsheetExportTest(unittest.TestCase):
    def test_build_rows_puts_curated_fields_first_and_preserves_raw_json(self):
        record = normalized_record(
            {
                "schema_version": "meeting_record.v1",
                "source": "asco",
                "record_id": "241339",
                "abstract_number": "807",
                "title": "Provider perspectives on non-medical barriers.",
                "authors": [
                    {
                        "name": "Trisha Lal",
                        "affiliation": "University Hospitals Cleveland Medical Center, Cleveland, OH",
                        "location": "Cleveland, OH",
                        "city": "Cleveland",
                        "country": "United States",
                    },
                    {
                        "name": "Richard Hoehn",
                        "affiliation": "University Hospitals Cleveland Medical Center, Cleveland, OH",
                        "location": "Cleveland, OH",
                        "city": "Cleveland",
                        "country": "United States",
                    },
                ],
                "url": "https://meetings.asco.org/abstracts-presentations/241339/",
                "doi": "10.1200/test",
                "journal_citation": "J Clin Oncol test",
                "meeting": {"name": "ASCO GI", "year": 2025, "type_name": "Gastrointestinal Cancers Symposium"},
                "session": {"name": "Poster Session A", "type": "Poster Session", "location": "West Hall"},
                "abstract": {"text": "Abstract body", "html": "<div>Abstract body</div>"},
                "source_metadata": {
                    "presentation_type": "Poster",
                    "poster_board_number": "H24",
                    "tracks": [{"track": "Esophageal and Gastric Cancer"}, {"track": "Other GI Cancer"}],
                    "sub_track": {"subTrack": "Cancer Disparities"},
                    "funding_source": "No funding sources reported",
                    "clinical_trial_registry_number": "NCT00000000",
                    "source_status": "SUCCESS",
                    "search_hit": {"uid": "PRESENTATION241339"},
                },
            }
        )

        row = export.build_rows([record])[0]

        self.assertEqual(export.REPORT_COLUMNS[:7], ["source", "record_id", "abstract_number", "title", "url", "doi", "journal_citation"])
        self.assertEqual(row["source"], "asco")
        self.assertEqual(row["record_id"], "241339")
        self.assertEqual(row["meeting_name"], "ASCO GI")
        self.assertEqual(row["meeting_type"], "Gastrointestinal Cancers Symposium")
        self.assertEqual(row["session_name"], "Poster Session A")
        self.assertEqual(row["abstract_text"], "Abstract body")
        self.assertEqual(row["first_author_name"], "Trisha Lal")
        self.assertEqual(row["all_authors"], "Trisha Lal; Richard Hoehn")
        self.assertEqual(row["all_author_affiliations"], "University Hospitals Cleveland Medical Center, Cleveland, OH")
        self.assertEqual(row["tracks"], "Esophageal and Gastric Cancer; Other GI Cancer")
        self.assertEqual(row["sub_track"], "Cancer Disparities")
        self.assertEqual(row["presentation_type"], "Poster")
        self.assertEqual(row["poster_board_number"], "H24")
        self.assertEqual(row["source_status"], "SUCCESS")
        self.assertEqual(json.loads(row["authors_json"]), record["authors"])
        self.assertEqual(json.loads(row["meeting_json"]), record["meeting"])
        self.assertEqual(json.loads(row["session_json"]), record["session"])
        self.assertEqual(json.loads(row["abstract_json"]), record["abstract"])
        self.assertEqual(json.loads(row["source_metadata_json"]), record["source_metadata"])

    def test_write_xlsx_creates_one_sheet_with_filters_and_standard_formatting(self):
        row = {column: "" for column in export.REPORT_COLUMNS}
        row.update(
            {
                "source": "aacr",
                "record_id": "AACR2026-1",
                "abstract_number": "CT001",
                "title": "First-in-human study.",
                "first_author_name": "First Author",
                "authors_json": "[]",
            }
        )
        with tempfile.TemporaryDirectory() as directory:
            out_path = Path(directory) / "meeting_search.xlsx"
            export.write_xlsx([row], out_path)

            from openpyxl import load_workbook

            workbook = load_workbook(out_path)
            sheet = workbook.active

        self.assertEqual(workbook.sheetnames, ["Meeting records"])
        self.assertEqual([cell.value for cell in sheet[1]], export.REPORT_COLUMNS)
        self.assertEqual(sheet.freeze_panes, "A2")
        self.assertEqual(sheet.auto_filter.ref, sheet.dimensions)
        self.assertTrue(sheet["A1"].font.bold)
        self.assertEqual(sheet.row_dimensions[1].height, 15)
        self.assertEqual(sheet.row_dimensions[2].height, 15)
        self.assertEqual(sheet["A2"].value, "aacr")
        self.assertEqual(sheet["D2"].value, "First-in-human study.")

    def test_read_jsonl_validates_and_fails_fast_on_non_normalized_record(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.jsonl"
            path.write_text(json.dumps({"record_id": "old-shape", "title": "Study title"}) + "\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Invalid meeting_record.v1 record"):
                export.read_jsonl(path)


if __name__ == "__main__":
    unittest.main()
