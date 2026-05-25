import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import ash_collect
import meeting_records


ABSTRACT_BODY = {
    "id": 1208649,
    "title": '"I feel like I\'m being recognized": caregiver perspectives',
    "manage_id": 292926,
    "ref": "abs25-4281",
    "short": "6206",
    "path": "https://meetings-api.hematology.org/api/abstract/vmpreview/292926",
    "type": "Abstract",
    "resourcetype": {"id": 1, "title": "manage pdf abstract"},
    "contenttype": {"name": "Poster"},
    "event": {"id": 687, "title": "ASH 2025 Annual Meeting", "manage_id": 2589, "manage_short": "ash2025"},
    "contentsession": {
        "id": 122742,
        "manage_id": 117709,
        "title": "903. Health Services and Quality Improvement: Myeloid Malignancies: Poster III",
        "starts_at": "2025-12-08T18:00:00.000Z",
        "ends_at": "2025-12-08T20:00:00.000Z",
        "starts_at_local": "2025-12-08T18:00:00-05:00",
        "ends_at_local": "2025-12-08T20:00:00-05:00",
        "room": {"id": 10723, "title": "OCCC - West Halls B3-B4"},
        "contentsessiontype": {"id": 9502, "name": "Poster Abstract Session"},
    },
    "authors": [
        {
            "id": 2279452,
            "firstname": "Jessica",
            "surname": "Cohen",
            "city": "Rochester",
            "country": "United States",
            "partner_id": 2280224,
            "partner_user": {
                "partner_user_id": 2280224,
                "credentials": "MD",
                "institute": "Wilmot Cancer Institute, University of Rochester Medical Center",
                "city_name": "Rochester",
                "country_name": "United States",
            },
            "user_affiliations": [
                {
                    "affiliationable": {"id": 1208649, "type": "Abstract"},
                    "affiliation": {
                        "institute": "University of Rochester Medical Center",
                        "city": "Rochester",
                        "district": "New York",
                        "country_name": "United States",
                    },
                }
            ],
        },
        {
            "id": 2289067,
            "firstname": "Conrad",
            "surname": "Wahl",
            "partner_user": {
                "partner_user_id": 2289711,
                "credentials": "BA",
                "institute": "University of Rochester Medical Center",
            },
        },
    ],
}


class AshRecordTest(unittest.TestCase):
    def test_vmrevolution_body_converts_to_valid_meeting_record(self):
        record = ash_collect.ash_body_to_record(
            ABSTRACT_BODY,
            source="ash",
            record_prefix_value="ASH2025",
            meeting_name_value="ASH Annual Meeting",
            year="2025",
            vm_event_id="687",
        )

        self.assertEqual(meeting_records.validate_json_record(record), [])
        self.assertEqual(record["record_id"], "ASH2025-1208649")
        self.assertEqual(record["abstract_number"], "6206")
        self.assertEqual(record["title"], '"I feel like I\'m being recognized": caregiver perspectives')
        self.assertEqual(record["meeting"]["name"], "ASH Annual Meeting")
        self.assertEqual(record["meeting"]["year"], "2025")
        self.assertEqual(record["session"]["type"], "Poster Abstract Session")
        self.assertEqual(record["authors"][0]["name"], "Jessica Cohen")
        self.assertEqual(record["authors"][0]["affiliation"], "University of Rochester Medical Center")
        self.assertEqual(record["authors"][0]["location"], "Rochester, New York, United States")
        self.assertEqual(record["authors"][0]["city"], "Rochester")
        self.assertEqual(record["authors"][0]["country"], "United States")
        self.assertEqual(record["authors"][1]["affiliation"], "University of Rochester Medical Center")
        self.assertEqual(record["source_metadata"]["platform"], "vmrevolution")
        self.assertEqual(record["source_metadata"]["source_authors"][0]["credentials"], "MD")

    def test_detail_resourcegroup_session_is_normalized(self):
        detail_body = dict(ABSTRACT_BODY)
        detail_body.pop("contentsession")
        detail_body["resourcegroup"] = {
            "resourcegroupcontentsession": {
                "id": 122742,
                "manage_id": 117709,
                "title": "903. Health Services and Quality Improvement: Myeloid Malignancies: Poster III",
                "starts_at_local": "2025-12-08T18:00:00-05:00",
                "room": {"id": 10723, "title": "OCCC - West Halls B3-B4"},
                "contentsessiontype": {"id": 9502, "name": "Poster Abstract Session"},
            }
        }

        record = ash_collect.ash_body_to_record(
            detail_body,
            record_prefix_value="ASH2025",
            meeting_name_value="ASH Annual Meeting",
            year="2025",
            vm_event_id="687",
        )

        self.assertEqual(meeting_records.validate_json_record(record), [])
        self.assertEqual(record["session"]["id"], 122742)
        self.assertEqual(record["session"]["type"], "Poster Abstract Session")
        self.assertEqual(record["session"]["location"], "OCCC - West Halls B3-B4")


class AshCollectTest(unittest.TestCase):
    def test_collect_writes_abstracts_and_skips_non_abstract_content(self):
        content_body = {
            "id": 1198836,
            "title": "Sound presentation twin",
            "type": "Content",
            "resourcetype": {"id": 5, "title": "sound presentation"},
            "event": {"id": 687, "title": "ASH 2025 Annual Meeting"},
            "authors": [],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            args = argparse.Namespace(
                vm_event_id="687",
                year="2025",
                meeting_name="ASH Annual Meeting",
                source="ash",
                record_prefix="ASH2025",
                out=temp_path / "ash.jsonl",
                cache_dir=temp_path / "cache",
                program_url=ash_collect.DEFAULT_PROGRAM_URL,
                page_size=2,
                start_page=1,
                max_pages=None,
                limit=0,
                fetch_details=False,
                include_content=False,
                delay=0.0,
                jitter=0.0,
                retries=1,
                retry_backoff=0.0,
                refresh_cache=False,
                api_base_url=ash_collect.DEFAULT_API_BASE_URL,
                basic_auth_username=ash_collect.DEFAULT_BASIC_AUTH_USERNAME,
                basic_auth_password=ash_collect.DEFAULT_BASIC_AUTH_PASSWORD,
                user_agent=ash_collect.DEFAULT_USER_AGENT,
                quiet=True,
            )
            with mock.patch.object(
                ash_collect.ASHClient,
                "media_items",
                side_effect=[
                    [
                        {"id": 1, "mediable_id": 1198836, "body": content_body},
                        {"id": 2, "mediable_id": 1208649, "body": ABSTRACT_BODY},
                    ],
                    [],
                ],
            ):
                count = ash_collect.collect(args)

            self.assertEqual(count, 1)
            records = [json.loads(line) for line in args.out.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["record_id"], "ASH2025-1208649")
            self.assertEqual(meeting_records.validate_json_record(records[0]), [])


if __name__ == "__main__":
    unittest.main()
