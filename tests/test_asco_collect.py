import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import asco_collect
import meeting_records


class AscoCollectTest(unittest.TestCase):
    def test_derive_location_from_us_state_suffix(self):
        affiliation = "Memorial Sloan Kettering Cancer Center, New York, NY"

        self.assertEqual(
            asco_collect.derive_location_from_affiliation(affiliation),
            {"location": "New York, NY", "city": "New York", "country": "United States"},
        )
        self.assertEqual(
            asco_collect.derive_location_from_affiliation("Allegheny Health Network, Pittsburgh, PA"),
            {"location": "Pittsburgh, PA", "city": "Pittsburgh", "country": "United States"},
        )

    def test_derive_location_from_city_country_suffix(self):
        affiliation = "Royal Marsden Hospital, London, United Kingdom"

        self.assertEqual(
            asco_collect.derive_location_from_affiliation(affiliation),
            {"location": "London, United Kingdom", "city": "London", "country": "United Kingdom"},
        )

    def test_derive_location_from_known_region_country_suffix(self):
        affiliation = "Nizam's Institute, Hyderabad, Telangana, India"

        self.assertEqual(
            asco_collect.derive_location_from_affiliation(affiliation),
            {"location": "Hyderabad, Telangana, India", "city": "Hyderabad", "country": "India"},
        )

    def test_derive_location_handles_complex_institution_prefix(self):
        affiliation = (
            "Division of Gynecologic Oncology, Research Institute, McGill University Health Centre, "
            "Gerald Bronfman Department of Oncology, McGill University, Montreal, QC, Canada"
        )

        self.assertEqual(
            asco_collect.derive_location_from_affiliation(affiliation),
            {"location": "Montreal, QC, Canada", "city": "Montreal", "country": "Canada"},
        )

    def test_derive_location_leaves_unparseable_affiliation_blank(self):
        self.assertEqual(asco_collect.derive_location_from_affiliation("Cancer Center"), {})
        self.assertEqual(asco_collect.derive_location_from_affiliation("Research Institute, Oncology Program"), {})

    def test_asco_detail_adapter_emits_normalized_record(self):
        raw_detail = {
            "data": {
                "presentation": {
                    "result": {
                        "contentId": "ASCO-1",
                        "uid": "PRESENTATION-ASCO-1",
                        "url": {"path": "/abstract/1", "fqdn": "www.asco.org"},
                        "abstract": {
                            "abstractId": "A-1",
                            "abstractNumber": "1001",
                            "abstractTitle": "Phase 1 study of DrugA.",
                            "doi": "10.1200/test",
                            "journalCitation": "J Clin Oncol test",
                            "fullBody": "<p>Body text.</p>",
                            "authors": [
                                {
                                    "order": 1,
                                    "role": "Author",
                                    "displayName": "First Author",
                                    "publicationOrganization": "Memorial Sloan Kettering Cancer Center, New York, NY",
                                }
                            ],
                        },
                        "presentation": {
                            "speakers": [
                                {
                                    "order": 1,
                                    "role": "Speaker",
                                    "displayName": "Speaker Author",
                                    "publicationOrganization": "Royal Marsden Hospital, London, United Kingdom",
                                }
                            ]
                        },
                        "meeting": {"meetingYear": 2026},
                        "session": {"contentId": "S-1", "title": "Developmental Therapeutics", "sessionType": "Oral Abstract"},
                    }
                }
            }
        }

        record = asco_collect.asco_detail_to_record(raw_detail)

        self.assertEqual(meeting_records.validate_json_record(record), [])
        self.assertEqual(record["schema_version"], "meeting_record.v1")
        self.assertEqual(record["source"], "asco")
        self.assertEqual(record["record_id"], "ASCO-1")
        self.assertEqual(record["abstract_number"], "1001")
        self.assertEqual(record["title"], "Phase 1 study of DrugA.")
        self.assertEqual(record["url"], "https://www.asco.org/abstract/1")
        self.assertEqual(record["doi"], "10.1200/test")
        self.assertEqual(record["journal_citation"], "J Clin Oncol test")
        self.assertEqual(record["meeting"], {"year": 2026})
        self.assertEqual(record["session"]["name"], "Developmental Therapeutics")
        self.assertEqual(record["abstract"]["id"], "A-1")
        self.assertEqual(record["abstract"]["text"], "Body text.")
        self.assertEqual(record["source_metadata"]["uid"], "PRESENTATION-ASCO-1")
        self.assertEqual(record["authors"][0]["affiliation"], "Memorial Sloan Kettering Cancer Center, New York, NY")
        self.assertEqual(record["authors"][0]["location"], "New York, NY")
        self.assertEqual(record["authors"][0]["city"], "New York")
        self.assertEqual(record["authors"][0]["country"], "United States")
        self.assertEqual(record["source_metadata"]["speakers"][0]["affiliation"], "Royal Marsden Hospital, London, United Kingdom")
        self.assertEqual(record["source_metadata"]["speakers"][0]["location"], "London, United Kingdom")
        self.assertEqual(record["source_metadata"]["speakers"][0]["city"], "London")
        self.assertEqual(record["source_metadata"]["speakers"][0]["country"], "United Kingdom")


if __name__ == "__main__":
    unittest.main()
