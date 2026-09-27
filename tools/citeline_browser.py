"""Direct Playwright actions for the Citeline SiteTrove investigator workflow."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any

from playwright.sync_api import Download, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError


class LoadingSpinnerTimeoutError(RuntimeError):
    """Citeline showed a loading spinner that did not clear in time."""


class CitelineStateError(RuntimeError):
    """A Citeline action completed without producing the required page state."""


class CitelinePage:
    """Selector-first actions and state checks for the Citeline query page."""

    def __init__(self, page: Page, timeout_ms: int) -> None:
        self.page = page
        self.timeout_ms = timeout_ms

    def add_oncology_filter(self) -> None:
        self.page.get_by_role("button", name="TA / Disease / Patient Segment").click(timeout=self.timeout_ms)
        self.page.get_by_role("button", name="Oncology", exact=True).click(timeout=self.timeout_ms)

    def has_oncology_filter(self) -> bool:
        oncology = (
            self.page.locator("span.value")
            .filter(has_text=re.compile(r"^\s*Oncology\s*$"))
            .first
        )
        try:
            oncology.wait_for(timeout=self.timeout_ms)
            return True
        except PlaywrightTimeoutError:
            return False

    def investigator_all_names_button(self) -> Any:
        return (
            self.page.locator("button.text-filter-button")
            .filter(has_text=re.compile(r"Investigator All Names"))
            .first
        )

    def investigator_all_names_input_panel(self) -> Any:
        return self.page.locator("span.user-import button.user-import-button").first

    def expand_query_panel_if_collapsed(self) -> None:
        expand_button = (
            self.page.locator(
                '[data-testid="tooltipToggleButton"]'
                ':has(i.mdl-button-icon:has-text("keyboard_arrow_right")) '
                "button.FilterWrapper__toggleButton"
            )
            .first
        )
        try:
            expand_button.wait_for(state="visible", timeout=min(self.timeout_ms, 1000))
        except PlaywrightTimeoutError:
            return
        expand_button.click(timeout=self.timeout_ms)

    def ensure_query_panel_open(self) -> None:
        self.expand_query_panel_if_collapsed()
        investigator_button = self.investigator_all_names_button()
        try:
            investigator_button.wait_for(state="visible", timeout=min(self.timeout_ms, 1000))
            return
        except PlaywrightTimeoutError:
            pass

        self.page.locator(
            '[data-testid="tooltipToggleButton"] button.FilterWrapper__toggleButton'
        ).click(timeout=self.timeout_ms)
        investigator_button.wait_for(state="visible", timeout=self.timeout_ms)

    def open_investigator_all_names(self) -> None:
        self.ensure_query_panel_open()
        button = self.investigator_all_names_button()
        input_panel = self.investigator_all_names_input_panel()
        for attempt in range(2):
            try:
                button.click(timeout=self.timeout_ms)
                input_panel.wait_for(
                    state="visible",
                    timeout=self.timeout_ms,
                )
                return
            except PlaywrightTimeoutError:
                if attempt == 1:
                    raise

    def upload_investigator_names(self, text: str, first_name: str) -> None:
        self.investigator_all_names_input_panel().wait_for(
            state="visible",
            timeout=self.timeout_ms,
        )
        self.page.locator("span.user-import button.user-import-button").click(timeout=self.timeout_ms)
        self.page.locator("textarea[placeholder*='Keyword']").last.fill(
            text,
            timeout=self.timeout_ms,
        )
        self.page.locator(
            "input.mdl-radio__button[name='operator'][value='contains']"
        ).last.check(timeout=self.timeout_ms)
        (
            self.page.locator("button.confirm")
            .filter(has_text=re.compile(r"^Import$", re.IGNORECASE))
            .click(timeout=self.timeout_ms)
        )
        self.wait_for_uploaded_investigator_names(first_name)

    def wait_for_uploaded_investigator_names(self, first_name: str) -> None:
        if not first_name:
            raise ValueError("Cannot verify an empty Investigator All Names upload")
        (
            self.page.locator('[data-testid="query-panel-filter"]')
            .filter(has_text=first_name)
            .first.wait_for(timeout=self.timeout_ms)
        )

    def wait_for_loading_spinner(
        self,
        appear_timeout_ms: int,
        gone_timeout_ms: int,
        context: str,
    ) -> bool:
        spinner = self.page.locator("div.mdl-spinner__circle:visible").first
        try:
            spinner.wait_for(state="visible", timeout=appear_timeout_ms)
        except PlaywrightTimeoutError:
            return False
        try:
            spinner.wait_for(state="hidden", timeout=gone_timeout_ms)
        except PlaywrightTimeoutError as exc:
            raise LoadingSpinnerTimeoutError(
                f"Citeline loading spinner did not disappear {context} "
                f"within {gone_timeout_ms / 1000:g}s"
            ) from exc
        return True

    def verify_loading_spinner_gone(self, context: str) -> None:
        spinner = self.page.locator("div.mdl-spinner__circle:visible").first
        try:
            spinner.wait_for(state="hidden", timeout=self.timeout_ms)
        except PlaywrightTimeoutError as exc:
            raise LoadingSpinnerTimeoutError(
                f"Citeline loading spinner is still visible {context}; "
                "stopping before the next action"
            ) from exc

    def export_all_columns(self, export_timeout_ms: int) -> Download:
        self.page.locator(
            "div.ResultsTableExport-component__wrapper button.export-button"
        ).click(timeout=self.timeout_ms)
        all_columns = self.page.locator(
            "input.mdl-radio__button[name='exportColumnOptions'][value='allColumns']"
        ).last
        all_columns.wait_for(state="attached", timeout=self.timeout_ms)
        all_columns_id = all_columns.get_attribute("id")
        if not all_columns_id:
            raise CitelineStateError(
                "Citeline All Columns radio input has no associated label ID"
            )
        all_columns_label = self.page.locator(
            f'label[for="{all_columns_id}"]'
        ).last
        all_columns_label.wait_for(state="visible", timeout=self.timeout_ms)
        all_columns_label.click(timeout=self.timeout_ms)
        if not all_columns.is_checked():
            raise CitelineStateError(
                "Citeline export options opened, but All Columns was not selected"
            )
        continue_button = (
            self.page.locator("button.confirm")
            .filter(has_text=re.compile(r"^Continue$", re.IGNORECASE))
            .last
        )
        with self.page.expect_download(timeout=export_timeout_ms) as download_info:
            continue_button.click(timeout=self.timeout_ms)
        return download_info.value

    def capture_manual_download(
        self,
        trigger: Callable[[], None],
        export_timeout_ms: int,
    ) -> Download:
        with self.page.expect_download(timeout=export_timeout_ms) as download_info:
            trigger()
        return download_info.value

    def investigator_name_groups(self) -> Any:
        return self.page.locator('[data-testid="query-panel-group"]').filter(
            has_text=re.compile("Investigator All Names")
        )

    def clear_investigator_name_set(self) -> None:
        groups = self.investigator_name_groups()
        if groups.count() == 0:
            return
        groups.last.locator(
            'button.group-remove[title="Remove group"]'
        ).click(timeout=self.timeout_ms)
        if not self.wait_for_investigator_group_removed():
            raise CitelineStateError("Investigator All Names filter was still present after clear")

    def wait_for_investigator_group_removed(self) -> bool:
        groups = self.investigator_name_groups()
        deadline = time.monotonic() + (self.timeout_ms / 1000)
        while time.monotonic() < deadline:
            if groups.count() == 0:
                return True
            time.sleep(0.25)
        return False
