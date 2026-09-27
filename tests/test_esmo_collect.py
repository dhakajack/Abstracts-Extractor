import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import esmo_collect
import meeting_records
import title_drug_report


POSTER_HTML = """
<html><body>
<div class="page-top"><h3>Found 2 Presentations For Request <span>"*"</span></h3></div>
<div class="list-view">
  <div class="card presentation" data-id="550">
    <div class="card-header">
      <span class="label p a-pt" title="Presentation Topic" data-search="pt~63">NSCLC, metastatic</span>
    </div>
    <div class="card-block">
      <h4 class="card-title">CN14 - A mobile app-supported study of osimertinib</h4>
      <div class="details property-auto-width">
        <div class="property-container internal p">
          <div class="info">Presentation Number</div>
          <div class="property">CN14</div>
        </div>
        <div class="property-container internal p">
          <div class="info">Speakers</div>
          <div class="property"><ul class="persons">
            <li>Yasemin Ciraci Yasar<small> (Erzurum, Turkiye)</small></li>
          </ul></div>
        </div>
        <div class="property-container internal p">
          <div class="info">Authors</div>
          <div class="property"><ul class="persons">
            <li>Yasemin Ciraci Yasar<small> (Erzurum, Turkiye)</small></li>
            <li>Mehtap Tan<small> (Erzurum, Turkiye)</small></li>
          </ul></div>
        </div>
      </div>
      <div class="item-content">
        <ul class="nav nav-pills"><li><a>Abstract</a></li></ul>
        <h4 class="section-title">Background</h4>
        <p>This full abstract body must never be serialized.</p>
        <h4 class="section-title">Methods</h4>
        <p>More body text.</p>
      </div>
    </div>
  </div>
  <a class="next-page-anchor" href="/esmo2025/attendee/confcal_2/presentation?q=%2A&amp;p=2"></a>
</div>
</body></html>
"""


PRESENTATION_HTML = """
<html><body>
<div class="list-view">
  <div class="card presentation" data-id="18">
    <div class="card-header">
      <span class="label st-1" title="Session Type" data-search="st~1">Educational session</span>
    </div>
    <div class="card-block">
      <h4 class="card-title">AI-based drug discovery for oncology</h4>
      <div class="details property-auto-width">
        <div class="property-container internal p">
          <div class="info">Speakers</div>
          <div class="property"><ul class="persons">
            <li>Ada Example<small> (Paris, France)</small></li>
          </ul></div>
        </div>
      </div>
    </div>
  </div>
  <div class="card presentation" data-id="2025">
    <div class="card-header">
      <span class="label st-1" title="Session Type" data-search="st~1">Educational session</span>
    </div>
    <div class="card-block">
      <h4 class="card-title">2025: The year that changed oncology practice</h4>
      <div class="details property-auto-width">
        <div class="property-container internal p">
          <div class="info">Speakers</div>
          <div class="property"><ul class="persons">
            <li>Casey Example<small> (Barcelona, Spain)</small></li>
          </ul></div>
        </div>
      </div>
    </div>
  </div>
  <div class="card presentation" data-id="9411">
    <div class="card-header">
      <span class="label st-8" title="Session Type" data-search="st~8">Mini Oral session</span>
    </div>
    <div class="card-block">
      <h4 class="card-title">1603MO - Adjuvant cemiplimab in melanoma</h4>
      <div class="details property-auto-width">
        <div class="property-container internal p">
          <div class="info">Presentation Number</div>
          <div class="property">1603MO</div>
        </div>
        <div class="property-container internal p">
          <div class="info">Authors</div>
          <div class="property"><ul class="persons">
            <li>Daniel Rischin<small> (Melbourne, Australia)</small></li>
          </ul></div>
        </div>
        <div class="property-container internal s">
          <div class="info">Session Name</div>
          <div class="property"><a href="/esmo2025/attendee/confcal/show/session/139">Mini oral session: Melanoma</a></div>
        </div>
        <div class="property-container internal s">
          <div class="info">Room</div><div class="property">Dortmund Auditorium</div>
        </div>
        <div class="property-container internal s">
          <div class="info">Date</div><div class="property">Sat, 18.10.2025</div>
        </div>
        <div class="property-container internal s">
          <div class="info">Lecture Time</div><div class="property">15:45 - 15:57</div>
        </div>
      </div>
      <h4 class="section-title">Background</h4><p>Hidden body.</p>
    </div>
  </div>
</div>
</body></html>
"""


