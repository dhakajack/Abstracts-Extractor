import argparse
import contextlib
import gzip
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
        args = argparse.Namespace(year="2025", meeting_slug=None, presentations_path=None, posters_path=None)

        self.assertEqual(
            esmo_collect.category_path(args, "presentations"),
            "/esmo2025/attendee/confcal/presentation/list?q=%2A",
        )
        self.assertEqual(
            esmo_collect.category_path(args, "posters"),
            "/esmo2025/attendee/confcal_2/presentation?q=%2A",
        )

    def test_category_paths_support_meeting_slug_and_overrides(self):
        args = argparse.Namespace(
            year="2025",
            meeting_slug="tat2025",
            presentations_path=None,
            posters_path="/{meeting_slug}/attendee/confcal/poster/list?q=%2A",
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
        self.assertEqual(record["record_id"], "ESMO2025-550")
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
            self.assertEqual(records[0]["record_id"], "ESMO2025-9411")
            self.assertEqual(records[0]["abstract_number"], "1603MO")

            args.out = temp_path / "esmo_include_unnumbered.jsonl"
            args.include_unnumbered = True
            esmo_collect.collect(args)
            records = [json.loads(line) for line in args.out.read_text(encoding="utf-8").splitlines()]

            self.assertEqual(
                [record["record_id"] for record in records],
                ["ESMO2025-2025", "ESMO2025-18", "ESMO2025-9411"],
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
            self.assertEqual(rows[0]["record_id"], "ESMO2025-550")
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
            )

            esmo_collect.collect(args)
            records = [json.loads(line) for line in out_path.read_text(encoding="utf-8").splitlines()]

            self.assertEqual(records[0]["record_id"], "TAT2025-550")
            self.assertEqual(records[0]["source"], "esmo")
            self.assertEqual(records[0]["meeting"], {"name": "ESMO TAT", "year": "2025"})

    def test_fetcher_reuses_cache_and_reports_progress(self):
        class FakeResponse:
            status = 200
            headers = {"content-type": "text/html; charset=utf-8"}

            def __init__(self, body: str):
                self.body = body.encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return self.body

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
            )
            calls: list[str] = []

            def fake_urlopen(request, timeout=60):
                url = request.full_url if hasattr(request, "full_url") else str(request)
                calls.append(url)
                if url.endswith("/robots.txt"):
                    raise OSError("no robots")
                return FakeResponse("<html>ok</html>")

            stderr = io.StringIO()
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), contextlib.redirect_stderr(stderr):
                fetcher = esmo_collect.Fetcher(args)
                fetcher.robot_parser = None
                url = "https://cslide.ctimeetingtech.com/esmo2025/attendee/confcal_2/presentation?q=%2A"
                self.assertEqual(fetcher.fetch(url), "<html>ok</html>")
                self.assertEqual(fetcher.fetch(url), "<html>ok</html>")

            non_robot_calls = [url for url in calls if not url.endswith("/robots.txt")]
            self.assertEqual(non_robot_calls, [url])
            self.assertIn("Fetching:", stderr.getvalue())
            self.assertIn("Cache hit:", stderr.getvalue())

    def test_fetcher_can_treat_robots_disallow_as_warning_or_error(self):
        class FakeResponse:
            status = 200

            def __init__(self, body: str):
                self.body = body.encode("utf-8")
                self.headers = {}

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return self.body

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
            )

            def fake_urlopen(request, timeout=60):
                url = request.full_url if hasattr(request, "full_url") else str(request)
                if url.endswith("/robots.txt"):
                    return FakeResponse("User-agent: *\nDisallow: /\n")
                return FakeResponse("<html>ok</html>")

            stderr = io.StringIO()
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), contextlib.redirect_stderr(stderr):
                fetcher = esmo_collect.Fetcher(args)
                url = "https://cslide.ctimeetingtech.com/esmo2025/attendee/confcal_2/presentation?q=%2A"
                self.assertEqual(fetcher.fetch(url), "<html>ok</html>")
                self.assertEqual(fetcher.fetch(url + "&p=2"), "<html>ok</html>")

            self.assertIn("robots.txt disallows", stderr.getvalue())
            self.assertEqual(stderr.getvalue().count("robots.txt disallows"), 1)

            args.respect_robots = True
            args.refresh_cache = True
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                fetcher = esmo_collect.Fetcher(args)
                with self.assertRaisesRegex(RuntimeError, "robots.txt disallows"):
                    fetcher.fetch(url)

    def test_fetcher_decodes_gzip_response_before_caching(self):
        class FakeResponse:
            status = 200
            headers = {"Content-Encoding": "gzip", "content-type": "text/html; charset=utf-8"}

            def __init__(self, body: bytes):
                self.body = body

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return self.body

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
            )

            def fake_urlopen(request, timeout=60):
                url = request.full_url if hasattr(request, "full_url") else str(request)
                if url.endswith("/robots.txt"):
                    raise OSError("no robots")
                return FakeResponse(gzip.compress(b"<html>compressed ok</html>"))

            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                fetcher = esmo_collect.Fetcher(args)
                fetcher.robot_parser = None
                url = "https://cslide.ctimeetingtech.com/esmo2025/attendee/confcal_2/presentation?q=%2A"
                self.assertEqual(fetcher.fetch(url), "<html>compressed ok</html>")

            cache_path = Path(temp_dir) / esmo_collect.stable_cache_name(url)
            self.assertEqual(cache_path.read_text(encoding="utf-8"), "<html>compressed ok</html>")


if __name__ == "__main__":
    unittest.main()
