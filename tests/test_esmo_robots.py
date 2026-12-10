import contextlib
import io
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import esmo_collect as esmo


ORIGIN = "https://example.test"


def policy(text="User-agent: *\nAllow: /"):
    result = esmo.RobotsPolicy()
    result.parse(text.splitlines())
    return result


class RobotsMatchingTest(unittest.TestCase):
    def test_longest_rule_and_allow_tie_ignore_file_order(self):
        rules = policy("User-agent: *\nDisallow: /\nAllow: /open\nDisallow: /open/private\nDisallow: /tie\nAllow: /tie")
        for path, allowed in (("/open", True), ("/open/private", False), ("/closed", False), ("/tie", True)):
            with self.subTest(path=path):
                self.assertEqual(rules.can_fetch(esmo.ROBOTS_PRODUCT_TOKEN, ORIGIN + path), allowed)

    def test_specific_agent_groups_merge_and_override_wildcard(self):
        rules = policy("User-agent: *\nDisallow: /\nUser-agent: meetingrecordcollector\nDisallow: /one\n\nUser-agent: MeetingRecordCollector\nDisallow: /two\nUser-agent: Mozilla\nDisallow: /three")
        for path, allowed in (("/one", False), ("/two", False), ("/three", True), ("/other", True)):
            self.assertEqual(rules.can_fetch(esmo.ROBOTS_PRODUCT_TOKEN, ORIGIN + path), allowed)

    def test_default_groups_merge_and_trailing_empty_agent_overrides_default(self):
        rules = policy("User-agent: *\nDisallow: /a\nUser-agent: *\nDisallow: /b")
        self.assertFalse(rules.can_fetch(esmo.ROBOTS_PRODUCT_TOKEN, ORIGIN + "/b"))
        rules = policy("User-agent: *\nDisallow: /\nUser-agent: MeetingRecordCollector")
        self.assertTrue(rules.can_fetch(esmo.ROBOTS_PRODUCT_TOKEN, ORIGIN + "/a"))

    def test_wildcards_end_anchor_query_case_and_percent_encoding(self):
        rules = policy("User-agent: *\nDisallow: /private/*.pdf$\nDisallow: /list?p=2\nDisallow: /encoded%2Fslash\nDisallow: /café\nDisallow: /tilde~\nDisallow: /literal%2A")
        for path, allowed in (
            ("/private/a.pdf", False), ("/private/a.pdf?x=1", True),
            ("/Private/a.pdf", True), ("/list?p=2", False),
            ("/encoded%2fslash", False), ("/encoded/slash", True),
            ("/caf%C3%A9", False), ("/café", False),
            ("/tilde%7E", False), ("/literal*", False), ("/literalX", True),
        ):
            with self.subTest(path=path):
                self.assertEqual(rules.can_fetch(esmo.ROBOTS_PRODUCT_TOKEN, ORIGIN + path), allowed)

    def test_comments_empty_and_partially_malformed_rules(self):
        rules = policy("garbage\nUser-agent: *\nDisallow: /private # comment\nnot a rule\nAllow: /private/open")
        self.assertFalse(rules.can_fetch(esmo.ROBOTS_PRODUCT_TOKEN, ORIGIN + "/private"))
        self.assertTrue(rules.can_fetch(esmo.ROBOTS_PRODUCT_TOKEN, ORIGIN + "/private/open"))
        self.assertTrue(policy("").can_fetch(esmo.ROBOTS_PRODUCT_TOKEN, ORIGIN + "/any"))
        self.assertTrue(policy("User-agent: *\nDisallow:").can_fetch(esmo.ROBOTS_PRODUCT_TOKEN, ORIGIN + "/any"))
        self.assertTrue(rules.can_fetch(esmo.ROBOTS_PRODUCT_TOKEN, ORIGIN + "/robots.txt"))
        with self.assertRaises(ValueError):
            policy("not a robots policy")


class RobotsFetcherTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.args = esmo.build_parser().parse_args(["--out", str(Path(self.directory.name) / "out.jsonl"), "--cache-dir", self.directory.name, "--base-url", ORIGIN, "--delay", "0", "--jitter", "0", "--quiet"])
        self.fetcher = esmo.Fetcher(self.args)
        self.addCleanup(self.fetcher.close)

    def response(self, content=b"User-agent: *\nAllow: /", status=200, location=None):
        response = mock.MagicMock(status=status)
        response.__enter__.return_value = response
        response.read.return_value = content
        response.headers = {"location": location} if location else {}
        return response

    def test_cli_default_explicit_respect_and_contradiction(self):
        parser = esmo.build_parser()
        self.assertTrue(self.args.respect_robots)
        self.assertTrue(parser.parse_args(["--out", "unused", "--respect-robots"]).respect_robots)
        self.assertFalse(parser.parse_args(["--out", "unused", "--ignore-robots"]).respect_robots)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            parser.parse_args(["--out", "unused", "--ignore-robots", "--respect-robots"])

    def test_allowed_default_requests_once_and_reuses_policy(self):
        with mock.patch.object(esmo.urllib.request, "build_opener") as build, mock.patch.object(self.fetcher, "_fetch_browser_html", return_value="ok") as fetch:
            build.return_value.open.return_value = self.response()
            self.assertEqual(self.fetcher.fetch(ORIGIN + "/open"), "ok")
            self.assertEqual(self.fetcher.fetch(ORIGIN + "/next"), "ok")
            self.assertEqual(fetch.call_count, 2)
            build.return_value.open.assert_called_once()
            request = build.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, ORIGIN + "/robots.txt")
            self.assertEqual(request.get_header("User-agent"), self.fetcher.user_agent)
            self.assertEqual(build.call_args.args[0].max_redirections, 5)

    def test_default_denial_prevents_every_collection_transport(self):
        with mock.patch.object(esmo.urllib.request, "build_opener") as build, mock.patch.object(self.fetcher, "_fetch_browser_html") as fetch, mock.patch.object(self.fetcher, "_bootstrap_browser") as browser:
            build.return_value.open.return_value = self.response(b"User-agent: *\nDisallow: /")
            for path in ("/first", "/presentation/123", "/first?p=2"):
                with self.assertRaisesRegex(esmo.RobotsPolicyError, "disallows fetching " + ORIGIN):
                    self.fetcher.fetch(ORIGIN + path)
            fetch.assert_not_called()
            browser.assert_not_called()
            build.return_value.open.assert_called_once()

    def test_explicit_override_warns_even_when_quiet_and_does_not_persist(self):
        self.args.respect_robots = False
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), mock.patch.object(esmo.urllib.request, "build_opener") as build:
            fetcher = esmo.Fetcher(self.args)
            with mock.patch.object(fetcher, "_fetch_browser_html", return_value="ok"):
                self.assertEqual(fetcher.fetch(ORIGIN + "/override"), "ok")
            build.assert_not_called()
        self.assertIn("WARNING: --ignore-robots", stderr.getvalue())
        self.assertIn("authorization", stderr.getvalue())
        self.args.respect_robots = True
        self.args.refresh_cache = True
        with mock.patch.object(esmo.Fetcher, "_load_robots", return_value=policy("User-agent: *\nDisallow: /")):
            fresh = esmo.Fetcher(self.args)
            with self.assertRaises(esmo.RobotsPolicyError):
                fresh.fetch(ORIGIN + "/override")

    def test_browser_setup_uses_identified_user_agent_and_guarded_routes(self):
        fake = mock.Mock()
        browser = fake.chromium.launch.return_value
        context = browser.new_context.return_value
        page = context.new_page.return_value
        page.content.return_value = "<html>ready</html>"
        with mock.patch("playwright.sync_api.sync_playwright") as start, mock.patch.object(self.fetcher, "_load_robots", return_value=policy()):
            start.return_value.start.return_value = fake
            self.assertEqual(self.fetcher._bootstrap_browser(ORIGIN + "/open"), "<html>ready</html>")
        browser.new_context.assert_called_once_with(user_agent=self.fetcher.user_agent, service_workers="block")
        self.assertEqual(context.route.call_args.args[0], "**/*")
        page.goto.assert_called_once()

    def test_browser_route_denial_is_propagated_without_retry(self):
        fake = mock.Mock()
        context = fake.chromium.launch.return_value.new_context.return_value
        route = mock.Mock()
        route.request.url = ORIGIN + "/private"
        def navigate(*args, **kwargs):
            context.route.call_args.args[1](route)
        context.new_page.return_value.goto.side_effect = navigate
        with mock.patch("playwright.sync_api.sync_playwright") as start, mock.patch.object(self.fetcher, "_load_robots", return_value=policy("User-agent: *\nDisallow: /private")):
            start.return_value.start.return_value = fake
            with self.assertRaises(esmo.RobotsPolicyError):
                self.fetcher._bootstrap_browser(ORIGIN + "/open")
        route.fetch.assert_not_called()
        route.abort.assert_called_once()
        fake.chromium.launch.assert_called_once()
        context.close.assert_called_once()

    def test_custom_header_retains_product_identity(self):
        self.args.user_agent = "ResearchClient/1.0"
        fetcher = esmo.Fetcher(self.args)
        self.assertIn(esmo.ROBOTS_PRODUCT_TOKEN, fetcher.user_agent)

    def test_absence_404_and_410_allows_collection(self):
        for status in (404, 410):
            with self.subTest(status=status), mock.patch.object(esmo.urllib.request, "build_opener") as build:
                build.return_value.open.side_effect = urllib.error.HTTPError(ORIGIN + "/robots.txt", status, "missing", {}, None)
                self.assertTrue(self.fetcher._load_robots(ORIGIN).can_fetch(esmo.ROBOTS_PRODUCT_TOKEN, ORIGIN + "/anything"))

    def test_unavailable_policy_defers_without_retries_or_fallback(self):
        errors = [urllib.error.HTTPError(ORIGIN + "/robots.txt", code, "failed", {}, None) for code in (401, 403, 429, 500, 503, 302)]
        errors.extend([urllib.error.URLError("offline"), TimeoutError("timeout")])
        for error in errors:
            with self.subTest(error=str(error)), mock.patch.object(esmo.urllib.request, "build_opener") as build, mock.patch.object(self.fetcher, "_fetch_browser_html") as fetch:
                self.fetcher._robots_policies.clear()
                build.return_value.open.side_effect = error
                for _attempt in range(2):
                    with self.assertRaisesRegex(esmo.RobotsPolicyError, "Prevented request.*collection deferred"):
                        self.fetcher.fetch(ORIGIN + "/private")
                fetch.assert_not_called()
                build.return_value.open.assert_called_once()

    def test_invalid_or_oversize_response_defers(self):
        for content in (b"<html>login required</html>", b"challenge-container", b"garbage", b"x" * (esmo.ROBOTS_MAX_BYTES + 1)):
            with self.subTest(content=content[:20]), mock.patch.object(esmo.urllib.request, "build_opener") as build:
                build.return_value.open.return_value = self.response(content)
                with self.assertRaises(esmo.RobotsPolicyError):
                    self.fetcher._load_robots(ORIGIN)

    def test_cache_hit_never_retrieves_policy_and_refresh_does_not_erase_cache(self):
        url = ORIGIN + "/private"
        path = Path(self.directory.name) / esmo.stable_cache_name(url)
        path.write_text("cached data")
        with mock.patch.object(self.fetcher, "_load_robots", return_value=policy("User-agent: *\nDisallow: /")) as load, mock.patch.object(self.fetcher, "_fetch_browser_html") as fetch:
            self.assertEqual(self.fetcher.fetch(url), "cached data")
            load.assert_not_called()
            self.args.refresh_cache = True
            with self.assertRaises(esmo.RobotsPolicyError):
                self.fetcher.fetch(url)
            self.assertEqual(path.read_text(), "cached data")
            fetch.assert_not_called()

    def test_resume_from_cached_page_checks_next_page_before_request(self):
        url = ORIGIN + "/list"
        Path(self.directory.name, esmo.stable_cache_name(url)).write_text("cached page")
        with mock.patch.object(self.fetcher, "_load_robots", return_value=policy("User-agent: *\nDisallow: /list?p=2")), mock.patch.object(self.fetcher, "_fetch_browser_html") as fetch:
            self.assertEqual(self.fetcher.fetch(url), "cached page")
            with self.assertRaises(esmo.RobotsPolicyError):
                self.fetcher.fetch(url + "?p=2")
            fetch.assert_not_called()

    def test_policy_expires_and_new_origin_gets_its_own_policy(self):
        with mock.patch.object(self.fetcher, "_load_robots", side_effect=[policy(), policy(), policy("User-agent: *\nDisallow: /")]) as load:
            self.fetcher._check_robots(ORIGIN + "/a")
            self.fetcher._check_robots("https://other.test/a")
            origin_time, rules = self.fetcher._robots_policies[ORIGIN]
            self.fetcher._robots_policies[ORIGIN] = (origin_time - esmo.ROBOTS_MAX_AGE, rules)
            with self.assertRaises(esmo.RobotsPolicyError):
                self.fetcher._check_robots(ORIGIN + "/b")
            self.assertEqual(load.call_count, 3)

    def test_http_redirect_target_checked_before_request(self):
        self.fetcher._context = mock.Mock()
        request = self.fetcher._context.request.get
        request.return_value = self.response(status=302, location="/private")
        with mock.patch.object(self.fetcher, "_load_robots", return_value=policy("User-agent: *\nDisallow: /private")):
            with self.assertRaises(esmo.RobotsPolicyError):
                self.fetcher._fetch_browser_html(ORIGIN + "/open")
        request.assert_called_once_with(ORIGIN + "/open", timeout=self.args.browser_timeout_ms, max_redirects=0)

    def test_plain_forbidden_response_does_not_trigger_browser_recovery(self):
        self.fetcher._context = mock.Mock()
        self.fetcher._context.request.get.return_value = mock.Mock(status=403, text=lambda: "Forbidden")
        with mock.patch.object(self.fetcher, "_load_robots", return_value=policy()), mock.patch.object(self.fetcher, "_bootstrap_browser") as browser:
            with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
                self.fetcher._fetch_browser_html(ORIGIN + "/restricted")
        browser.assert_not_called()

    def test_robots_redirect_result_applies_to_original_origin(self):
        response = self.response(b"User-agent: *\nDisallow: /private")
        response.geturl.return_value = "https://policy.test/redirected-robots.txt"
        with mock.patch.object(esmo.urllib.request, "build_opener") as build, mock.patch.object(self.fetcher, "_fetch_browser_html") as fetch:
            build.return_value.open.return_value = response
            with self.assertRaises(esmo.RobotsPolicyError):
                self.fetcher.fetch(ORIGIN + "/private")
        self.assertIn(ORIGIN, self.fetcher._robots_policies)
        fetch.assert_not_called()

    def test_browser_route_denies_subresource_before_fetch(self):
        route = mock.Mock()
        route.request.url = ORIGIN + "/private/image.png"
        errors = []
        with mock.patch.object(self.fetcher, "_load_robots", return_value=policy("User-agent: *\nDisallow: /private")):
            self.fetcher._route_browser_request(route, errors)
        route.fetch.assert_not_called()
        route.fulfill.assert_not_called()
        route.abort.assert_called_once_with("blockedbyclient")
        self.assertIsInstance(errors[0], esmo.RobotsPolicyError)

    def test_browser_redirect_chain_checks_each_target(self):
        route = mock.Mock()
        route.request.url, route.request.method = ORIGIN + "/open", "GET"
        route.fetch.side_effect = [self.response(status=302, location="/next"), self.response(status=307, location="/private")]
        errors = []
        with mock.patch.object(self.fetcher, "_load_robots", return_value=policy("User-agent: *\nDisallow: /private")):
            self.fetcher._route_browser_request(route, errors)
        self.assertEqual([c.kwargs["url"] for c in route.fetch.call_args_list], [ORIGIN + "/open", ORIGIN + "/next"])
        route.fulfill.assert_not_called()
        self.assertIsInstance(errors[0], esmo.RobotsPolicyError)

    def test_permitted_browser_redirect_fulfills_final_response(self):
        route = mock.Mock()
        route.request.url, route.request.method = ORIGIN + "/open", "GET"
        final = self.response()
        route.fetch.side_effect = [self.response(status=302, location="/next"), final]
        errors = []
        with mock.patch.object(self.fetcher, "_load_robots", return_value=policy()):
            self.fetcher._route_browser_request(route, errors)
        self.assertEqual(errors, [])
        route.fulfill.assert_called_once_with(response=final)
        route.abort.assert_not_called()


if __name__ == "__main__":
    unittest.main()
