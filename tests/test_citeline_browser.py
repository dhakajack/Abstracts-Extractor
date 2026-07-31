import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import citeline_browser as browser


class CitelinePageTest(unittest.TestCase):
    def test_adds_oncology_with_semantic_buttons(self):
        page = mock.Mock()
        ui = browser.CitelinePage(page, 8000)
        disease_button = mock.Mock()
        oncology_button = mock.Mock()
        page.get_by_role.side_effect = [disease_button, oncology_button]

        ui.add_oncology_filter()

        self.assertEqual(
            page.get_by_role.call_args_list,
            [
                mock.call("button", name="TA / Disease / Patient Segment"),
                mock.call("button", name="Oncology", exact=True),
            ],
        )
        disease_button.click.assert_called_once_with(timeout=8000)
        oncology_button.click.assert_called_once_with(timeout=8000)

    def test_oncology_absence_only_swallows_playwright_timeout(self):
        page = mock.Mock()
        ui = browser.CitelinePage(page, 8000)
        oncology = mock.Mock()
        page.locator.return_value.filter.return_value.first = oncology
        oncology.wait_for.side_effect = browser.PlaywrightTimeoutError("not present")

        self.assertFalse(ui.has_oncology_filter())

        oncology.wait_for.side_effect = RuntimeError("programming error")
        with self.assertRaisesRegex(RuntimeError, "programming error"):
            ui.has_oncology_filter()

    def test_opens_investigator_input_with_direct_button_click(self):
        ui = browser.CitelinePage(mock.Mock(), 8000)
        button = mock.Mock()
        panel = mock.Mock()

        with (
            mock.patch.object(ui, "ensure_query_panel_open"),
            mock.patch.object(ui, "investigator_all_names_button", return_value=button),
            mock.patch.object(ui, "investigator_all_names_input_panel", return_value=panel),
        ):
            ui.open_investigator_all_names()

        button.click.assert_called_once_with(timeout=8000)
        panel.wait_for.assert_called_once_with(state="visible", timeout=8000)

    def test_retries_investigator_button_after_post_clear_transition(self):
        ui = browser.CitelinePage(mock.Mock(), 8000)
        button = mock.Mock()
        panel = mock.Mock()
        panel.wait_for.side_effect = [
            browser.PlaywrightTimeoutError("subpanel remained closed"),
            None,
        ]

        with (
            mock.patch.object(ui, "ensure_query_panel_open"),
            mock.patch.object(ui, "investigator_all_names_button", return_value=button),
            mock.patch.object(
                ui,
                "investigator_all_names_input_panel",
                return_value=panel,
            ),
        ):
            ui.open_investigator_all_names()

        self.assertEqual(button.click.call_count, 2)
        self.assertEqual(
            panel.wait_for.call_args_list,
            [
                mock.call(state="visible", timeout=8000),
                mock.call(state="visible", timeout=8000),
            ],
        )

    def test_query_panel_already_open_does_not_click_toggle(self):
        page = mock.Mock()
        ui = browser.CitelinePage(page, 8000)
        investigator_button = mock.Mock()
        expand_button = mock.Mock()
        expand_button.wait_for.side_effect = browser.PlaywrightTimeoutError("already expanded")
        expand_locator = mock.Mock()
        expand_locator.filter.return_value.first = expand_button

        page.locator.return_value = expand_locator
        with mock.patch.object(ui, "investigator_all_names_button", return_value=investigator_button):
            ui.ensure_query_panel_open()

        page.locator.assert_called_once_with("button.FilterWrapper__toggleButton")
        expand_locator.filter.assert_called_once()
        expand_button.click.assert_not_called()
        investigator_button.wait_for.assert_called_once_with(
            state="visible",
            timeout=1000,
        )

    def test_query_panel_collapsed_clicks_scoped_toggle_and_verifies_open(self):
        page = mock.Mock()
        ui = browser.CitelinePage(page, 8000)
        investigator_button = mock.Mock()
        investigator_button.wait_for.side_effect = [browser.PlaywrightTimeoutError("panel closed"), None]
        expand_button = mock.Mock()
        expand_button.wait_for.side_effect = browser.PlaywrightTimeoutError("no hard-collapsed panel")
        expand_locator = mock.Mock()
        expand_locator.filter.return_value.first = expand_button
        toggle_button = mock.Mock()
        page.locator.side_effect = [expand_locator, toggle_button]

        with mock.patch.object(
            ui,
            "investigator_all_names_button",
            return_value=investigator_button,
        ):
            ui.ensure_query_panel_open()

        self.assertEqual(
            page.locator.call_args_list,
            [
                mock.call("button.FilterWrapper__toggleButton"),
                mock.call('[data-testid="tooltipToggleButton"] button.FilterWrapper__toggleButton'),
            ],
        )
        toggle_button.click.assert_called_once_with(timeout=8000)
        self.assertEqual(
            investigator_button.wait_for.call_args_list,
            [
                mock.call(state="visible", timeout=1000),
                mock.call(state="visible", timeout=8000),
            ],
        )

    def test_query_panel_hard_collapsed_clicks_keyboard_arrow_right(self):
        page = mock.Mock()
        ui = browser.CitelinePage(page, 8000)
        expand_button = mock.Mock()
        expand_locator = mock.Mock()
        expand_locator.filter.return_value.first = expand_button
        page.locator.return_value = expand_locator

        ui.expand_query_panel_if_collapsed()

        page.locator.assert_called_once_with("button.FilterWrapper__toggleButton")
        expand_locator.filter.assert_called_once()
        expand_button.wait_for.assert_called_once_with(state="visible", timeout=1000)
        expand_button.click.assert_called_once_with(timeout=8000)

    def test_bulk_upload_uses_confirmed_direct_selectors(self):
        page = mock.Mock()
        ui = browser.CitelinePage(page, 8000)
        input_panel = mock.Mock()
        upload_button = mock.Mock()
        textarea = mock.Mock()
        textarea_locator = mock.Mock(last=textarea)
        contains = mock.Mock()
        contains_locator = mock.Mock(last=contains)
        import_button = mock.Mock()
        confirm_locator = mock.Mock()
        confirm_locator.filter.return_value = import_button
        locators = {
            "span.user-import button.user-import-button": upload_button,
            "textarea[placeholder*='Keyword']": textarea_locator,
            "input.mdl-radio__button[name='operator'][value='contains']": contains_locator,
            "button.confirm": confirm_locator,
        }
        page.locator.side_effect = locators.__getitem__

        with (
            mock.patch.object(ui, "investigator_all_names_input_panel", return_value=input_panel),
            mock.patch.object(ui, "wait_for_uploaded_investigator_names") as verify,
        ):
            ui.upload_investigator_names("Paz-Ares, Luis", "Paz-Ares, Luis")

        input_panel.wait_for.assert_called_once_with(state="visible", timeout=8000)
        upload_button.click.assert_called_once_with(timeout=8000)
        textarea.fill.assert_called_once_with("Paz-Ares, Luis", timeout=8000)
        contains.check.assert_called_once_with(timeout=8000)
        import_button.click.assert_called_once_with(timeout=8000)
        verify.assert_called_once_with("Paz-Ares, Luis")

    def test_export_uses_direct_all_columns_and_continue_controls(self):
        page = mock.Mock()
        ui = browser.CitelinePage(page, 8000)
        export_button = mock.Mock()
        all_columns = mock.Mock()
        all_columns.get_attribute.return_value = "4760739"
        all_columns.is_checked.return_value = True
        all_columns_locator = mock.Mock(last=all_columns)
        all_columns_label = mock.Mock()
        all_columns_label_locator = mock.Mock(last=all_columns_label)
        continue_button = mock.Mock()
        confirm_locator = mock.Mock()
        confirm_locator.filter.return_value.last = continue_button
        locators = {
            "div.ResultsTableExport-component__wrapper button.export-button": export_button,
            "input.mdl-radio__button[name='exportColumnOptions'][value='allColumns']": all_columns_locator,
            'label[for="4760739"]': all_columns_label_locator,
            "button.confirm": confirm_locator,
        }
        page.locator.side_effect = locators.__getitem__
        download = mock.Mock()
        download_context = mock.MagicMock()
        download_context.__enter__.return_value.value = download
        page.expect_download.return_value = download_context

        result = ui.export_all_columns(900000)

        self.assertIs(result, download)
        export_button.click.assert_called_once_with(timeout=8000)
        all_columns.wait_for.assert_called_once_with(state="attached", timeout=8000)
        all_columns.get_attribute.assert_called_once_with("id")
        all_columns_label.wait_for.assert_called_once_with(state="visible", timeout=8000)
        all_columns_label.click.assert_called_once_with(timeout=8000)
        all_columns.is_checked.assert_called_once_with()
        continue_button.click.assert_called_once_with(timeout=8000)
        page.expect_download.assert_called_once_with(timeout=900000)

    def test_export_stops_before_continue_when_all_columns_is_not_checked(self):
        page = mock.Mock()
        ui = browser.CitelinePage(page, 8000)
        export_button = mock.Mock()
        all_columns = mock.Mock()
        all_columns.get_attribute.return_value = "4760739"
        all_columns.is_checked.return_value = False
        all_columns_locator = mock.Mock(last=all_columns)
        all_columns_label = mock.Mock()
        all_columns_label_locator = mock.Mock(last=all_columns_label)
        page.locator.side_effect = {
            "div.ResultsTableExport-component__wrapper button.export-button": export_button,
            "input.mdl-radio__button[name='exportColumnOptions'][value='allColumns']": (
                all_columns_locator
            ),
            'label[for="4760739"]': all_columns_label_locator,
        }.__getitem__

        with self.assertRaisesRegex(browser.CitelineStateError, "All Columns was not selected"):
            ui.export_all_columns(900000)

        all_columns.wait_for.assert_called_once_with(state="attached", timeout=8000)
        all_columns_label.click.assert_called_once_with(timeout=8000)
        page.expect_download.assert_not_called()

    def test_clear_uses_confirmed_remove_button(self):
        ui = browser.CitelinePage(mock.Mock(), 8000)
        groups = mock.Mock()
        groups.count.return_value = 1
        target = mock.Mock()
        groups.last = target
        remove_button = mock.Mock()
        target.locator.return_value = remove_button

        with (
            mock.patch.object(ui, "investigator_name_groups", return_value=groups),
            mock.patch.object(ui, "wait_for_investigator_group_removed", return_value=True),
        ):
            ui.clear_investigator_name_set()

        target.locator.assert_called_once_with('button.group-remove[title="Remove group"]')
        remove_button.click.assert_called_once_with(timeout=8000)

    def test_stops_when_visible_spinner_never_clears(self):
        page = mock.Mock()
        ui = browser.CitelinePage(page, 1)
        spinner = mock.Mock()
        page.locator.return_value.first = spinner
        spinner.wait_for.side_effect = [
            None,
            browser.PlaywrightTimeoutError("still visible"),
        ]

        with self.assertRaisesRegex(browser.LoadingSpinnerTimeoutError, "did not disappear"):
            ui.wait_for_loading_spinner(1, 1, "after name entry")

    def test_spinner_absence_only_swallows_playwright_timeout(self):
        page = mock.Mock()
        ui = browser.CitelinePage(page, 1)
        spinner = mock.Mock()
        page.locator.return_value.first = spinner
        spinner.wait_for.side_effect = browser.PlaywrightTimeoutError("not visible")

        self.assertFalse(ui.wait_for_loading_spinner(1, 1, "after name entry"))

        spinner.wait_for.side_effect = RuntimeError("programming error")
        with self.assertRaisesRegex(RuntimeError, "programming error"):
            ui.wait_for_loading_spinner(1, 1, "after name entry")


if __name__ == "__main__":
    unittest.main()