class EsmoCollectTest(unittest.TestCase):
    def test_default_category_paths_use_annual_esmo_slug(self):
        args = argparse.Namespace(
            year="2025",
            meeting_slug=None,
            presentations_path=None,
            posters_path=None,
            eposters_path=None,
        )

        self.assertEqual(
            esmo_collect.category_path(args, "presentations"),
            "/esmo2025/attendee/confcal/presentation/list?q=%2A",
        )
        self.assertEqual(
            esmo_collect.category_path(args, "posters"),
            "/esmo2025/attendee/confcal_1/presentation/list?q=%2A",
        )
        self.assertEqual(
            esmo_collect.category_path(args, "eposters"),
            "/esmo2025/attendee/confcal_2/presentation/list?q=%2A",
        )

    def test_category_paths_support_meeting_slug_and_overrides(self):
        args = argparse.Namespace(
            year="2025",
            meeting_slug="tat2025",
            presentations_path=None,
            posters_path="/{meeting_slug}/attendee/confcal/poster/list?q=%2A",
            eposters_path=None,
        )

        self.assertEqual(
            esmo_collect.category_path(args, "presentations"),
            "/tat2025/attendee/confcal/presentation/list?q=%2A",
        )
        self.assertEqual(
            esmo_collect.category_path(args, "posters"),
            "/tat2025/attendee/confcal/poster/list?q=%2A",
        )

    def test_parse_card_metadata_authors_pagination_and_omits_abstract_body(self):
        cards, next_page, found_count = esmo_collect.parse_cards(POSTER_HTML)

        self.assertEqual(next_page, "/esmo2025/attendee/confcal_2/presentation?q=%2A&p=2")
        self.assertIn("Found 2 Presentations", found_count)
        self.assertEqual(len(cards), 1)

        record = esmo_collect.card_to_record(
            cards[0],
            "posters",
            "2025",
            "https://cslide.ctimeetingtech.com/esmo2025/attendee/confcal_2/presentation?q=%2A",
            "https://cslide.ctimeetingtech.com",
        )
        serialized = json.dumps(record)

        self.assertEqual(meeting_records.validate_json_record(record), [])
        self.assertEqual(record["record_id"], "ESMO2025-CN14")
        self.assertEqual(record["abstract_number"], "CN14")
        self.assertEqual(record["title"], "A mobile app-supported study of osimertinib")
        self.assertEqual(record["authors"][0]["name"], "Yasemin Ciraci Yasar")
        self.assertEqual(record["authors"][0]["affiliation"], "")
        self.assertEqual(record["authors"][0]["location"], "Erzurum, Turkiye")
        self.assertEqual(record["authors"][0]["city"], "Erzurum")
        self.assertEqual(record["authors"][0]["country"], "Türkiye")
        self.assertEqual([author["name"] for author in record["authors"]], ["Yasemin Ciraci Yasar", "Mehtap Tan"])
        self.assertEqual(record["source_metadata"]["presentation_topic"], "NSCLC, metastatic")
        self.assertEqual(record["source_metadata"]["speakers"][0]["affiliation"], "")
        self.assertEqual(record["source_metadata"]["speakers"][0]["location"], "Erzurum, Turkiye")
        self.assertEqual(record["abstract"]["section_headings"], ["Background", "Methods"])
        self.assertNotIn("This full abstract body", serialized)
        self.assertNotIn("More body text", serialized)

    def test_presentation_metadata_and_session_link_are_normalized(self):
        cards, _next_page, _found_count = esmo_collect.parse_cards(PRESENTATION_HTML)
        record = esmo_collect.card_to_record(
            cards[2],
            "presentations",
            "2025",
            "https://cslide.ctimeetingtech.com/esmo2025/attendee/confcal/presentation/list?q=%2A",
            "https://cslide.ctimeetingtech.com",
        )

        self.assertEqual(meeting_records.validate_json_record(record), [])
        self.assertEqual(record["abstract_number"], "1603MO")
        self.assertEqual(record["title"], "Adjuvant cemiplimab in melanoma")
        self.assertEqual(record["session"]["name"], "Mini oral session: Melanoma")
        self.assertEqual(record["session"]["type"], "Mini Oral session")
        self.assertEqual(record["session"]["url"], "https://cslide.ctimeetingtech.com/esmo2025/attendee/confcal/show/session/139")
        self.assertEqual(record["session"]["lecture_time"], "15:45 - 15:57")
        self.assertEqual(record["record_id"], "ESMO2025-1603MO")
        self.assertEqual(record["source_metadata"]["author_source"], "authors")

    def test_speaker_is_marked_as_fallback_author_for_pre_meeting_oral_record(self):
        cards, _next_page, _found_count = esmo_collect.parse_cards(PRESENTATION_HTML)
        record = esmo_collect.card_to_record(
            cards[0],
            "presentations",
            "2025",
            "https://example.test/presentations",
            "https://example.test",
        )

        self.assertEqual(record["authors"][0]["name"], "Ada Example")
        self.assertEqual(record["authors"][0]["role"], "Speaker")
        self.assertEqual(record["source_metadata"]["author_source"], "speakers")

    def test_colon_leading_year_is_not_treated_as_abstract_number(self):
        cards, _next_page, _found_count = esmo_collect.parse_cards(PRESENTATION_HTML)
        record = esmo_collect.card_to_record(
            cards[1],
            "presentations",
            "2025",
            "https://cslide.ctimeetingtech.com/tat2025/attendee/confcal/presentation/list?q=%2A",
            "https://cslide.ctimeetingtech.com",
            record_prefix_value="TAT2025",
            meeting_name_value="ESMO TAT",
        )

        self.assertEqual(meeting_records.validate_json_record(record), [])
        self.assertEqual(record["record_id"], "TAT2025-2025")
        self.assertEqual(record["abstract_number"], "")
        self.assertEqual(record["title"], "2025: The year that changed oncology practice")
        self.assertNotIn("number", record["abstract"])

    def test_source_html_skips_unnumbered_presentations_by_default(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            html_path = temp_path / "presentations.html"
            out_path = temp_path / "esmo.jsonl"
            html_path.write_text(PRESENTATION_HTML, encoding="utf-8")
            args = argparse.Namespace(
                year="2025",
                out=out_path,
                category="presentations",
                base_url="https://cslide.ctimeetingtech.com",
                cache_dir=temp_path / "cache",
                refresh_cache=False,
                delay=0.0,
                jitter=0.0,
                limit=0,
                source_html=html_path,
                quiet=True,
                user_agent=esmo_collect.DEFAULT_USER_AGENT,
                respect_robots=False,
                include_unnumbered=False,
            )

            esmo_collect.collect(args)
            records = [json.loads(line) for line in out_path.read_text(encoding="utf-8").splitlines()]

            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["record_id"], "ESMO2025-1603MO")
            self.assertEqual(records[0]["abstract_number"], "1603MO")

            args.out = temp_path / "esmo_include_unnumbered.jsonl"
            args.include_unnumbered = True
            esmo_collect.collect(args)
            records = [json.loads(line) for line in args.out.read_text(encoding="utf-8").splitlines()]

            self.assertEqual(
                [record["record_id"] for record in records],
                ["ESMO2025-2025", "ESMO2025-18", "ESMO2025-1603MO"],
            )

    def test_deduplicates_by_abstract_number_and_preserves_sources_seen(self):
        cards, _next_page, _found_count = esmo_collect.parse_cards(PRESENTATION_HTML)
        left = esmo_collect.card_to_record(cards[2], "presentations", "2025", "https://example.test/a", "https://example.test")
        right = esmo_collect.card_to_record(cards[2], "posters", "2025", "https://example.test/b", "https://example.test")

        records, duplicate_count = esmo_collect.dedupe_records([left, right])

        self.assertEqual(duplicate_count, 1)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["source_metadata"]["sources_seen"], ["presentations", "posters"])

    def test_source_html_output_is_downstream_compatible(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            html_path = temp_path / "esmo.html"
            out_path = temp_path / "esmo.jsonl"
            html_path.write_text(POSTER_HTML, encoding="utf-8")
            args = argparse.Namespace(
                year="2025",
                out=out_path,
                category="posters",
                base_url="https://cslide.ctimeetingtech.com",
                cache_dir=temp_path / "cache",
                refresh_cache=False,
                delay=0.0,
                jitter=0.0,
                limit=0,
                source_html=html_path,
                quiet=True,
                user_agent=esmo_collect.DEFAULT_USER_AGENT,
                respect_robots=False,
            )

            esmo_collect.collect(args)
            records = title_drug_report.read_jsonl(out_path)
            meeting_record = meeting_records.from_json_record(records[0])

            self.assertEqual(meeting_record.source, "esmo")
            self.assertEqual(meeting_record.abstract_number, "CN14")
            self.assertEqual(meeting_record.first_author.name, "Yasemin Ciraci Yasar")
            rows = title_drug_report.build_rows(records, [], argparse.Namespace(first_author=None, author=None, drug=None))
            self.assertEqual(rows[0]["record_id"], "ESMO2025-CN14")
            self.assertEqual(rows[0]["source_url"], "https://cslide.ctimeetingtech.com/local/esmo.html")

    def test_source_html_accepts_non_annual_esmo_meeting_identity(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            html_path = temp_path / "tat.html"
            out_path = temp_path / "tat.jsonl"
            html_path.write_text(POSTER_HTML, encoding="utf-8")
            args = argparse.Namespace(
                year="2025",
                meeting_slug="tat2025",
                meeting_name="ESMO TAT",
                record_prefix="TAT2025",
                out=out_path,
                category="posters",
                base_url="https://cslide.ctimeetingtech.com",
                cache_dir=temp_path / "cache",
                refresh_cache=False,
                delay=0.0,
                jitter=0.0,
                limit=0,
                source_html=html_path,
                quiet=True,
                user_agent=esmo_collect.DEFAULT_USER_AGENT,
                respect_robots=False,
                include_unnumbered=False,
                presentations_path=None,
                posters_path=None,
                eposters_path=None,
            )

            esmo_collect.collect(args)
            records = [json.loads(line) for line in out_path.read_text(encoding="utf-8").splitlines()]

            self.assertEqual(records[0]["record_id"], "TAT2025-CN14")
            self.assertEqual(records[0]["source"], "esmo")
            self.assertEqual(records[0]["meeting"], {"name": "ESMO TAT", "year": "2025"})

    def test_fetcher_reuses_cache_and_reports_progress(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            args = argparse.Namespace(
                base_url="https://cslide.ctimeetingtech.com",
                cache_dir=Path(temp_dir),
                refresh_cache=False,
                delay=0.0,
                jitter=0.0,
                quiet=False,
                user_agent=esmo_collect.DEFAULT_USER_AGENT,
                respect_robots=False,
                headed=False,
                browser_timeout_ms=60_000,
            )

            stderr = io.StringIO()
            with (
                mock.patch.object(esmo_collect.Fetcher, "_load_robots", return_value=None),
                mock.patch.object(esmo_collect.Fetcher, "_fetch_browser_html", return_value="<html>ok</html>") as fetch,
                contextlib.redirect_stderr(stderr),
            ):
                fetcher = esmo_collect.Fetcher(args)
                url = "https://cslide.ctimeetingtech.com/esmo2025/attendee/confcal_2/presentation?q=%2A"
                self.assertEqual(fetcher.fetch(url), "<html>ok</html>")
                self.assertEqual(fetcher.fetch(url), "<html>ok</html>")

            fetch.assert_called_once_with(url)
            self.assertIn("Fetching:", stderr.getvalue())
            self.assertIn("Cache hit:", stderr.getvalue())

    def test_fetcher_ignores_cached_waf_challenge(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            args = argparse.Namespace(
                base_url="https://cslide.ctimeetingtech.com",
                cache_dir=Path(temp_dir),
                refresh_cache=False,
                delay=0.0,
                jitter=0.0,
                quiet=True,
                user_agent=esmo_collect.DEFAULT_USER_AGENT,
                respect_robots=False,
                headed=False,
                browser_timeout_ms=60_000,
            )
            url = "https://cslide.ctimeetingtech.com/esmo2026/attendee/confcal_1/presentation/list?q=%2A"
            cache_path = Path(temp_dir) / esmo_collect.stable_cache_name(url)
            cache_path.write_text('<div id="challenge-container"></div>', encoding="utf-8")

            with (
                mock.patch.object(esmo_collect.Fetcher, "_load_robots", return_value=None),
                mock.patch.object(esmo_collect.Fetcher, "_fetch_browser_html", return_value=POSTER_HTML) as fetch,
            ):
                fetcher = esmo_collect.Fetcher(args)
                self.assertEqual(fetcher.fetch(url), POSTER_HTML)

            fetch.assert_called_once_with(url)
            self.assertEqual(cache_path.read_text(encoding="utf-8"), POSTER_HTML)

    def test_fetcher_restarts_browser_when_request_session_expires(self):
        args = argparse.Namespace(
            base_url="https://cslide.ctimeetingtech.com",
            cache_dir=Path("unused"),
            refresh_cache=False,
            delay=0.0,
            jitter=0.0,
            quiet=True,
            user_agent=esmo_collect.DEFAULT_USER_AGENT,
            respect_robots=False,
            headed=False,
            browser_timeout_ms=60_000,
        )
        responses = (
            (202, '<div id="challenge-container"></div>'),
            (403, "Forbidden"),
        )
        for status, response_body in responses:
            with self.subTest(status=status):
                response = mock.Mock(status=status)
                response.text.return_value = response_body
                context = mock.Mock()
                context.request.get.return_value = response
                with mock.patch.object(esmo_collect.Fetcher, "_load_robots", return_value=None):
                    fetcher = esmo_collect.Fetcher(args)
                fetcher._context = context
                with (
                    mock.patch.object(fetcher, "close") as close,
                    mock.patch.object(fetcher, "_bootstrap_browser", return_value=POSTER_HTML) as bootstrap,
                ):
                    body = fetcher._fetch_browser_html("https://example.test/page")

                self.assertEqual(body, POSTER_HTML)
                close.assert_called_once_with()
                bootstrap.assert_called_once_with("https://example.test/page")

    def test_fetcher_can_treat_robots_disallow_as_warning_or_error(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            args = argparse.Namespace(
                base_url="https://cslide.ctimeetingtech.com",
                cache_dir=Path(temp_dir),
                refresh_cache=False,
                delay=0.0,
                jitter=0.0,
                quiet=False,
                user_agent=esmo_collect.DEFAULT_USER_AGENT,
                respect_robots=False,
                headed=False,
                browser_timeout_ms=60_000,
            )
            robots = mock.Mock()
            robots.can_fetch.return_value = False

            stderr = io.StringIO()
            with (
                mock.patch.object(esmo_collect.Fetcher, "_load_robots", return_value=robots),
                mock.patch.object(esmo_collect.Fetcher, "_fetch_browser_html", return_value="<html>ok</html>"),
                contextlib.redirect_stderr(stderr),
            ):
                fetcher = esmo_collect.Fetcher(args)
                url = "https://cslide.ctimeetingtech.com/esmo2025/attendee/confcal_2/presentation?q=%2A"
                self.assertEqual(fetcher.fetch(url), "<html>ok</html>")
                self.assertEqual(fetcher.fetch(url + "&p=2"), "<html>ok</html>")

            self.assertIn("robots.txt disallows", stderr.getvalue())
            self.assertEqual(stderr.getvalue().count("robots.txt disallows"), 1)

            args.respect_robots = True
            args.refresh_cache = True
            with mock.patch.object(esmo_collect.Fetcher, "_load_robots", return_value=robots):
                fetcher = esmo_collect.Fetcher(args)
                with self.assertRaisesRegex(RuntimeError, "robots.txt disallows"):
                    fetcher.fetch(url)

    def test_collect_category_rejects_incomplete_pagination(self):
        first_page_only = POSTER_HTML.replace(
            '<a class="next-page-anchor" href="/esmo2025/attendee/confcal_2/presentation?q=%2A&amp;p=2"></a>',
            "",
        )
        args = argparse.Namespace(
            year="2025",
            meeting_slug=None,
            meeting_name="ESMO Congress",
            record_prefix=None,
            presentations_path=None,
            posters_path=None,
            eposters_path=None,
            base_url="https://cslide.ctimeetingtech.com",
            include_unnumbered=False,
            limit=0,
            quiet=True,
        )
        fetcher = mock.Mock()
        fetcher.fetch.return_value = first_page_only

        with self.assertRaisesRegex(RuntimeError, "fetched 1 of 2 advertised cards"):
            esmo_collect.collect_category(args, fetcher, "posters")


if __name__ == "__main__":
    unittest.main()
