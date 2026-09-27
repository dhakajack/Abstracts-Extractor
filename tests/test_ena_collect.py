import argparse
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import ena_collect
import meeting_records
import meeting_spreadsheet_export
import title_drug_report


POSTER = {
    "@id": "0000997820_0",
    "personId": "0002445940",
    "isInvited": False,
    "personFirstName": "Richard",
    "personLastName": "Gorlick",
    "personCountry": "USA",
    "function": "Poster",
    "subject": "Translational validation of <i>uPARAP</i> as an ADC target",
    "catalogNumber": "51",
    "presentationNumber": "PB-051",
    "selectedFor": "Poster",
    "abstractText": "<br/>Abstract will be available as of 4 November (with consent of the author)",
    "coAuthors": [],
    "abstractKeywords": [],
    "institute": "The University of Texas MD Anderson Cancer Center",
    "isPresentationReceived": True,
    "hasDocuments": False,
}

ORAL = {
    "@id": "0000999000_0",
    "personId": "0002000001",
    "isInvited": False,
    "personFirstName": "Timothy A",
    "personLastName": "Yap",
    "personCountry": "United Kingdom",
    "function": "ORAL speaker",
    "subject": "Phase 1 trial of an investigational inhibitor",
    "catalogNumber": "1",
    "presentationNumber": "",
    "abstractText": None,
    "coAuthors": [],
    "institute": "MD Anderson Cancer Center",
}

SESSION = {
    "sessionTypeId": "0000008320",
    "@id": "session_0000117641_0",
    "sessionTypeDescription": "Poster Session",
    "description": "Antibody-drug conjugates",
    "start": "2026-11-18T00:00:00",
    "end": "2026-11-18T00:00:00",
    "code": "PP03",
    "roomName": "Exhibition Hall",
    "isPosterSession": True,
    "presentations": [POSTER],
}


def args_for(temp_path: Path) -> argparse.Namespace:
    return argparse.Namespace(
        year="2026",
        meeting_slug=None,
        meeting_name="EORTC-NCI-AACR Symposium",
        record_prefix=None,
        out=temp_path / "ena.jsonl",
        cache_dir=temp_path / "cache",
        limit=0,
        delay=0.0,
        jitter=0.0,
        retries=2,
        retry_backoff=0.0,
        refresh_cache=False,
        base_url="https://cm.eortc.org",
        user_agent=ena_collect.DEFAULT_USER_AGENT,
        quiet=True,
    )


class ENAParsingTest(unittest.TestCase):
    def test_discovers_bootstrap_urls_and_parses_successful_form_controls(self):
        config = '<script>var url = "/cmsearchableprogramme/conferencemanager/programme/personid/anonymous/ena2026/normal/token";</script>'
        programme = """
        <form id="CM_W3_Host_RegistrationID">
          <input name="__RequestVerificationToken" value="verify">
          <input name="PersonID" value="anonymous">
          <input name="ignored" value="x" disabled>
          <input type="checkbox" name="unchecked" value="yes">
          <input type="checkbox" name="checked" value="yes" checked>
          <select name="PersonInfoCountryCode"><option value="AF" selected>Afghanistan</option></select>
        </form>
        <script>create("/cmSearchableProgramme/conferencemanager/CM_W3_SearchableProgram/CreateMainView/ena2026/normal")</script>
        """

        self.assertEqual(
            ena_collect.discover_programme_url(config, "https://cm.eortc.org"),
            "https://cm.eortc.org/cmsearchableprogramme/conferencemanager/programme/personid/anonymous/ena2026/normal/token",
        )
        self.assertEqual(
            ena_collect.discover_main_view_url(programme, "https://cm.eortc.org"),
            "https://cm.eortc.org/cmSearchableProgramme/conferencemanager/CM_W3_SearchableProgram/CreateMainView/ena2026/normal",
        )
        self.assertEqual(
            ena_collect.parse_form(programme, "CM_W3_Host_RegistrationID").fields,
            [
                ("__RequestVerificationToken", "verify"),
                ("PersonID", "anonymous"),
                ("checked", "yes"),
                ("PersonInfoCountryCode", "AF"),
            ],
        )

    def test_extracts_jwt_or_ajax_setup_token(self):
        jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJhbm9ueW1vdXMifQ.signature"
        self.assertEqual(ena_collect.extract_bearer_token(f"<script>var token='{jwt}'</script>"), jwt)
        self.assertEqual(
            ena_collect.extract_bearer_token('<script>jQuery.fn.cmspgIsAjaxSetup.token="fallback";</script>'),
            "fallback",
        )

    def test_bootstrap_submits_dynamic_registration_form(self):
        client = ena_collect.ENAClient(Path("unused"), "ena2026", delay=0.0, jitter=0.0)
        config = '<script>var url="/cmsearchableprogramme/conferencemanager/programme/personid/anonymous/ena2026/normal/hash";</script>'
        programme = """
          <form id="CM_W3_Host_RegistrationID">
            <input name="__RequestVerificationToken" value="verification">
            <input name="PersonID" value="anonymous">
          </form>
          <script>f("/CM_W3_SearchableProgram/CreateMainView/ena2026/normal")</script>
        """
        main = '<script>cmspgIsAjaxSetup.token="api-token"</script>'

        with mock.patch.object(client, "_request_text", side_effect=[config, programme, main]) as request_text:
            client.bootstrap()

        self.assertEqual(client.bearer_token, "api-token")
        post_call = request_text.call_args_list[2]
        self.assertEqual(post_call.kwargs["method"], "POST")
        self.assertIn(b"__RequestVerificationToken=verification", post_call.kwargs["data"])
        self.assertIn(b"PersonID=anonymous", post_call.kwargs["data"])


