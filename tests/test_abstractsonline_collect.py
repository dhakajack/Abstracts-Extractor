import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import abstractsonline_collect
import meeting_records


AUTHOR_BLOCK = """
<b>Daniela Miliziano</b><sup>1</sup>, Julia K. Rotow<sup>2</sup>,
Michael Bonner B. Foote<sup>2</sup><sup>3</sup>, Mihaela Aldea<sup>1</sup>
<br><br/>
<sup>1</sup>Department of Medical Oncology, Gustave Roussy, International Center for Thoracic Cancers, Villejuif, France,
<sup>2</sup>Lowe Center for Thoracic Oncology, Dana-Farber Cancer Institute, Boston, Massachusetts, MA,
<sup>3</sup>Princess Margaret Cancer Centre, Toronto, ON, Canada
"""

EMPTY_SUP_AUTHOR_BLOCK = """
<b>Zhihu (Jeff) Ding*</b><sup></sup>, Xiang Liu*<sup></sup>,
Barbara K. Robens<sup></sup><br><br/>Blueprint Medicines, Cambridge, MA
"""

PRESENTER_AUTHOR_BLOCK = """
<presenter><i>Jennifer Griffin</i></presenter>,
<presenter><i>J.Scott Lee</i></presenter>,
<presenter><u><i>Philip Chamberlain</i></u></presenter>.
Neomorph, Inc., San Diego, CA
"""

PLAIN_AUTHOR_BLOCK = """
<b>G. Hernandez</b>, K. A. Doshi, M. Armanini; <br/>
Sutro Biopharma, Inc., South San Francisco, CA
"""

FOOTNOTE_AUTHOR_BLOCK = """
<b>Apeng Liang*,#</b><sup></sup>, Shengli Dong*,#<sup></sup>,
Shaoqing Chen*<sup></sup><br><br/>TYK Medicines, Inc., Changxing, Zhejiang, China
"""


PRESENTATION_DETAIL = {
    "Id": "9771",
    "PresentationNumber": "2434",
    "Title": "Prognostic and predictive effects of <i>TP53</i> alteration",
    "Abstract": "<b>Background:</b> Body text.<br><b>Methods:</b> More text.",
    "AuthorBlock": AUTHOR_BLOCK,
    "PresenterDisplayName": "Daniela Miliziano, MD (hc)",
    "PresenterKey": "presenter-guid",
    "SessionId": "263",
    "SessionTitle": "Biomarkers Predictive of Therapeutic Benefit 3",
    "Start": "2026-04-20T09:00:00",
    "End": "2026-04-20T12:00:00",
    "PosterboardNumber": "4",
    "PositionInSession": "4",
    "Activity": "Abstract Submission",
    "Status": "Presenting",
    "AdditionalFields": [
        {"Name": "Topics", "Value": "Clinical Research; Biomarkers"},
        {"Name": "Keywords", "Value": "TP53; NSCLC"},
    ],
}


MEETING = {
    "ID": "21436",
    "AssociationAbbreviation": "AACR",
    "AssociationName": "American Association for Cancer Research",
    "Name": "AACR 2026",
    "ShortName": "AACR 2026",
    "Dates": "April 17-22, 2026",
    "Start": "2026-04-17T00:00:00",
    "End": "2026-04-22T00:00:00",
    "Location": "San Diego Convention Center, San Diego, CA",
    "CSlideEventId": "8407",
    "CSlideEventShortName": "coasis_21436",
}


SESSION = {
    "Id": "263",
    "Number": "PO.CL01.03",
    "Title": "Biomarkers Predictive of Therapeutic Benefit 3",
    "Date": "2026-04-20",
    "Start": "2026-04-20T09:00:00",
    "End": "2026-04-20T12:00:00",
    "StartTime": "9:00AM",
    "Location": "Section 40",
    "AdditionalFields": [
        {"Name": "SessionName", "Value": "Poster Session"},
        {"Name": "AACRTrackAll", "Value": "Clinical Research"},
    ],
}


