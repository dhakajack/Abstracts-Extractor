import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import asco_collect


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

    def test_normalize_detail_preserves_affiliation_and_adds_location_fields(self):
        raw_detail = {
            "data": {
                "presentation": {
                    "result": {
                        "contentId": "ASCO-1",
                        "url": {"path": "/abstract/1", "fqdn": "www.asco.org"},
                        "abstract": {
                            "abstractNumber": "1001",
                            "abstractTitle": "Phase 1 study of DrugA.",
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
                    }
                }
            }
        }

        record = asco_collect.normalize_detail(raw_detail)

        self.assertEqual(record["authors"][0]["affiliation"], "Memorial Sloan Kettering Cancer Center, New York, NY")
        self.assertEqual(record["authors"][0]["location"], "New York, NY")
        self.assertEqual(record["authors"][0]["city"], "New York")
        self.assertEqual(record["authors"][0]["country"], "United States")
        self.assertEqual(record["speakers"][0]["affiliation"], "Royal Marsden Hospital, London, United Kingdom")
        self.assertEqual(record["speakers"][0]["location"], "London, United Kingdom")
        self.assertEqual(record["speakers"][0]["city"], "London")
        self.assertEqual(record["speakers"][0]["country"], "United Kingdom")


if __name__ == "__main__":
    unittest.main()