class ENANormalizationTest(unittest.TestCase):
    def record(self, presentation, session=SESSION):
        return ena_collect.presentation_to_record(
            presentation,
            session,
            year="2026",
            meeting_name="EORTC-NCI-AACR Symposium",
            slug="ena2026",
            prefix="ENA2026",
            base_url="https://cm.eortc.org",
        )

    def test_pre_embargo_poster_is_valid_and_omits_placeholder(self):
        record = self.record(POSTER)

        self.assertEqual(meeting_records.validate_json_record(record), [])
        self.assertEqual(record["record_id"], "ENA2026-0000997820_0")
        self.assertEqual(record["abstract_number"], "PB-051")
        self.assertEqual(record["title"], "Translational validation of uPARAP as an ADC target")
        self.assertEqual(record["authors"][0]["name"], "Richard Gorlick")
        self.assertEqual(record["authors"][0]["affiliation"], "The University of Texas MD Anderson Cancer Center")
        self.assertEqual(record["authors"][0]["country"], "United States")
        self.assertNotIn("text", record["abstract"])
        self.assertNotIn("abstract_html", record["source_metadata"])

    def test_oral_abstract_uses_catalog_number(self):
        session = {**SESSION, "presentations": [ORAL], "sessionTypeDescription": "Plenary Session", "description": "Proffered Papers"}
        record = self.record(ORAL, session)

        self.assertTrue(ena_collect.is_abstract_presentation(ORAL))
        self.assertEqual(record["abstract_number"], "1")
        self.assertEqual(record["abstract"]["type"], "ORAL speaker")

    def test_filters_invited_and_schedule_only_items(self):
        invited = {**ORAL, "isInvited": True}
        qa = {**ORAL, "function": "", "subject": "<span>Q&amp;A</span>"}
        speaker = {**ORAL, "function": "Speaker"}

        self.assertFalse(ena_collect.is_abstract_presentation(invited))
        self.assertFalse(ena_collect.is_abstract_presentation(qa))
        self.assertFalse(ena_collect.is_abstract_presentation(speaker))
        self.assertTrue(ena_collect.is_abstract_presentation({**ORAL, "function": "Poster Spotlight"}))

    def test_post_embargo_abstract_and_coauthors_are_normalized(self):
        released = {
            **POSTER,
            "abstractText": "<p><b>Background:</b> First-in-human results.</p><p>Methods: Dose escalation.</p>",
            "abstractKeywords": [{"description": "Antibody-drug conjugates"}, "Phase I"],
            "coAuthors": [
                {"firstName": "Jane", "lastName": "Doe", "institution": "Example University", "country": "France"},
                {"displayName": "Richard Gorlick", "institution": "Duplicate presenter"},
                "John Smith",
            ],
        }
        record = self.record(released)

        self.assertEqual(record["record_id"], "ENA2026-0000997820_0")
        self.assertEqual(record["abstract"]["text"], "Background: First-in-human results. Methods: Dose escalation.")
        self.assertEqual(record["abstract"]["keywords"], ["Antibody-drug conjugates", "Phase I"])
        self.assertEqual([author["name"] for author in record["authors"]], ["Richard Gorlick", "Jane Doe", "John Smith"])
        self.assertEqual(record["authors"][1]["affiliation"], "Example University")
        self.assertIn("<p>", record["source_metadata"]["abstract_html"])

    def test_record_is_compatible_with_downstream_readers(self):
        record = self.record(POSTER)
        meeting_record = meeting_records.from_json_record(record)
        row = meeting_spreadsheet_export.build_rows([record])[0]
        title_row = title_drug_report.build_rows([record], [], argparse.Namespace(first_author=None, author=None, drug=None))[0]

        self.assertEqual(meeting_record.first_author.name, "Richard Gorlick")
        self.assertEqual(row["presentation_type"], "Poster")
        self.assertEqual(title_row["record_id"], "ENA2026-0000997820_0")