class AbstractsOnlineAuthorParsingTest(unittest.TestCase):
    def test_parse_author_block_maps_affiliations_and_preserves_display_names(self):
        authors, source_authors = abstractsonline_collect.parse_author_block(AUTHOR_BLOCK)

        self.assertEqual([author["name"] for author in authors], [
            "Daniela Miliziano",
            "Julia K. Rotow",
            "Michael Bonner B. Foote",
            "Mihaela Aldea",
        ])
        self.assertEqual(authors[0]["affiliation"], "Department of Medical Oncology, Gustave Roussy, International Center for Thoracic Cancers, Villejuif, France")
        self.assertEqual(authors[0]["location"], "Villejuif, France")
        self.assertEqual(authors[0]["city"], "Villejuif")
        self.assertEqual(authors[0]["country"], "France")
        self.assertEqual(authors[1]["location"], "Boston, Massachusetts, MA")
        self.assertEqual(authors[1]["city"], "Boston")
        self.assertEqual(authors[1]["country"], "United States")
        self.assertEqual(authors[2]["affiliation"], authors[1]["affiliation"])
        self.assertEqual(source_authors[2]["affiliation_markers"], ["2", "3"])
        self.assertEqual(source_authors[2]["selected_affiliation_marker"], "2")
        self.assertTrue(source_authors[0]["is_bold"])

    def test_derive_location_handles_canadian_country_suffix(self):
        value = "Princess Margaret Cancer Centre, Toronto, ON, Canada"

        self.assertEqual(
            abstractsonline_collect.derive_location_from_affiliation(value),
            {"location": "Toronto, ON, Canada", "city": "Toronto", "country": "Canada"},
        )

    def test_derive_location_handles_us_country_suffix(self):
        value = "Cancer Center, Boston, MA, USA"

        self.assertEqual(
            abstractsonline_collect.derive_location_from_affiliation(value),
            {"location": "Boston, MA, USA", "city": "Boston", "country": "United States"},
        )

    def test_derive_location_handles_inverted_korea_country_name(self):
        value = "Yonsei Cancer Center, Seoul, Korea, Republic of"

        self.assertEqual(
            abstractsonline_collect.derive_location_from_affiliation(value),
            {"location": "Seoul, Korea, Republic of", "city": "Seoul", "country": "South Korea"},
        )

    def test_derive_location_uses_subdivision_before_country_for_non_us_locations(self):
        value = "TYK Medicines, Inc., Changxing, Zhejiang, China"

        self.assertEqual(
            abstractsonline_collect.derive_location_from_affiliation(value),
            {"location": "Changxing, Zhejiang, China", "city": "Changxing", "country": "China"},
        )

    def test_derive_location_does_not_treat_china_municipality_as_province_tail(self):
        value = "Ruijin Hospital, Shanghai, China"

        self.assertEqual(
            abstractsonline_collect.derive_location_from_affiliation(value),
            {"location": "Shanghai, China", "city": "Shanghai", "country": "China"},
        )

    def test_empty_superscript_block_uses_unnumbered_affiliation_and_strips_asterisk(self):
        authors, source_authors = abstractsonline_collect.parse_author_block(EMPTY_SUP_AUTHOR_BLOCK)

        self.assertEqual([author["name"] for author in authors], ["Zhihu (Jeff) Ding", "Xiang Liu", "Barbara K. Robens"])
        self.assertEqual(authors[0]["affiliation"], "Blueprint Medicines, Cambridge, MA")
        self.assertEqual(authors[0]["location"], "Cambridge, MA")
        self.assertEqual(authors[0]["country"], "United States")
        self.assertEqual(source_authors[0]["affiliation_markers"], [])

    def test_presenter_author_block_without_superscripts_is_parsed(self):
        authors, source_authors = abstractsonline_collect.parse_author_block(PRESENTER_AUTHOR_BLOCK)

        self.assertEqual([author["name"] for author in authors], ["Jennifer Griffin", "J.Scott Lee", "Philip Chamberlain"])
        self.assertEqual(authors[0]["affiliation"], "Neomorph, Inc., San Diego, CA")
        self.assertEqual(authors[0]["location"], "San Diego, CA")
        self.assertEqual(authors[0]["city"], "San Diego")
        self.assertEqual(source_authors[2]["is_underlined"], True)

    def test_plain_author_block_without_superscripts_is_parsed(self):
        authors, source_authors = abstractsonline_collect.parse_author_block(PLAIN_AUTHOR_BLOCK)

        self.assertEqual([author["name"] for author in authors], ["G. Hernandez", "K. A. Doshi", "M. Armanini"])
        self.assertEqual(authors[0]["affiliation"], "Sutro Biopharma, Inc., South San Francisco, CA")
        self.assertEqual(authors[0]["location"], "South San Francisco, CA")
        self.assertEqual(authors[0]["country"], "United States")
        self.assertTrue(source_authors[0]["is_bold"])

    def test_footnote_symbols_are_stripped_from_empty_superscript_author_names(self):
        authors, _source_authors = abstractsonline_collect.parse_author_block(FOOTNOTE_AUTHOR_BLOCK)

        self.assertEqual([author["name"] for author in authors], ["Apeng Liang", "Shengli Dong", "Shaoqing Chen"])
        self.assertEqual(authors[0]["affiliation"], "TYK Medicines, Inc., Changxing, Zhejiang, China")
        self.assertEqual(authors[0]["city"], "Changxing")
        self.assertEqual(authors[0]["country"], "China")


