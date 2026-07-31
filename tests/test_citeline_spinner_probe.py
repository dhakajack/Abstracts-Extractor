import csv
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import citeline_query_builder as query
import citeline_spinner_probe as probe


class SpinnerTimeoutError(RuntimeError):
    pass


def make_config(**overrides):
    values = {
        "profile_dir": Path("profile"),
        "log_out": Path("probe.tsv"),
        "start_url": "",
        "browser_channel": "chrome",
        "oncology_filter": True,
        "batch_size": 1,
        "batch_start": 1,
        "interval_seconds": 900,
        "timeout_ms": 8000,
        "spinner_appear_timeout_ms": 15000,
        "spinner_timeout_ms": 300000,
        "manual_recovery_prompt": False,
    }
    values.update(overrides)
    return probe.ProbeConfig(**values)


class CitelineSpinnerProbeTest(unittest.TestCase):
    def test_resolves_cli_defaults(self):
        args = probe.build_parser().parse_args(["--early-report", "early.xlsx"])

        config = probe.config_from_args(args)

        self.assertEqual(config.profile_dir, Path("data/citeline/playwright_profile"))
        self.assertEqual(config.log_out, Path("data/citeline/citeline_spinner_probe.tsv"))
        self.assertEqual(config.start_url, query.DEFAULT_START_URL)
        self.assertEqual(config.browser_channel, "chrome")
        self.assertTrue(config.oncology_filter)
        self.assertEqual(config.batch_size, 100)
        self.assertEqual(config.batch_start, 1)
        self.assertEqual(config.interval_seconds, 900)
        self.assertEqual(config.spinner_timeout_ms, 300000)
        self.assertFalse(config.manual_recovery_prompt)

    def test_rejects_nonpositive_cli_numbers(self):
        parser = probe.build_parser()
        for option in (
            "--batch-size",
            "--batch-start",
            "--interval-minutes",
            "--timeout-ms",
            "--spinner-appear-timeout-ms",
            "--spinner-timeout-ms",
        ):
            for value in ("0", "-1"):
                with self.subTest(option=option, value=value):
                    with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                        parser.parse_args(["--early-report", "early.xlsx", option, value])

    def test_selects_one_fixed_full_batch(self):
        names = [query.SearchName(f"Name {index}", 1) for index in range(1, 11)]

        batch = probe.fixed_probe_batch(names, batch_size=3, batch_start=2)

        self.assertEqual([item.name for item in batch], ["Name 4", "Name 5", "Name 6"])

    def test_rejects_partial_fixed_batch(self):
        names = [query.SearchName(f"Name {index}", 1) for index in range(1, 5)]

        with self.assertRaisesRegex(ValueError, "requires exactly 3"):
            probe.fixed_probe_batch(names, batch_size=3, batch_start=2)

    def test_appends_log_header_once_and_formats_row(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "probe.tsv"
            result = probe.ProbeResult(
                started_at_local="2026-07-28T10:00:00+02:00",
                completed_at_local="2026-07-28T10:00:03+02:00",
                status="ok",
                batch_size=100,
                batch_start=1,
                spinner_seen=True,
                elapsed_seconds=2.5,
                timeout_seconds=300,
                message="done",
            )

            probe.append_probe_result(path, result)
            probe.append_probe_result(path, result)

            with path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle, delimiter="\t"))

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual(rows[0]["spinner_seen"], "true")
        self.assertEqual(rows[0]["elapsed_seconds"], "2.500")
        self.assertEqual(rows[0]["timeout_seconds"], "300.000")

    def test_upload_timing_starts_after_import_click(self):
        ui = mock.Mock()
        ui.timeout_ms = 8000
        events: list[str] = []
        panel = mock.Mock()
        panel.wait_for.side_effect = lambda **_kwargs: events.append("panel")
        ui.investigator_all_names_input_panel.return_value = panel

        upload_button = mock.Mock()
        upload_button.click.side_effect = lambda **_kwargs: events.append("upload")
        text_area = mock.Mock()
        text_area.fill.side_effect = lambda *_args, **_kwargs: events.append("fill")
        operator = mock.Mock()
        operator.check.side_effect = lambda **_kwargs: events.append("operator")
        import_button = mock.Mock()
        import_button.click.side_effect = lambda **_kwargs: events.append("import")

        upload_locator = mock.Mock()
        upload_locator.click = upload_button.click
        textarea_locator = mock.Mock()
        textarea_locator.last = text_area
        operator_locator = mock.Mock()
        operator_locator.last = operator
        confirm_locator = mock.Mock()
        confirm_locator.filter.return_value = import_button

        def locator(selector):
            return {
                "span.user-import button.user-import-button": upload_locator,
                "textarea[placeholder*='Keyword']": textarea_locator,
                "input.mdl-radio__button[name='operator'][value='contains']": operator_locator,
                "button.confirm": confirm_locator,
            }[selector]

        ui.page.locator.side_effect = locator

        def wait_for_spinner(*_args):
            events.append("spinner_wait")
            return True

        ui.wait_for_loading_spinner.side_effect = wait_for_spinner
        ticks = iter([10.0, 12.25])

        status, spinner_seen, elapsed, message = probe.click_import_and_measure_spinner(
            ui,
            [query.SearchName("Smith, Alice", 1)],
            15000,
            300000,
            SpinnerTimeoutError,
            monotonic=lambda: next(ticks),
        )

        self.assertEqual(status, "ok")
        self.assertTrue(spinner_seen)
        self.assertEqual(elapsed, 2.25)
        self.assertEqual(message, "Citeline loading spinner disappeared")
        self.assertEqual(events, ["panel", "upload", "fill", "operator", "import", "spinner_wait"])

    def test_run_trial_logs_timeout_without_clearing(self):
        config = make_config()
        ui = mock.Mock()
        ui.verify_loading_spinner_gone.return_value = None

        with mock.patch.object(
            probe,
            "click_import_and_measure_spinner",
            return_value=("timeout", True, 300.0, "still spinning"),
        ):
            result = probe.run_probe_trial(
                ui,
                [query.SearchName("Smith, Alice", 1)],
                config,
                SpinnerTimeoutError,
                now=mock.Mock(side_effect=["start", "done"]),
            )

        self.assertEqual(result.status, "timeout")
        ui.open_investigator_all_names.assert_called_once_with()
        ui.clear_investigator_name_set.assert_called_once_with()

    def test_run_trial_records_blocked_when_spinner_still_visible(self):
        config = make_config()
        ui = mock.Mock()
        ui.verify_loading_spinner_gone.side_effect = SpinnerTimeoutError("still visible")

        result = probe.run_probe_trial(
            ui,
            [query.SearchName("Smith, Alice", 1)],
            config,
            SpinnerTimeoutError,
            now=mock.Mock(side_effect=["start", "done"]),
        )

        self.assertEqual(result.status, "blocked_still_spinning")
        ui.open_investigator_all_names.assert_not_called()
        ui.clear_investigator_name_set.assert_not_called()

    def test_run_trial_clears_after_success(self):
        config = make_config()
        ui = mock.Mock()
        ui.verify_loading_spinner_gone.return_value = None

        with mock.patch.object(
            probe,
            "click_import_and_measure_spinner",
            return_value=("ok", True, 1.5, "done"),
        ):
            result = probe.run_probe_trial(
                ui,
                [query.SearchName("Smith, Alice", 1)],
                config,
                SpinnerTimeoutError,
                now=mock.Mock(side_effect=["start", "done"]),
            )

        self.assertEqual(result.status, "ok")
        self.assertEqual(ui.clear_investigator_name_set.call_count, 2)

    def test_run_trial_records_preclear_error_before_uploading(self):
        config = make_config()
        ui = mock.Mock()
        ui.verify_loading_spinner_gone.return_value = None
        ui.clear_investigator_name_set.side_effect = RuntimeError("stale group")

        result = probe.run_probe_trial(
            ui,
            [query.SearchName("Smith, Alice", 1)],
            config,
            SpinnerTimeoutError,
            now=mock.Mock(side_effect=["start", "done"]),
        )

        self.assertEqual(result.status, "clear_error")
        ui.open_investigator_all_names.assert_not_called()

    def test_clear_all_query_groups_uses_group_remove_buttons_until_empty(self):
        ui = mock.Mock()
        ui.timeout_ms = 8000
        groups = mock.Mock()
        groups.count.side_effect = [2, 1, 0]
        first_remove = mock.Mock()
        second_remove = mock.Mock()
        groups.last.locator.side_effect = [first_remove, second_remove]
        ui.page.locator.return_value = groups

        with mock.patch.object(probe.time, "sleep"):
            probe.clear_all_query_groups(ui)

        ui.page.locator.assert_called_once_with('[data-testid="query-panel-group"]')
        self.assertEqual(groups.last.locator.call_args_list, [
            mock.call('button.group-remove[title="Remove group"]'),
            mock.call('button.group-remove[title="Remove group"]'),
        ])
        first_remove.click.assert_called_once_with(timeout=8000)
        second_remove.click.assert_called_once_with(timeout=8000)

    def test_reset_query_for_next_upload_reloads_stuck_spinner_and_restores_oncology(self):
        config = make_config()
        ui = mock.Mock()
        ui.page.wait_for_load_state.return_value = None
        ui.wait_for_loading_spinner.return_value = False
        ui.has_oncology_filter.side_effect = [False, True]

        with mock.patch.object(probe, "clear_all_query_groups") as clear, mock.patch("sys.stderr"):
            probe.reset_query_for_next_upload(ui, config, SpinnerTimeoutError)

        ui.page.reload.assert_called_once_with(wait_until="domcontentloaded", timeout=30000)
        ui.ensure_query_panel_open.assert_called_once_with()
        clear.assert_called_once_with(ui)
        ui.add_oncology_filter.assert_called_once_with()

    def test_reset_query_for_next_upload_prefers_start_url_navigation(self):
        config = make_config(start_url="https://clinicalintelligence.citeline.com/investigators/results")
        ui = mock.Mock()
        ui.page.wait_for_load_state.return_value = None
        ui.wait_for_loading_spinner.return_value = False
        ui.has_oncology_filter.return_value = True

        with mock.patch.object(probe, "clear_all_query_groups"), mock.patch("sys.stderr"):
            probe.reset_query_for_next_upload(ui, config, SpinnerTimeoutError)

        ui.page.goto.assert_called_once_with(
            "https://clinicalintelligence.citeline.com/investigators/results",
            wait_until="domcontentloaded",
            timeout=30000,
        )
        ui.page.reload.assert_not_called()

    def test_ensure_oncology_filter_does_not_prompt_in_unattended_mode(self):
        config = make_config(manual_recovery_prompt=False)
        ui = mock.Mock()
        ui.has_oncology_filter.return_value = False
        ui.add_oncology_filter.side_effect = RuntimeError("panel collapsed")
        input_func = mock.Mock()

        with mock.patch("sys.stderr"), self.assertRaisesRegex(RuntimeError, "Oncology"):
            probe.ensure_oncology_filter(
                ui,
                config,
                SpinnerTimeoutError,
                input_func,
            )

        input_func.assert_not_called()

    def test_run_trial_resets_query_before_upload_when_requested(self):
        config = make_config()
        ui = mock.Mock()
        ui.verify_loading_spinner_gone.return_value = None

        with (
            mock.patch.object(probe, "reset_query_for_next_upload") as reset,
            mock.patch.object(
                probe,
                "click_import_and_measure_spinner",
                return_value=("ok", True, 1.5, "done"),
            ),
        ):
            result = probe.run_probe_trial(
                ui,
                [query.SearchName("Smith, Alice", 1)],
                config,
                SpinnerTimeoutError,
                reset_before_upload=True,
                now=mock.Mock(side_effect=["start", "done"]),
            )

        self.assertEqual(result.status, "ok")
        reset.assert_called_once_with(ui, config, SpinnerTimeoutError)

    def test_prompt_for_manual_recovery_alerts_and_verifies_page(self):
        config = make_config()
        ui = mock.Mock()
        ui.has_oncology_filter.return_value = True
        input_func = mock.Mock(return_value="")

        with mock.patch("sys.stderr"):
            probe.prompt_for_manual_recovery(ui, config, SpinnerTimeoutError, "logged out", input_func)

        input_func.assert_called_once()
        ui.ensure_query_panel_open.assert_called_once_with()
        ui.verify_loading_spinner_gone.assert_called_once_with("after manual recovery")
        ui.has_oncology_filter.assert_called_once_with()

    def test_prompt_for_manual_recovery_reprompts_until_page_verifies(self):
        config = make_config()
        ui = mock.Mock()
        ui.ensure_query_panel_open.side_effect = [RuntimeError("login page"), None]
        ui.has_oncology_filter.return_value = True
        input_func = mock.Mock(return_value="")

        with mock.patch("sys.stderr"):
            probe.prompt_for_manual_recovery(ui, config, SpinnerTimeoutError, "logged out", input_func)

        self.assertEqual(input_func.call_count, 2)
        self.assertEqual(ui.ensure_query_panel_open.call_count, 2)
        ui.verify_loading_spinner_gone.assert_called_once_with("after manual recovery")

    def test_run_loop_pauses_for_manual_recovery_after_upload_error(self):
        config = make_config(manual_recovery_prompt=True)
        ui = mock.Mock()
        upload_error = probe.ProbeResult(
            "start",
            "done",
            "upload_error",
            1,
            1,
            False,
            None,
            300,
            "logged out",
        )

        with (
            tempfile.TemporaryDirectory() as directory,
            mock.patch.object(probe, "run_probe_trial", side_effect=[upload_error, KeyboardInterrupt]),
            mock.patch.object(probe, "prompt_for_manual_recovery") as recovery,
            mock.patch.object(probe.time, "monotonic", side_effect=[100.0, 125.0, 125.0, 125.0]),
            mock.patch.object(probe.time, "sleep") as sleep,
            mock.patch("sys.stderr"),
        ):
            config = make_config(
                log_out=Path(directory) / "probe.tsv",
                manual_recovery_prompt=True,
            )
            with self.assertRaises(KeyboardInterrupt):
                probe.run_probe_loop(
                    ui,
                    [query.SearchName("Smith, Alice", 1)],
                    config,
                    SpinnerTimeoutError,
                )

        recovery.assert_called_once_with(ui, config, SpinnerTimeoutError, "logged out")
        sleep.assert_not_called()

    def test_run_loop_keeps_retrying_after_unattended_upload_error(self):
        config = make_config()
        ui = mock.Mock()
        upload_error = probe.ProbeResult(
            "start",
            "done",
            "upload_error",
            1,
            1,
            False,
            None,
            300,
            "logged out",
        )

        with (
            tempfile.TemporaryDirectory() as directory,
            mock.patch.object(probe, "run_probe_trial", side_effect=[upload_error, KeyboardInterrupt]) as trial,
            mock.patch.object(probe, "prompt_for_manual_recovery") as recovery,
            mock.patch.object(probe.time, "monotonic", side_effect=[100.0, 100.0, 100.0]),
            mock.patch.object(probe.time, "sleep") as sleep,
            mock.patch("sys.stderr"),
        ):
            config = make_config(log_out=Path(directory) / "probe.tsv")
            with self.assertRaises(KeyboardInterrupt):
                probe.run_probe_loop(
                    ui,
                    [query.SearchName("Smith, Alice", 1)],
                    config,
                    SpinnerTimeoutError,
                )

        self.assertFalse(trial.call_args_list[0].kwargs["reset_before_upload"])
        self.assertTrue(trial.call_args_list[1].kwargs["reset_before_upload"])
        recovery.assert_not_called()
        sleep.assert_called_once_with(900)

    def test_run_loop_resets_next_trial_after_timeout(self):
        config = make_config()
        ui = mock.Mock()
        timeout = probe.ProbeResult(
            "start",
            "done",
            "timeout",
            1,
            1,
            True,
            300,
            300,
            "still spinning",
        )

        with (
            tempfile.TemporaryDirectory() as directory,
            mock.patch.object(probe, "run_probe_trial", side_effect=[timeout, KeyboardInterrupt]) as trial,
            mock.patch.object(probe.time, "monotonic", side_effect=[100.0, 100.0, 100.0]),
            mock.patch.object(probe.time, "sleep") as sleep,
            mock.patch("sys.stderr"),
        ):
            config = make_config(log_out=Path(directory) / "probe.tsv")
            with self.assertRaises(KeyboardInterrupt):
                probe.run_probe_loop(
                    ui,
                    [query.SearchName("Smith, Alice", 1)],
                    config,
                    SpinnerTimeoutError,
                )

        self.assertFalse(trial.call_args_list[0].kwargs["reset_before_upload"])
        self.assertTrue(trial.call_args_list[1].kwargs["reset_before_upload"])
        sleep.assert_called_once_with(900)

    def test_run_loop_keeps_retrying_autonomous_reset_after_timeout_reset_error(self):
        config = make_config()
        ui = mock.Mock()
        timeout = probe.ProbeResult(
            "start",
            "done",
            "timeout",
            1,
            1,
            True,
            300,
            300,
            "still spinning",
        )
        upload_error = probe.ProbeResult(
            "start2",
            "done2",
            "upload_error",
            1,
            1,
            False,
            None,
            300,
            "click intercepted",
        )

        with (
            tempfile.TemporaryDirectory() as directory,
            mock.patch.object(
                probe,
                "run_probe_trial",
                side_effect=[timeout, upload_error, KeyboardInterrupt],
            ) as trial,
            mock.patch.object(probe, "prompt_for_manual_recovery") as recovery,
            mock.patch.object(probe.time, "monotonic", side_effect=[100.0, 100.0, 100.0, 100.0]),
            mock.patch.object(probe.time, "sleep"),
            mock.patch("sys.stderr"),
        ):
            config = make_config(log_out=Path(directory) / "probe.tsv")
            with self.assertRaises(KeyboardInterrupt):
                probe.run_probe_loop(
                    ui,
                    [query.SearchName("Smith, Alice", 1)],
                    config,
                    SpinnerTimeoutError,
                )

        self.assertFalse(trial.call_args_list[0].kwargs["reset_before_upload"])
        self.assertTrue(trial.call_args_list[1].kwargs["reset_before_upload"])
        self.assertTrue(trial.call_args_list[2].kwargs["reset_before_upload"])
        recovery.assert_not_called()


if __name__ == "__main__":
    unittest.main()