class ENAClientTest(unittest.TestCase):
    def test_json_cache_is_reused_and_refresh_bypasses_it(self):
        with tempfile.TemporaryDirectory() as directory:
            client = ena_collect.ENAClient(Path(directory), "ena2026", delay=0.0, jitter=0.0)
            client.bearer_token = "token"
            with mock.patch.object(client, "_request_text", return_value='{"sessions": []}') as request_text:
                first = client.request_json("POST", "/api/test", {"value": 1})
                second = client.request_json("POST", "/api/test", {"value": 1})
                client.refresh_cache = True
                third = client.request_json("POST", "/api/test", {"value": 1})

            self.assertEqual(first, second)
            self.assertEqual(second, third)
            self.assertEqual(request_text.call_count, 2)

    def test_401_rebootstraps_once_and_retries(self):
        with tempfile.TemporaryDirectory() as directory:
            client = ena_collect.ENAClient(Path(directory), "ena2026", delay=0.0, jitter=0.0, retries=1, retry_backoff=0.0)
            client.bearer_token = "expired"
            unauthorized = urllib.error.HTTPError("https://example.test", 401, "Unauthorized", {}, io.BytesIO())

            def bootstrap():
                client.bearer_token = "renewed"

            with mock.patch.object(client, "bootstrap", side_effect=bootstrap) as bootstrap_mock, mock.patch.object(
                client, "_request_text", side_effect=[unauthorized, '{"ok": true}']
            ):
                result = client.request_json("GET", "/api/test")

            self.assertEqual(result, {"ok": True})
            bootstrap_mock.assert_called_once_with()

    def test_response_header_rotates_bearer_token(self):
        class Response:
            headers = {"covr-cmhost-set-authorization": "rotated"}

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return b"{}"

        client = ena_collect.ENAClient(Path("unused"), "ena2026", delay=0.0, jitter=0.0)
        client.bearer_token = "old"
        client.opener = mock.Mock()
        client.opener.open.return_value = Response()

        client._read(urllib.request.Request("https://example.test"))

        self.assertEqual(client.bearer_token, "rotated")


class ENACollectTest(unittest.TestCase):
    def test_atomic_writer_preserves_existing_output_when_validation_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ena.jsonl"
            path.write_text("existing\n", encoding="utf-8")

            with self.assertRaises(ValueError):
                ena_collect.write_jsonl_atomic([{"record_id": "invalid"}], path)

            self.assertEqual(path.read_text(encoding="utf-8"), "existing\n")

    def test_collect_fetches_each_relevant_session_once_filters_and_replaces_output(self):
        invited = {**ORAL, "@id": "invited", "isInvited": True}
        spotlight = {**POSTER, "@id": "spotlight", "presentationNumber": "PB-001", "function": "Poster Spotlight"}
        summary = {"sessions": [{**SESSION, "presentations": [POSTER, invited]}, {**SESSION, "@id": "session_second", "presentations": [spotlight]}]}
        details = {
            "session_0000117641_0": {**SESSION, "presentations": [POSTER, invited]},
            "session_second": {**SESSION, "@id": "session_second", "presentations": [spotlight]},
        }

        class FakeClient:
            instances = []

            def __init__(self, **kwargs):
                self.calls = []
                self.instances.append(self)

            def sessions(self):
                return summary

            def session_detail(self, session_id):
                self.calls.append(session_id)
                return details[session_id]

        with tempfile.TemporaryDirectory() as directory:
            temp_path = Path(directory)
            args = args_for(temp_path)
            args.out.write_text("stale output\n", encoding="utf-8")
            with mock.patch.object(ena_collect, "ENAClient", FakeClient):
                count = ena_collect.collect(args)
            records = [json.loads(line) for line in args.out.read_text(encoding="utf-8").splitlines()]

        self.assertEqual(count, 2)
        self.assertEqual(FakeClient.instances[0].calls, ["session_0000117641_0", "session_second"])
        self.assertEqual([record["abstract_number"] for record in records], ["PB-001", "PB-051"])
        self.assertNotIn("stale output", json.dumps(records))
        self.assertTrue(all(meeting_records.validate_json_record(record) == [] for record in records))

    def test_limit_stops_after_requested_records(self):
        summary = {"sessions": [{**SESSION, "presentations": [POSTER]}, {**SESSION, "@id": "session_unused", "presentations": [POSTER]}]}

        class FakeClient:
            calls = []

            def __init__(self, **kwargs):
                pass

            def sessions(self):
                return summary

            def session_detail(self, session_id):
                self.calls.append(session_id)
                return SESSION

        with tempfile.TemporaryDirectory() as directory:
            args = args_for(Path(directory))
            args.limit = 1
            with mock.patch.object(ena_collect, "ENAClient", FakeClient):
                count = ena_collect.collect(args)

        self.assertEqual(count, 1)
        self.assertEqual(FakeClient.calls, ["session_0000117641_0"])


if __name__ == "__main__":
    unittest.main()