class AbstractsOnlineRecordTest(unittest.TestCase):
    def test_detail_converts_to_valid_meeting_record(self):
        record = abstractsonline_collect.abstractsonline_detail_to_record(
            PRESENTATION_DETAIL,
            meeting=MEETING,
            session=SESSION,
            search_hit={"Id": "9771", "Head": "Apr 20 2026 9:00AM"},
            source="aacr",
            record_prefix_value="AACR2026",
            meeting_name_value="AACR Annual Meeting",
            year="2026",
            planner_url_value="https://www.abstractsonline.com/pp8/#!/21436",
        )

        self.assertEqual(meeting_records.validate_json_record(record), [])
        self.assertEqual(record["source"], "aacr")
        self.assertEqual(record["record_id"], "AACR2026-9771")
        self.assertEqual(record["abstract_number"], "2434")
        self.assertEqual(record["title"], "Prognostic and predictive effects of TP53 alteration")
        self.assertEqual(record["url"], "https://www.abstractsonline.com/pp8/#!/21436")
        self.assertEqual(record["meeting"]["name"], "AACR Annual Meeting")
        self.assertEqual(record["meeting"]["year"], "2026")
        self.assertEqual(record["meeting"]["id"], "21436")
        self.assertEqual(record["session"]["id"], "263")
        self.assertEqual(record["session"]["type"], "Poster Session")
        self.assertEqual(record["abstract"]["text"], "Background: Body text.\nMethods: More text.")
        self.assertEqual(record["source_metadata"]["platform"], "abstractsonline")
        self.assertEqual(record["source_metadata"]["presentation_id"], "9771")
        self.assertEqual(record["source_metadata"]["topics"], ["Clinical Research", "Biomarkers"])
        self.assertIn("author_block_html", record["source_metadata"])


class FakeClient:
    def __init__(self):
        self.presentations_fetched = []

    def module_status(self, meeting_id):
        return {"Status": "Active"}

    def meeting(self, meeting_id):
        return MEETING

    def create_presentation_search(self, meeting_id, phrase):
        return {"SearchId": "1485", "Count": "2", "Status": "Not Started"}

    def search_status(self, meeting_id, search_id):
        return {"SearchId": search_id, "Count": "2", "Status": "Complete"}

    def search_results(self, meeting_id, search_id, *, page, page_size, sort):
        return {
            "Results": [
                {"Id": "9771", "Type": "Presentation"},
                {"Id": "already", "Type": "Presentation"},
            ],
        }

    def presentation(self, meeting_id, presentation_id):
        self.presentations_fetched.append(presentation_id)
        return {**PRESENTATION_DETAIL, "Id": presentation_id}

    def session(self, meeting_id, session_id):
        return SESSION


class AbstractsOnlineCollectTest(unittest.TestCase):
    def test_collect_writes_new_normalized_records_and_skips_existing_ids(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            out_path = Path(temp_dir) / "aacr.jsonl"
            existing = abstractsonline_collect.abstractsonline_detail_to_record(
                {**PRESENTATION_DETAIL, "Id": "already"},
                meeting=MEETING,
                session=SESSION,
                source="aacr",
                record_prefix_value="AACR2026",
                meeting_name_value="AACR Annual Meeting",
                year="2026",
                planner_url_value="https://www.abstractsonline.com/pp8/#!/21436",
            )
            abstractsonline_collect.append_jsonl(out_path, existing)
            fake_client = FakeClient()
            args = argparse.Namespace(
                meeting_id="21436",
                year="2026",
                meeting_name="AACR Annual Meeting",
                source="aacr",
                record_prefix="AACR2026",
                out=out_path,
                cache_dir=Path(temp_dir) / "cache",
                query="*",
                sort="1",
                page_size=100,
                start_page=1,
                max_pages=1,
                limit=0,
                delay=0.0,
                jitter=0.0,
                retries=1,
                retry_backoff=0.0,
                max_poll_attempts=2,
                poll_interval=0.0,
                refresh_cache=False,
                api_base_url="https://www.abstractsonline.com/oe3",
                planner_base_url="https://www.abstractsonline.com/pp8/",
                user_agent=abstractsonline_collect.DEFAULT_USER_AGENT,
                quiet=True,
            )

            with mock.patch.object(abstractsonline_collect, "AbstractsOnlineClient", return_value=fake_client):
                count = abstractsonline_collect.collect(args)

            records = [json.loads(line) for line in out_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(count, 1)
            self.assertEqual([record["record_id"] for record in records], ["AACR2026-already", "AACR2026-9771"])
            self.assertEqual(fake_client.presentations_fetched, ["9771"])
            self.assertEqual(meeting_records.validate_json_record(records[-1]), [])


if __name__ == "__main__":
    unittest.main()
