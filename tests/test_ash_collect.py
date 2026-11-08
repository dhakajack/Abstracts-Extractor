import argparse
import json
import sys
import tempfile
import unittest
import urllib.error
from email.message import Message
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import ash_collect
import meeting_records


PROGRAM_HTML = """
<html><main>
<a href="session-details.aspx?sid=119330">Poster II</a>
<a href="/session-details.aspx?sid=119330">Poster II duplicate</a>
<a href="session-details.aspx?sid=119331">Poster III</a>
</main></html>
"""

SESSION_HTML = """
<html><main>
<div class="session-details">
  <div class="session-details-header">
    <h2 class="session-title">628. Aggressive Lymphomas: Cellular Therapies: Poster II</h2>
    <div class="session-program"><strong>Program:</strong> Poster Abstract Session</div>
  </div>
  <div class="session-meta-item">Sunday, December 13, 2026</div>
  <div class="session-meta-item">06:00 p.m. - 08:00 p.m.</div>
  <div class="session-meta-item">MCCNO - Hall F</div>
  <div id="ashcontent_pnlSessionKeywords"><h3>KEYWORDS</h3>Lymphoma, CAR-T</div>
</div>
<div class="associated-paper-item">
  <div class="paper-title">
    <a class="paper-title-link" href="paper-details.aspx?pid=691233">
      3681 Vispa-cel, an off-the-shelf CAR-T cell therapy
    </a>
  </div>
  <div class="paper-authors"><strong>Authors:</strong>
    <em><strong>Alice Smith, MD, MS</strong><sup>1,2</sup>,
    Alice Smith, MD, MS<sup>1,2</sup>,
    Bob O'Brien Jr, PhD<sup>3</sup></em>
  </div>
  <div class="paper-affiliations"><strong>Affiliations:</strong>
    <div><em><sup>1</sup> Royal Brisbane Hospital, Brisbane, Queensland, Australia</em></div>
    <div><em><sup>2</sup> University of Queensland, Brisbane, Queensland, Australia</em></div>
    <div><em><sup>3</sup> Atlantic Health System, Morristown, New Jersey, United States</em></div>
  </div>
</div>
<a href="/session-details.aspx?sid=119330&amp;Page=1&amp;PageSize=10">1</a>
<a href="/session-details.aspx?sid=119330&amp;Page=2&amp;PageSize=10">2</a>
</main></html>
"""

DETAIL_HTML = """
<html><main>
<div class="session-details">
  <div class="session-label">SESSION</div>
  <h2 class="session-title">628. Aggressive Lymphomas: Cellular Therapies: Poster II</h2>
</div>
<div class="session-details">
  <div class="session-label">PAPER</div>
  <h2 class="session-title">3681 Vispa-cel, an off-the-shelf CAR-T cell therapy</h2>
  <div id="ashcontent_pnlPaperAuthors">
    <h3>AUTHORS</h3><em><strong>Alice Smith, MD, MS</strong>, Bob O'Brien Jr, PhD<sup>2</sup></em>
  </div>
  <div id="ashcontent_pnlPaperAffiliations">
    <h3>AFFILIATIONS</h3><div><sup>2</sup> Atlantic Health System</div>
  </div>
  <div id="pnlPaperAbstract">
    <h3>ABSTRACT</h3>
    <p><strong>Background:</strong> Body text.</p>
    <p><strong>Results:</strong> More text.</p>
    Summary/Conclusion: Final text.
  </div>
  <div id="ashcontent_pnlPaperDisclosures"><h3>DISCLOSURES</h3>Alice Smith: Example - Consultancy</div>
</div>
<div id="ashcontent_pnlSessionKeywords"><h3>KEYWORDS</h3>Lymphoma, Clinical Trials</div>
</main></html>
"""


