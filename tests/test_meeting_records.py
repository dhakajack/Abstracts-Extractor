import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import meeting_records


class MeetingRecordsTest(unittest.TestCase):
    def test_asco_normalized_record_coerces_to_meeting_record(self):
        raw = {
            "schema_version": meeting_records.SCHEMA_VERSION,
            "source": "asco",
            "record_id": "ASCO-P1",
            "abstract_number": "1001",
            "title": "Phase 1 study of DrugA.",
            "authors": [
                {
                    "name": "First Author",
                    "affiliation": "Cancer Center, Boston, MA",
                    "location": "Boston, MA",
                    "city": "Boston",
                    "country": "United States",
                    "order": 1,
                    "role": "Author",
                },
                {
                    "name": "Second Author",
                    "affiliation": "Other Center",
                    "location": "",
                    "city": "",
                    "country": "",
                    "order": 2,
                    "role": "Author",
                },
            ],
            "url": "https://asco.example/abstract/ASCO-P1",
            "doi": "10.1200/test",
            "journal_citation": "J Clin Oncol test",
            "meeting": {"name": "ASCO Annual Meeting", "year": 2026},
            "session": {"name": "Developmental Therapeutics"},
            "abstract": {"text": "Abstract text"},
            "source_metadata": {"uid": "uid-1"},
        }

        self.assertEqual(meeting_records.validate_json_record(raw), [])
        record = meeting_records.from_json_record(raw)

        self.assertEqual(record.source, "asco")
        self.assertEqual(record.record_id, "ASCO-P1")
        self.assertEqual(record.abstract_number, "1001")
        self.assertEqual(record.title, "Phase 1 study of DrugA.")
        self.assertEqual(record.first_author.name, "First Author")
        self.assertEqual(record.first_author_affiliation, "Cancer Center, Boston, MA")
        self.assertEqual(record.first_author_location, "Boston, MA")
        self.assertEqual(record.first_author.city, "Boston")
        self.assertEqual(record.first_author.country, "United States")
        self.assertEqual(record.url, "https://asco.example/abstract/ASCO-P1")
        self.assertEqual(record.doi, "10.1200/test")
        self.assertEqual(record.journal_citation, "J Clin Oncol test")
        self.assertEqual(record.meeting_name, "ASCO Annual Meeting")
        self.assertEqual(record.meeting_year, "2026")
        self.assertEqual(record.source_metadata["uid"], "uid-1")

    def test_rejects_non_normalized_record(self):
        with self.assertRaisesRegex(ValueError, "Invalid meeting_record.v1 record"):
            meeting_records.from_json_record({"record_id": "old-shape", "title": "Study title"})

    def test_validation_rejects_legacy_top_level_fields(self):
        raw = self.valid_record()
        raw["presentation_id"] = "old-id"
        raw["asco_url"] = "https://old.example"

        errors = meeting_records.validate_json_record(raw)

        self.assertIn("forbidden legacy field: presentation_id", errors)
        self.assertIn("forbidden legacy field: asco_url", errors)

    def test_validation_rejects_missing_required_fields(self):
        raw = self.valid_record()
        del raw["source_metadata"]

        self.assertEqual(errors_without_prefix(meeting_records.validate_json_record(raw)), ["missing required field: source_metadata"])

    def test_validation_rejects_old_author_fields(self):
        raw = self.valid_record()
        raw["authors"][0]["publicationOrganization"] = "Old affiliation"

        self.assertIn("authors[1] uses forbidden legacy field: publicationOrganization", meeting_records.validate_json_record(raw))

    def test_normalized_record_coerces_to_meeting_record(self):
        raw = {
            "schema_version": meeting_records.SCHEMA_VERSION,
            "source": "esmo",
            "record_id": "ESMO-24-7",
            "abstract_number": "LBA7",
            "title": "First results for XYZ-001 in melanoma.",
            "authors": [
                {
                    "name": "Maria Garcia",
                    "affiliation": "Hospital Clinic, Barcelona, Spain",
                    "location": "Barcelona, Spain",
                    "city": "Barcelona",
                    "country": "Spain",
                    "order": 1,
                    "role": "Author",
                }
            ],
            "url": "https://example.org/esmo/LBA7",
            "doi": "10.5555/esmo",
            "journal_citation": "Ann Oncol test",
            "meeting": {"name": "ESMO Congress", "year": 2024},
            "session": {"name": "Proffered Paper"},
            "abstract": {"text": "Abstract text"},
            "source_metadata": {"export_id": "row-7"},
        }

        record = meeting_records.from_json_record(raw)

        self.assertEqual(record.source, "esmo")
        self.assertEqual(record.record_id, "ESMO-24-7")
        self.assertEqual(record.abstract_number, "LBA7")
        self.assertEqual(record.title, "First results for XYZ-001 in melanoma.")
        self.assertEqual(record.first_author.name, "Maria Garcia")
        self.assertEqual(record.first_author_affiliation, "Hospital Clinic, Barcelona, Spain")
        self.assertEqual(record.first_author_location, "Barcelona, Spain")
        self.assertEqual(record.first_author.city, "Barcelona")
        self.assertEqual(record.first_author.country, "Spain")
        self.assertEqual(record.url, "https://example.org/esmo/LBA7")
        self.assertEqual(record.meeting_name, "ESMO Congress")
        self.assertEqual(record.meeting_year, "2024")
        self.assertEqual(record.source_metadata, {"export_id": "row-7"})

    def test_geographic_location_split_finds_country_before_region_suffix(self):
        self.assertEqual(
            meeting_records.split_geographic_location("Nagoya, Japan, Aichi"),
            ("Nagoya", "Japan"),
        )
        self.assertEqual(
            meeting_records.split_geographic_location("South San Francisco, United States of America, CA"),
            ("South San Francisco", "United States"),
        )

    def test_missing_authors_affiliations_and_url_are_empty_strings(self):
        raw = {
            "schema_version": meeting_records.SCHEMA_VERSION,
            "source": "aacr",
            "record_id": "AACR-1",
            "abstract_number": "CT001",
            "title": "Study title",
            "authors": [
                {
                    "name": "Only Author",
                    "affiliation": "",
                    "location": "",
                    "city": "",
                    "country": "",
                    "order": 1,
                    "role": "Author",
                }
            ],
            "url": "",
            "meeting": {},
            "session": {},
            "abstract": {},
            "source_metadata": {},
        }

        record = meeting_records.from_json_record(raw)

        self.assertEqual(record.first_author.name, "Only Author")
        self.assertEqual(record.first_author_affiliation, "")
        self.assertEqual(record.url, "")

        no_author_record = meeting_records.from_json_record({**raw, "record_id": "AACR-2", "authors": []})
        self.assertEqual(no_author_record.first_author.name, "")
        self.assertEqual(no_author_record.first_author.affiliation, "")
        self.assertEqual(no_author_record.first_author.location, "")

    def test_nonnumeric_abstract_numbers_are_preserved(self):
        raw = {
            "schema_version": meeting_records.SCHEMA_VERSION,
            "source": "ash",
            "record_id": "ASH-e23012",
            "abstract_number": "e23012",
            "title": "Study title",
            "authors": [],
            "url": "",
            "meeting": {},
            "session": {},
            "abstract": {},
            "source_metadata": {},
        }

        record = meeting_records.from_json_record(raw)

        self.assertEqual(record.abstract_number, "e23012")
        self.assertEqual(record.title, "Study title")

    def valid_record(self):
        return {
            "schema_version": meeting_records.SCHEMA_VERSION,
            "source": "test",
            "record_id": "TEST-1",
            "title": "Study title",
            "authors": [
                {
                    "name": "First Author",
                    "affiliation": "",
                    "location": "",
                    "city": "",
                    "country": "",
                    "order": 1,
                    "role": "Author",
                }
            ],
            "url": "",
            "meeting": {},
            "session": {},
            "abstract": {},
            "source_metadata": {},
        }


def errors_without_prefix(errors):
    return errors


if __name__ == "__main__":
    unittest.main()