class FakeResponse:
    def __init__(self, body: str):
        self.body = body.encode("utf-8")
        self.headers = Message()
        self.headers["Content-Type"] = "text/html; charset=utf-8"

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class AshParsingTest(unittest.TestCase):
    def test_program_parser_deduplicates_session_urls(self):
        urls = ash_collect.parse_program_sessions(
            PROGRAM_HTML,
            "https://onlineprogram.hematology.org/results-program.aspx",
        )

        self.assertEqual(
            urls,
            [
                "https://onlineprogram.hematology.org/session-details.aspx?sid=119330",
                "https://onlineprogram.hematology.org/session-details.aspx?sid=119331",
            ],
        )

    def test_session_parser_maps_authors_and_rewrites_pagination_size(self):
        session, papers, pages = ash_collect.parse_session_page(
            SESSION_HTML,
            "https://onlineprogram.hematology.org/session-details.aspx?sid=119330&Page=1&PageSize=100",
        )

        self.assertEqual(session.session_id, "119330")
        self.assertEqual(session.program, "Poster Abstract Session")
        self.assertEqual(session.location, "MCCNO - Hall F")
        self.assertEqual(len(papers), 1)
        paper = papers[0]
        self.assertEqual(paper.paper_id, "691233")
        self.assertEqual(paper.abstract_number, "3681")
        self.assertEqual([author["name"] for author in paper.authors], ["Alice Smith", "Bob O'Brien Jr"])
        self.assertEqual(paper.authors[0]["role"], "Presenter")
        self.assertEqual(
            paper.authors[0]["affiliation"],
            "Royal Brisbane Hospital, Brisbane, Queensland, Australia",
        )
        self.assertEqual(paper.authors[0]["city"], "Brisbane")
        self.assertEqual(paper.authors[0]["country"], "Australia")
        self.assertEqual(
            paper.source_authors[0]["affiliation_markers"],
            ["1", "2"],
        )
        self.assertEqual(len(paper.source_authors[0]["affiliations"]), 2)
        self.assertTrue(any("Page=2" in url and "PageSize=100" in url for url in pages))

    def test_detail_parser_preserves_paragraphs_without_using_detail_authors(self):
        detail = ash_collect.parse_paper_detail(
            DETAIL_HTML,
            "https://onlineprogram.hematology.org/paper-details.aspx?pid=691233",
        )

        self.assertEqual(detail.paper_id, "691233")
        self.assertEqual(detail.abstract_number, "3681")
        self.assertEqual(detail.title, "Vispa-cel, an off-the-shelf CAR-T cell therapy")
        self.assertEqual(
            detail.abstract_text,
            "Background: Body text.\nResults: More text.\nSummary/Conclusion: Final text.",
        )
        self.assertIn("Consultancy", detail.disclosures)
        self.assertEqual(detail.keywords, ("Lymphoma", "Clinical Trials"))

    def test_record_is_valid_and_uses_session_author_mapping(self):
        session, papers, _pages = ash_collect.parse_session_page(
            SESSION_HTML,
            "https://onlineprogram.hematology.org/session-details.aspx?sid=119330",
        )
        detail = ash_collect.parse_paper_detail(
            DETAIL_HTML,
            "https://onlineprogram.hematology.org/paper-details.aspx?pid=691233",
        )

        record = ash_collect.paper_to_record(
            papers[0],
            detail,
            session,
            source="ash",
            record_prefix_value="ASH2026",
            meeting_name="ASH Annual Meeting",
            year="2026",
            detail_url="https://onlineprogram.hematology.org/paper-details.aspx?pid=691233",
            program_url=ash_collect.DEFAULT_PROGRAM_URL,
        )

        self.assertEqual(meeting_records.validate_json_record(record), [])
        self.assertEqual(record["record_id"], "ASH2026-691233")
        self.assertEqual(record["authors"][0]["name"], "Alice Smith")
        self.assertEqual(record["authors"][0]["country"], "Australia")
        self.assertEqual(record["session"]["start_local"], "2026-12-13T18:00:00-06:00")
        self.assertEqual(record["source_metadata"]["platform"], "ash_online_program")

    def test_credential_parser_preserves_name_suffix(self):
        name, credentials = ash_collect.split_author_credentials(
            "Roni Shouval Jr, M.D., Ph.D."
        )

        self.assertEqual(name, "Roni Shouval Jr")
        self.assertEqual(credentials, "M.D., Ph.D.")


class AshClientTest(unittest.TestCase):
    def test_cache_hit_avoids_network_and_delay(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            client = ash_collect.ASHClient(
                cache_dir=Path(temp_dir),
                delay=1.0,
                jitter=0.5,
            )
            with (
                mock.patch.object(
                    ash_collect.urllib.request,
                    "urlopen",
                    return_value=FakeResponse("<html>ok</html>"),
                ) as urlopen,
                mock.patch.object(ash_collect.random, "uniform", return_value=0.25),
                mock.patch.object(ash_collect.time, "sleep") as sleep,
            ):
                first = client.request_text("https://example.test/page")
                second = client.request_text("https://example.test/page")

            self.assertEqual(first, second)
            self.assertEqual(urlopen.call_count, 1)
            sleep.assert_called_once_with(1.25)

    def test_429_honors_retry_after_and_then_succeeds(self):
        headers = Message()
        headers["Retry-After"] = "7"
        error = urllib.error.HTTPError(
            "https://example.test/page",
            429,
            "Too Many Requests",
            headers,
            None,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            client = ash_collect.ASHClient(
                cache_dir=Path(temp_dir),
                delay=1.0,
                jitter=0.0,
                retries=2,
                retry_backoff=5.0,
            )
            with (
                mock.patch.object(
                    ash_collect.urllib.request,
                    "urlopen",
                    side_effect=[error, FakeResponse("<html>ok</html>")],
                ),
                mock.patch.object(ash_collect.random, "uniform", return_value=0.0),
                mock.patch.object(ash_collect.time, "sleep") as sleep,
            ):
                result = client.request_text("https://example.test/page")

        self.assertEqual(result, "<html>ok</html>")
        self.assertEqual(
            [call.args[0] for call in sleep.call_args_list],
            [1.0, 7.0, 1.0],
        )


class AshCollectTest(unittest.TestCase):
    def test_collect_streams_and_stops_at_limit(self):
        session_html = SESSION_HTML.replace(
            '<a href="/session-details.aspx?sid=119330&amp;Page=1&amp;PageSize=10">1</a>',
            "",
        ).replace(
            '<a href="/session-details.aspx?sid=119330&amp;Page=2&amp;PageSize=10">2</a>',
            "",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            args = argparse.Namespace(
                year="2026",
                meeting_name="ASH Annual Meeting",
                source="ash",
                record_prefix="ASH2026",
                out=temp_path / "ash.jsonl",
                cache_dir=temp_path / "cache",
                program_url=ash_collect.DEFAULT_PROGRAM_URL,
                programs=("Poster Abstract Session",),
                session_page_size=100,
                limit=1,
                delay=0.0,
                jitter=0.0,
                retries=1,
                retry_backoff=0.0,
                refresh_cache=False,
                meeting_time_zone=ash_collect.DEFAULT_MEETING_TIME_ZONE,
                user_agent=ash_collect.DEFAULT_USER_AGENT,
                quiet=True,
            )
            with (
                mock.patch.object(
                    ash_collect.ASHClient,
                    "program",
                    return_value=(
                        "https://onlineprogram.hematology.org/results-program.aspx",
                        PROGRAM_HTML,
                    ),
                ),
                mock.patch.object(
                    ash_collect.ASHClient,
                    "session",
                    return_value=(
                        "https://onlineprogram.hematology.org/session-details.aspx?sid=119330&Page=1&PageSize=100",
                        session_html,
                    ),
                ) as session_call,
                mock.patch.object(
                    ash_collect.ASHClient,
                    "paper",
                    return_value=(
                        "https://onlineprogram.hematology.org/paper-details.aspx?pid=691233",
                        DETAIL_HTML,
                    ),
                ) as paper_call,
            ):
                count = ash_collect.collect(args)

            self.assertEqual(count, 1)
            self.assertEqual(session_call.call_count, 1)
            self.assertEqual(paper_call.call_count, 1)
            records = [
                json.loads(line)
                for line in args.out.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(records[0]["record_id"], "ASH2026-691233")
            self.assertEqual(meeting_records.validate_json_record(records[0]), [])


if __name__ == "__main__":
    unittest.main()
