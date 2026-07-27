import argparse
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import citeline_merge_emails as merge
import citeline_query_builder as query
import investigator_matcher as matcher


def write_workbook(path: Path, headers: list[str], rows: list[list[object]]) -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    workbook.save(path)


def write_aliases(path: Path, rows: list[list[str]]) -> None:
    lines = ["meeting_name\tciteline_name\tnote"]
    lines.extend("\t".join(row) for row in rows)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_workbook(path: Path) -> tuple[list[object], list[tuple[object, ...]]]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True)
    sheet = workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    return list(rows[0]), rows[1:]


class CitelineWorkflowTest(unittest.TestCase):
    def test_query_builder_resolves_runtime_defaults(self):
        args = query.build_parser().parse_args(
            ["--early-report", "data/combined/early.xlsx", "--batch-size", "50"]
        )

        resolved = query.resolve_runtime_args(args)

        self.assertEqual(resolved.download_dir, Path("data/combined/download"))
        self.assertEqual(resolved.export_prefix, "citeline-50")
        self.assertEqual(resolved.browser_channel, "chrome")
        self.assertTrue(resolved.oncology_filter)

    def test_query_builder_preserves_explicit_runtime_paths_and_prefix(self):
        args = query.build_parser().parse_args(
            [
                "--early-report",
                "data/combined/early.xlsx",
                "--download-dir",
                "data/citeline/custom",
                "--export-prefix",
                "esmo",
            ]
        )

        resolved = query.resolve_runtime_args(args)

        self.assertEqual(resolved.download_dir, Path("data/citeline/custom"))
        self.assertEqual(resolved.export_prefix, "esmo")

    def test_query_builder_rejects_nonpositive_numeric_arguments(self):
        parser = query.build_parser()
        for option in (
            "--max-names",
            "--batch-size",
            "--batch-start",
            "--batch-limit",
            "--export-timeout-ms",
            "--timeout-ms",
        ):
            for value in ("0", "-1"):
                with self.subTest(option=option, value=value):
                    with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                        parser.parse_args(["--early-report", "early.xlsx", option, value])

    def test_query_builder_rejects_out_of_range_batch_before_browser_launch(self):
        with (
            mock.patch("sys.argv", ["citeline_query_builder.py", "--early-report", "early.xlsx", "--batch-start", "2"]),
            mock.patch.object(query, "read_early_report_names", return_value=[query.SearchName("Name 1", 1)]),
            mock.patch.object(query, "run_browser") as run_browser,
            mock.patch("sys.stderr"),
        ):
            result = query.main()

        self.assertEqual(result, 1)
        run_browser.assert_not_called()

    def test_query_builder_extracts_unique_paste_into_citeline_names(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "early.xlsx"
            write_workbook(
                path,
                ["first_author", "paste_into_citeline", "drug_name"],
                [
                    ["Alice Smith", "Smith, Alice", "DrugA"],
                    ["", "", "DrugB"],
                    ["Bob Jones", "Jones, Bob", "DrugC"],
                    ["Alice Smith", "Smith, Alice", "DrugD"],
                ],
            )

            names = query.read_early_report_names(path)

        self.assertEqual([item.name for item in names], ["Smith, Alice", "Jones, Bob"])
        self.assertEqual([item.row_count for item in names], [2, 1])

    def test_query_builder_uses_paste_into_citeline_as_is(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "early.xlsx"
            write_workbook(
                path,
                ["first_author", "paste_into_citeline", "drug_name"],
                [
                    ["Timothy Anthony Yap", "Yap, Timothy A", "DrugA"],
                    ["Michael Bonner B. Foote", "Foote, Michael B", "DrugB"],
                    ["Alice Smith", "Smith, Alice", "DrugC"],
                    ["Timothy A. Yap", "Yap, T A", "DrugD"],
                ],
            )

            names = query.read_early_report_names(path)

        self.assertEqual([item.name for item in names], ["Yap, Timothy A", "Foote, Michael B", "Smith, Alice", "Yap, T A"])
        self.assertEqual([item.row_count for item in names], [1, 1, 1, 1])

    def test_query_builder_requires_paste_into_citeline_column(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "early.xlsx"
            write_workbook(
                path,
                ["first_author", "drug_name"],
                [["E. Garralda", "DrugA"]],
            )

            with self.assertRaisesRegex(ValueError, "paste_into_citeline"):
                query.read_early_report_names(path)

    def test_query_builder_prefers_paste_into_citeline_column(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "early.xlsx"
            write_workbook(
                path,
                ["first_author", "paste_into_citeline", "drug_name"],
                [
                    ["Garralda, E.", "Garralda, E", "DrugA"],
                    ["Timothy Anthony Yap", "Yap, T A", "DrugB"],
                    ["Timothy A. Yap", "Yap, T A", "DrugC"],
                ],
            )

            names = query.read_early_report_names(path)

        self.assertEqual([item.name for item in names], ["Garralda, E", "Yap, T A"])
        self.assertEqual([item.row_count for item in names], [1, 2])

    def test_query_builder_adds_curated_citeline_aliases(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            path = directory_path / "early.xlsx"
            alias_path = directory_path / "aliases.tsv"
            write_workbook(
                path,
                ["first_author", "paste_into_citeline", "drug_name"],
                [
                    ["Ruth Plummer", "Plummer, Ruth", "DrugA"],
                    ["Alice Smith", "Smith, Alice", "DrugB"],
                ],
            )
            write_aliases(alias_path, [["Ruth Plummer", "Elizabeth R Plummer", "known Citeline name"]])

            names = query.read_early_report_names(path, alias_path)

        self.assertEqual([item.name for item in names], ["Plummer, Ruth", "Elizabeth R Plummer", "Smith, Alice"])
        self.assertEqual([item.row_count for item in names], [1, 1, 1])

    def test_query_builder_deduplicates_curated_aliases(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            path = directory_path / "early.xlsx"
            alias_path = directory_path / "aliases.tsv"
            write_workbook(
                path,
                ["first_author", "paste_into_citeline", "drug_name"],
                [
                    ["Ruth Plummer", "Plummer, Ruth", "DrugA"],
                    ["Ruth Plummer", "Plummer, Ruth", "DrugB"],
                ],
            )
            write_aliases(
                alias_path,
                [
                    ["Ruth Plummer", "Elizabeth R Plummer", "known Citeline name"],
                    ["Plummer, Ruth", "Elizabeth R Plummer", "duplicate alias form"],
                ],
            )

            names = query.read_early_report_names(path, alias_path)

        self.assertEqual([item.name for item in names], ["Plummer, Ruth", "Elizabeth R Plummer"])
        self.assertEqual([item.row_count for item in names], [2, 2])

    def test_query_builder_can_disable_curated_aliases(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            path = directory_path / "early.xlsx"
            alias_path = directory_path / "aliases.tsv"
            write_workbook(
                path,
                ["first_author", "paste_into_citeline", "drug_name"],
                [["Ruth Plummer", "Plummer, Ruth", "DrugA"]],
            )
            write_aliases(alias_path, [["Ruth Plummer", "Elizabeth R Plummer", "known Citeline name"]])

            names = query.read_early_report_names(path, alias_path, use_aliases=False)

        self.assertEqual([item.name for item in names], ["Plummer, Ruth"])

    def test_query_builder_writes_names_tsv(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "names.tsv"
            query.write_names_tsv([query.SearchName("Alice Smith", 2)], path)

            text = path.read_text(encoding="utf-8")

        self.assertIn("search_name\tearly_report_row_count", text)
        self.assertIn("Alice Smith\t2", text)

    def test_query_builder_splits_names_into_batches(self):
        names = [query.SearchName(f"Name {index}", index) for index in range(1, 8)]

        batches = query.split_batches(names, 3)

        self.assertEqual([[item.name for item in batch] for batch in batches], [
            ["Name 1", "Name 2", "Name 3"],
            ["Name 4", "Name 5", "Name 6"],
            ["Name 7"],
        ])

    def test_query_builder_selects_resumable_batch_window(self):
        names = [query.SearchName(f"Name {index}", index) for index in range(1, 11)]

        batches = query.selected_batches(names, batch_size=3, batch_start=2, batch_limit=2)

        self.assertEqual([batch_number for batch_number, _ in batches], [2, 3])
        self.assertEqual([[item.name for item in batch] for _, batch in batches], [
            ["Name 4", "Name 5", "Name 6"],
            ["Name 7", "Name 8", "Name 9"],
        ])

    def test_query_builder_writes_batch_name_tsvs(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            names = [query.SearchName(f"Name {index}", index) for index in range(1, 5)]

            count = query.write_batch_names_tsvs(names, 2, directory_path, "batch")

            self.assertEqual(count, 2)
            first = (directory_path / "batch_001.tsv").read_text(encoding="utf-8")
            second = (directory_path / "batch_002.tsv").read_text(encoding="utf-8")

        self.assertIn("Name 1\t1", first)
        self.assertIn("Name 2\t2", first)
        self.assertIn("Name 3\t3", second)
        self.assertIn("Name 4\t4", second)

    def test_query_builder_formats_bulk_upload_names(self):
        names = [
            query.SearchName("Paz-Ares, Luis", 2),
            query.SearchName("Tan, David S", 1),
        ]

        self.assertEqual(query.bulk_upload_text(names), "Paz-Ares, Luis\nTan, David S")

    def test_query_builder_uses_prefix_and_batch_number_for_download_filename(self):
        self.assertEqual(
            query.batch_export_filename("citeline-100", 3, "Investigator Export.xlsx"),
            "citeline-100_003.xlsx",
        )
        self.assertEqual(
            query.batch_export_filename("ESMO / Europe", 12, "Investigators.csv"),
            "ESMO _ Europe_012.csv",
        )

    def test_query_builder_only_records_successfully_saved_downloads(self):
        class Download:
            suggested_filename = "Investigator Export.xlsx"

            def __init__(self, error: Exception | None = None):
                self.error = error
                self.target: Path | None = None

            def save_as(self, target: Path) -> None:
                if self.error:
                    raise self.error
                self.target = target

        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            saved: list[Path] = []
            successful = Download()

            with mock.patch("sys.stderr"):
                target = query.save_batch_download(successful, directory_path, "citeline-100", 2, saved)

            self.assertEqual(target, directory_path / "citeline-100_002.xlsx")
            self.assertEqual(successful.target, target)
            self.assertEqual(saved, [target])

            with mock.patch("sys.stderr"), self.assertRaisesRegex(OSError, "disk full"):
                query.save_batch_download(
                    Download(OSError("disk full")),
                    directory_path,
                    "citeline-100",
                    3,
                    saved,
                )

        self.assertEqual(saved, [target])

    def test_query_builder_stops_when_visible_spinner_never_clears(self):
        class Spinner:
            def wait_for(self, state: str, timeout: int) -> None:
                if state == "hidden":
                    raise TimeoutError("still visible")

        class Locator:
            first = Spinner()

        class Page:
            def locator(self, selector: str) -> Locator:
                return Locator()

        with mock.patch("sys.stderr"), self.assertRaisesRegex(query.LoadingSpinnerTimeoutError, "did not disappear"):
            query.wait_for_loading_spinner(Page(), 1, 1, "after name entry")

    def test_query_builder_does_not_continue_after_failed_manual_spinner_check(self):
        class Spinner:
            def wait_for(self, state: str, timeout: int) -> None:
                if state == "hidden":
                    raise TimeoutError("still visible")

        class Locator:
            first = Spinner()

        class Page:
            def locator(self, selector: str) -> Locator:
                return Locator()

        with (
            mock.patch("builtins.input", return_value=""),
            mock.patch("sys.stderr"),
            self.assertRaisesRegex(query.LoadingSpinnerTimeoutError, "still visible"),
        ):
            query.wait_for_loading_spinner_with_manual_fallback(Page(), 1, 1, 1, "after name entry")

    def test_query_builder_clears_stale_and_final_investigator_groups(self):
        args = argparse.Namespace(
            batch_size=2,
            batch_start=1,
            batch_limit=1,
            timeout_ms=1,
            export_timeout_ms=1,
            download_dir=Path("download"),
            export_prefix="citeline-2",
        )
        names = [query.SearchName("Name 1", 1), query.SearchName("Name 2", 1)]

        with (
            mock.patch.object(query, "ensure_query_panel_open"),
            mock.patch.object(query, "clear_investigator_name_set_with_manual_fallback") as clear,
            mock.patch.object(query, "wait_for_loading_spinner_with_manual_fallback"),
            mock.patch.object(query, "select_investigator_all_names_with_manual_retry"),
            mock.patch.object(query, "bulk_upload_investigator_names_with_manual_fallback"),
            mock.patch.object(query, "export_all_columns_with_manual_fallback") as export,
            mock.patch("builtins.input", return_value=""),
            mock.patch("sys.stderr"),
        ):
            query.run_browser_batches(object(), args, names, [])

        self.assertEqual(clear.call_count, 2)
        export.assert_called_once()

    def test_query_builder_does_not_clear_batch_after_unsaved_export(self):
        args = argparse.Namespace(
            batch_size=1,
            batch_start=1,
            batch_limit=1,
            timeout_ms=1,
            export_timeout_ms=1,
            download_dir=Path("download"),
            export_prefix="citeline-1",
        )
        names = [query.SearchName("Name 1", 1)]

        with (
            mock.patch.object(query, "ensure_query_panel_open"),
            mock.patch.object(query, "clear_investigator_name_set_with_manual_fallback") as clear,
            mock.patch.object(query, "wait_for_loading_spinner_with_manual_fallback"),
            mock.patch.object(query, "select_investigator_all_names_with_manual_retry"),
            mock.patch.object(query, "bulk_upload_investigator_names_with_manual_fallback"),
            mock.patch.object(
                query,
                "export_all_columns_with_manual_fallback",
                side_effect=RuntimeError("download was not saved"),
            ),
            mock.patch("sys.stderr"),
            self.assertRaisesRegex(RuntimeError, "download was not saved"),
        ):
            query.run_browser_batches(object(), args, names, [])

        self.assertEqual(clear.call_count, 1)

    def test_merge_emails_statuses_and_preserves_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "drug_name"],
                [
                    ["Alice Smith", "DrugA"],
                    ["Bob Jones", "DrugB"],
                    ["Carol Lee", "DrugC"],
                    ["Dana Ng", "DrugD"],
                    ["Eve Patel", "DrugE"],
                ],
            )
            write_workbook(
                citeline_path,
                ["First Name", "Last Name", "Investigator Full Name", "Email Address", "All Affiliations"],
                [
                    ["Alice", "Smith", "Alice Smith", "alice@example.test", "Cancer Center"],
                    ["Bob", "Jones", "Bob Jones", "", "Hospital A"],
                    ["Carol", "Lee", "Carol Lee", "carol.one@example.test", "Hospital B"],
                    ["Carol", "Lee", "Carol Lee", "carol.two@example.test", "Hospital C"],
                    ["Frank", "Miller", "Frank Miller", "frank@example.test", "Hospital D"],
                ],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)

            from openpyxl import load_workbook

            workbook = load_workbook(out_path, read_only=True)
            sheet = workbook.active
            rows = list(sheet.iter_rows(values_only=True))
            headers = list(rows[0])
            status_index = headers.index("citeline_match_status")
            email_index = headers.index("citeline_email")
            count_index = headers.index("citeline_candidate_count")

        self.assertEqual(matched, 1)
        self.assertEqual(headers[0], "customization")
        self.assertEqual(headers[1], "first_author")
        self.assertEqual([row[0] for row in rows[1:]], [None, None, None, None, None])
        self.assertEqual([row[1] for row in rows[1:]], ["Alice Smith", "Bob Jones", "Carol Lee", "Dana Ng", "Eve Patel"])
        self.assertEqual(rows[1][email_index], "alice@example.test")
        self.assertEqual(rows[1][status_index], "matched_email")
        self.assertEqual(rows[2][status_index], "matched_no_email")
        self.assertEqual(rows[3][status_index], "multiple_matches")
        self.assertEqual(rows[3][count_index], 2)
        self.assertEqual(rows[4][status_index], "no_match")
        self.assertEqual(rows[5][status_index], "no_match")

    def test_merge_does_not_duplicate_existing_customization_column(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(early_path, ["customization", "first_author"], [["Personal note", "Alice Smith"]])
            write_workbook(
                citeline_path,
                ["Investigator Full Name", "Email Address"],
                [["Alice Smith", "alice@example.test"]],
            )

            merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)

        self.assertEqual(headers.count("customization"), 1)
        self.assertEqual(headers[0], "customization")
        self.assertEqual(rows[0][0], "Personal note")

    def test_merge_keeps_title_as_last_visible_column_and_sets_row_height(self):
        from openpyxl import load_workbook
        from openpyxl.utils import get_column_letter

        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"
            write_workbook(
                early_path,
                ["first_author", "drug_name", "title"],
                [["Alice Smith", "DrugA", "Study title"]],
            )
            write_workbook(
                citeline_path,
                ["Investigator Full Name", "Email Address"],
                [["Alice Smith", "alice@example.test"]],
            )

            merge.merge_emails(early_path, citeline_path, out_path)
            workbook = load_workbook(out_path)
            sheet = workbook.active
            headers = [cell.value for cell in sheet[1]]

        title_column = headers.index("title") + 1
        for index in range(1, title_column + 1):
            dimension = sheet.column_dimensions[get_column_letter(index)]
            self.assertFalse(dimension.hidden)
            self.assertEqual(dimension.outlineLevel, 0)
        detail_group = sheet.column_dimensions[get_column_letter(title_column + 1)]
        self.assertEqual(detail_group.min, title_column + 1)
        self.assertEqual(detail_group.max, len(headers))
        self.assertTrue(detail_group.hidden)
        self.assertEqual(detail_group.outlineLevel, 1)
        self.assertTrue(sheet.column_dimensions[get_column_letter(len(headers) + 1)].collapsed)
        self.assertEqual(sheet.row_dimensions[1].height, 15)
        self.assertEqual(sheet.row_dimensions[2].height, 15)

    def test_name_normalization_handles_last_comma_first(self):
        self.assertEqual(merge.compact_key("Van Laethem, Jean-Luc"), merge.compact_key("Jean Luc Van Laethem"))

    def test_citeline_merge_matches_full_middle_names_to_initial_only_records(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "drug_name"],
                [
                    ["Timothy Anthony Yap", "DrugA"],
                    ["Michael Bonner B. Foote", "DrugB"],
                ],
            )
            write_workbook(
                citeline_path,
                ["Investigator Full Name", "Email Address"],
                [
                    ["Timothy A Yap", "timothy@example.test"],
                    ["Michael B Foote", "michael@example.test"],
                ],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)

        self.assertEqual(matched, 2)
        first_author_index = headers.index("first_author")
        self.assertEqual([row[first_author_index] for row in rows], ["Timothy Anthony Yap", "Michael Bonner B. Foote"])
        self.assertEqual(rows[0][headers.index("citeline_email")], "timothy@example.test")
        self.assertEqual(rows[1][headers.index("citeline_email")], "michael@example.test")
        self.assertEqual(rows[0][headers.index("citeline_selected_name")], "Timothy A Yap")
        self.assertEqual(rows[1][headers.index("citeline_selected_name")], "Michael B Foote")

    def test_citeline_merge_matches_initial_author_to_full_citeline_name_with_context(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "first_author_country", "first_author_affiliation", "drug_name"],
                [
                    [
                        "T. A. Yap",
                        "United States",
                        "University of Texas MD Anderson Cancer Center, Houston, TX",
                        "DrugA",
                    ],
                ],
            )
            write_workbook(
                citeline_path,
                [
                    "First Name",
                    "Last Name",
                    "Investigator Full Name",
                    "Email Address",
                    "Investigator Country",
                    "Investigator State",
                    "Investigator Primary Organization Name",
                ],
                [
                    [
                        "Timothy",
                        "Yap",
                        "Timothy A. Yap",
                        "timothy@example.test",
                        "United States",
                        "Texas",
                        "University of Texas MD Anderson Cancer Center",
                    ],
                ],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 1)
        self.assertEqual(row[headers.index("citeline_email")], "timothy@example.test")
        self.assertEqual(row[headers.index("citeline_match_status")], "matched_email")
        self.assertEqual(row[headers.index("citeline_selected_name")], "Timothy A. Yap")
        self.assertEqual(row[headers.index("citeline_match_reason")], "country_unique")

    def test_citeline_merge_matches_initial_compound_surname_with_context(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "first_author_country", "first_author_location", "first_author_affiliation"],
                [
                    [
                        "E. Garralda",
                        "Spain",
                        "Barcelona, Spain",
                        "Vall d'Hebron Institute of Oncology, Barcelona, Spain",
                    ],
                ],
            )
            write_workbook(
                citeline_path,
                [
                    "First Name",
                    "Last Name",
                    "Investigator Full Name",
                    "Email Address",
                    "Investigator Country",
                    "Investigator City",
                    "Investigator Primary Organization Name",
                ],
                [
                    [
                        "Elena",
                        "Garralda Cabanas",
                        "Elena Garralda Cabanas",
                        "elena@example.test",
                        "Spain",
                        "Barcelona",
                        "Vall d'Hebron Institute of Oncology",
                    ],
                ],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 1)
        self.assertEqual(row[headers.index("citeline_email")], "elena@example.test")
        self.assertEqual(row[headers.index("citeline_match_status")], "matched_email")
        self.assertEqual(row[headers.index("citeline_selected_name")], "Elena Garralda Cabanas")
        self.assertEqual(row[headers.index("citeline_match_reason")], "country_unique")

    def test_citeline_merge_matches_shortened_given_name_with_context(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "first_author_country", "first_author_location", "first_author_affiliation"],
                [
                    [
                        "Drilon, Alexander",
                        "United States",
                        "New York, United States",
                        "Memorial Sloan Kettering Cancer Center, New York, United States",
                    ],
                ],
            )
            write_workbook(
                citeline_path,
                [
                    "First Name",
                    "Middle Name",
                    "Last Name",
                    "Investigator Full Name",
                    "Email Address",
                    "Investigator Country",
                    "Investigator State",
                    "Investigator Primary Organization Name",
                ],
                [
                    [
                        "Alexander Edward",
                        "D",
                        "Drilon",
                        "Drilon, Alexander Edward D",
                        "alexander@example.test",
                        "United States",
                        "New York",
                        "Memorial Sloan Kettering Cancer Center",
                    ],
                ],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 1)
        self.assertEqual(row[headers.index("citeline_email")], "alexander@example.test")
        self.assertEqual(row[headers.index("citeline_match_status")], "matched_email")
        self.assertEqual(row[headers.index("citeline_selected_name")], "Drilon, Alexander Edward D")
        self.assertEqual(row[headers.index("citeline_match_reason")], "country_unique")

    def test_citeline_merge_matches_compound_last_name_suffix_with_context(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "first_author_country", "first_author_city", "first_author_affiliation"],
                [
                    [
                        "Bockorny, Bruno",
                        "United States",
                        "Boston",
                        "Beth Israel Deaconess Medical Center, Boston, United States",
                    ],
                ],
            )
            write_workbook(
                citeline_path,
                [
                    "First Name",
                    "Middle Name",
                    "Last Name",
                    "Investigator Full Name",
                    "Email Address",
                    "Investigator Country",
                    "Investigator City",
                    "Investigator Primary Organization Name",
                ],
                [
                    [
                        "Bruno",
                        "B",
                        "Silva Bockorny",
                        "Bruno B Silva Bockorny",
                        "bruno@example.test",
                        "United States",
                        "Boston",
                        "Beth Israel Deaconess Medical Center",
                    ],
                ],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 1)
        self.assertEqual(row[headers.index("citeline_email")], "bruno@example.test")
        self.assertEqual(row[headers.index("citeline_match_status")], "matched_email")
        self.assertEqual(row[headers.index("citeline_selected_name")], "Bruno B Silva Bockorny")
        self.assertEqual(row[headers.index("citeline_match_reason")], "country_unique")

    def test_citeline_merge_does_not_auto_match_compound_last_name_suffix_without_context(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(early_path, ["first_author", "drug_name"], [["Bockorny, Bruno", "DrugA"]])
            write_workbook(
                citeline_path,
                [
                    "First Name",
                    "Middle Name",
                    "Last Name",
                    "Investigator Full Name",
                    "Email Address",
                    "Investigator Country",
                    "Investigator City",
                    "Investigator Primary Organization Name",
                ],
                [
                    [
                        "Bruno",
                        "B",
                        "Silva Bockorny",
                        "Bruno B Silva Bockorny",
                        "bruno@example.test",
                        "United States",
                        "Boston",
                        "Beth Israel Deaconess Medical Center",
                    ],
                ],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 0)
        self.assertEqual(row[headers.index("citeline_match_status")], "multiple_matches")
        self.assertEqual(row[headers.index("citeline_candidate_count")], 1)
        self.assertEqual(row[headers.index("citeline_email")], None)

    def test_citeline_merge_matches_curated_alias_with_context(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            alias_path = directory_path / "aliases.tsv"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "paste_into_citeline", "first_author_country", "first_author_affiliation"],
                [
                    [
                        "Ruth Plummer",
                        "Plummer, Ruth",
                        "United Kingdom",
                        "Newcastle University, Newcastle upon Tyne, United Kingdom",
                    ],
                ],
            )
            write_workbook(
                citeline_path,
                [
                    "Investigator Full Name",
                    "Email Address",
                    "Investigator Country",
                    "Investigator Primary Organization Name",
                ],
                [["Elizabeth R Plummer", "elizabeth@example.test", "United Kingdom", "Newcastle University"]],
            )
            write_aliases(alias_path, [["Ruth Plummer", "Elizabeth R Plummer", "known Citeline name"]])

            matched = merge.merge_emails(early_path, citeline_path, out_path, alias_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 1)
        self.assertEqual(row[headers.index("citeline_email")], "elizabeth@example.test")
        self.assertEqual(row[headers.index("citeline_match_status")], "matched_email")
        self.assertEqual(row[headers.index("citeline_selected_name")], "Elizabeth R Plummer")
        self.assertEqual(row[headers.index("citeline_match_reason")], "curated_name_alias:country_unique")

    def test_citeline_merge_does_not_auto_match_curated_alias_without_context(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            alias_path = directory_path / "aliases.tsv"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "paste_into_citeline", "drug_name"],
                [["Ruth Plummer", "Plummer, Ruth", "DrugA"]],
            )
            write_workbook(
                citeline_path,
                [
                    "Investigator Full Name",
                    "Email Address",
                    "Investigator Country",
                    "Investigator Primary Organization Name",
                ],
                [["Elizabeth R Plummer", "elizabeth@example.test", "United Kingdom", "Newcastle University"]],
            )
            write_aliases(alias_path, [["Ruth Plummer", "Elizabeth R Plummer", "known Citeline name"]])

            matched = merge.merge_emails(early_path, citeline_path, out_path, alias_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 0)
        self.assertEqual(row[headers.index("citeline_match_status")], "multiple_matches")
        self.assertEqual(row[headers.index("citeline_candidate_count")], 1)
        self.assertEqual(row[headers.index("citeline_email")], None)
        self.assertEqual(row[headers.index("citeline_match_reason")], "curated_name_alias:ambiguous_after_location")

    def test_citeline_merge_keeps_curated_alias_candidate_collisions_ambiguous(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            alias_path = directory_path / "aliases.tsv"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "paste_into_citeline", "first_author_country"],
                [["Ruth Plummer", "Plummer, Ruth", "United Kingdom"]],
            )
            write_workbook(
                citeline_path,
                ["Investigator Full Name", "Email Address", "Investigator Country"],
                [
                    ["Elizabeth R Plummer", "one@example.test", "United Kingdom"],
                    ["Elizabeth R Plummer", "two@example.test", "United Kingdom"],
                ],
            )
            write_aliases(alias_path, [["Ruth Plummer", "Elizabeth R Plummer", "known Citeline name"]])

            matched = merge.merge_emails(early_path, citeline_path, out_path, alias_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 0)
        self.assertEqual(row[headers.index("citeline_match_status")], "multiple_matches")
        self.assertEqual(row[headers.index("citeline_candidate_count")], 2)
        self.assertEqual(row[headers.index("citeline_email")], None)

    def test_citeline_merge_does_not_auto_match_shortened_given_name_without_context(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(early_path, ["first_author", "drug_name"], [["Drilon, Alexander", "DrugA"]])
            write_workbook(
                citeline_path,
                [
                    "First Name",
                    "Middle Name",
                    "Last Name",
                    "Investigator Full Name",
                    "Email Address",
                    "Investigator Country",
                    "Investigator State",
                    "Investigator Primary Organization Name",
                ],
                [
                    [
                        "Alexander Edward",
                        "D",
                        "Drilon",
                        "Drilon, Alexander Edward D",
                        "alexander@example.test",
                        "United States",
                        "New York",
                        "Memorial Sloan Kettering Cancer Center",
                    ],
                ],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 0)
        self.assertEqual(row[headers.index("citeline_match_status")], "multiple_matches")
        self.assertEqual(row[headers.index("citeline_candidate_count")], 1)
        self.assertEqual(row[headers.index("citeline_email")], None)

    def test_citeline_merge_does_not_auto_match_initial_variant_without_context(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(early_path, ["first_author", "drug_name"], [["T. A. Yap", "DrugA"]])
            write_workbook(
                citeline_path,
                [
                    "First Name",
                    "Last Name",
                    "Investigator Full Name",
                    "Email Address",
                    "Investigator Country",
                    "Investigator State",
                    "Investigator Primary Organization Name",
                ],
                [
                    [
                        "Timothy",
                        "Yap",
                        "Timothy A. Yap",
                        "timothy@example.test",
                        "United States",
                        "Texas",
                        "University of Texas MD Anderson Cancer Center",
                    ],
                ],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 0)
        self.assertEqual(row[headers.index("citeline_match_status")], "multiple_matches")
        self.assertEqual(row[headers.index("citeline_candidate_count")], 1)
        self.assertEqual(row[headers.index("citeline_email")], None)

    def test_citeline_merge_matches_structured_compound_last_names_with_context(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "first_author_country", "first_author_location", "drug_name"],
                [
                    ["Elena Garralda", "Spain", "Barcelona, Spain", "DrugA"],
                    ["Ana Oaknin", "Spain", "Barcelona, Spain", "DrugB"],
                ],
            )
            write_workbook(
                citeline_path,
                [
                    "First Name",
                    "Last Name",
                    "Investigator Full Name",
                    "Email Address",
                    "Investigator Country",
                    "Investigator City",
                ],
                [
                    ["Elena", "Garralda Cabanas", "Elena Garralda Cabanas", "elena@example.test", "Spain", "Barcelona"],
                    ["Ana", "Oaknin Benzaquen", "Ana Oaknin Benzaquen", "ana@example.test", "Spain", "Barcelona"],
                ],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)

        self.assertEqual(matched, 2)
        first_author_index = headers.index("first_author")
        self.assertEqual([row[first_author_index] for row in rows], ["Elena Garralda", "Ana Oaknin"])
        self.assertEqual(rows[0][headers.index("citeline_email")], "elena@example.test")
        self.assertEqual(rows[1][headers.index("citeline_email")], "ana@example.test")
        self.assertEqual(rows[0][headers.index("citeline_selected_name")], "Elena Garralda Cabanas")
        self.assertEqual(rows[1][headers.index("citeline_selected_name")], "Ana Oaknin Benzaquen")
        self.assertEqual(rows[0][headers.index("citeline_match_reason")], "country_unique")
        self.assertEqual(rows[1][headers.index("citeline_match_reason")], "country_unique")

    def test_citeline_merge_does_not_auto_match_compound_last_name_prefix_without_context(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(early_path, ["first_author", "drug_name"], [["Elena Garralda", "DrugA"]])
            write_workbook(
                citeline_path,
                ["First Name", "Last Name", "Investigator Full Name", "Email Address"],
                [["Elena", "Garralda Cabanas", "Elena Garralda Cabanas", "elena@example.test"]],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 0)
        self.assertEqual(row[headers.index("citeline_match_status")], "multiple_matches")
        self.assertEqual(row[headers.index("citeline_candidate_count")], 1)
        self.assertEqual(row[headers.index("citeline_email")], None)

    def test_citeline_merge_keeps_compound_last_name_prefix_collisions_ambiguous(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "first_author_country", "drug_name"],
                [["Ana Oaknin", "Spain", "DrugA"]],
            )
            write_workbook(
                citeline_path,
                ["First Name", "Last Name", "Investigator Full Name", "Email Address", "Investigator Country"],
                [
                    ["Ana", "Oaknin Benzaquen", "Ana Oaknin Benzaquen", "ana.one@example.test", "Spain"],
                    ["Ana", "Oaknin Other", "Ana Oaknin Other", "ana.two@example.test", "Spain"],
                ],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 0)
        self.assertEqual(row[headers.index("citeline_match_status")], "multiple_matches")
        self.assertEqual(row[headers.index("citeline_candidate_count")], 2)
        self.assertEqual(row[headers.index("citeline_email")], None)

    def test_generic_matcher_resolves_duplicate_by_country(self):
        records = {
            matcher.compact_key("Alice Smith"): [
                matcher.SourceInvestigator("Alice Smith", email="us@example.test", country="United States"),
                matcher.SourceInvestigator("Alice Smith", email="fr@example.test", country="France"),
            ]
        }

        decision = matcher.match_investigator(matcher.QueryInvestigator("Alice Smith", country="France"), records)

        self.assertEqual(decision.status, "matched_email")
        self.assertEqual(decision.selected.email, "fr@example.test")
        self.assertEqual(decision.reason, "country_unique")

    def test_generic_matcher_resolves_duplicate_by_us_state(self):
        records = {
            matcher.compact_key("Alice Smith"): [
                matcher.SourceInvestigator("Alice Smith", email="tx@example.test", country="United States", subdivision="Texas"),
                matcher.SourceInvestigator(
                    "Alice Smith", email="ny@example.test", country="United States", subdivision="New York"
                ),
            ]
        }
        query = matcher.QueryInvestigator(
            "Alice Smith",
            country="United States",
            affiliation="MD Anderson Cancer Center, Houston, TX, USA",
        )

        decision = matcher.match_investigator(query, records)

        self.assertEqual(decision.status, "matched_email")
        self.assertEqual(decision.selected.email, "tx@example.test")
        self.assertEqual(decision.reason, "country_state_unique")

    def test_generic_matcher_resolves_duplicate_by_location_without_institution(self):
        records = {
            matcher.compact_key("Alice Smith"): [
                matcher.SourceInvestigator("Alice Smith", email="tx@example.test", country="United States", subdivision="Texas"),
                matcher.SourceInvestigator(
                    "Alice Smith", email="ny@example.test", country="United States", subdivision="New York"
                ),
            ]
        }
        query = matcher.QueryInvestigator("Alice Smith", country="United States", location="Houston, TX, USA")

        decision = matcher.match_investigator(query, records)

        self.assertEqual(decision.status, "matched_email")
        self.assertEqual(decision.selected.email, "tx@example.test")
        self.assertEqual(decision.reason, "country_state_unique")

    def test_generic_matcher_resolves_duplicate_by_canadian_province_name(self):
        records = {
            matcher.compact_key("Alice Smith"): [
                matcher.SourceInvestigator("Alice Smith", email="on@example.test", country="Canada", subdivision="Ontario"),
                matcher.SourceInvestigator("Alice Smith", email="bc@example.test", country="Canada", subdivision="British Columbia"),
            ]
        }
        query = matcher.QueryInvestigator(
            "Alice Smith",
            country="Canada",
            affiliation="Princess Margaret Cancer Centre, Toronto, Ontario, Canada",
        )

        decision = matcher.match_investigator(query, records)

        self.assertEqual(decision.status, "matched_email")
        self.assertEqual(decision.selected.email, "on@example.test")
        self.assertEqual(decision.reason, "country_state_unique")

    def test_generic_matcher_resolves_duplicate_by_institution(self):
        records = {
            matcher.compact_key("Alice Smith"): [
                matcher.SourceInvestigator(
                    "Alice Smith",
                    email="msk@example.test",
                    country="United States",
                    organizations=("Memorial Sloan Kettering Cancer Center",),
                ),
                matcher.SourceInvestigator(
                    "Alice Smith",
                    email="mayo@example.test",
                    country="United States",
                    organizations=("Mayo Clinic",),
                ),
            ]
        }
        query = matcher.QueryInvestigator(
            "Alice Smith",
            country="United States",
            affiliation="Memorial Sloan Kettering Cancer Center, New York, USA",
        )

        decision = matcher.match_investigator(query, records)

        self.assertEqual(decision.status, "matched_email")
        self.assertEqual(decision.selected.email, "msk@example.test")
        self.assertEqual(decision.reason, "institution_unique")

    def test_generic_matcher_leaves_ambiguous_institution_scores_unresolved(self):
        records = {
            matcher.compact_key("Alice Smith"): [
                matcher.SourceInvestigator(
                    "Alice Smith",
                    email="one@example.test",
                    country="United States",
                    organizations=("University Cancer Center East",),
                ),
                matcher.SourceInvestigator(
                    "Alice Smith",
                    email="two@example.test",
                    country="United States",
                    organizations=("University Cancer Center West",),
                ),
            ]
        }
        query = matcher.QueryInvestigator(
            "Alice Smith",
            country="United States",
            affiliation="University Cancer Center, USA",
        )

        decision = matcher.match_investigator(query, records)

        self.assertEqual(decision.status, "multiple_matches")
        self.assertEqual(decision.selected, None)

    def test_merge_resolves_duplicate_by_country_and_writes_audit_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "first_author_country", "first_author_affiliation"],
                [["Alice Smith", "France", "Gustave Roussy, Villejuif, France"]],
            )
            write_workbook(
                citeline_path,
                [
                    "Investigator Full Name",
                    "Emails",
                    "Investigator Country",
                    "Investigator State",
                    "Investigator Primary Organization Name",
                ],
                [
                    ["Alice Smith", "alice.us@example.test", "United States", "Texas", "MD Anderson"],
                    ["Alice Smith", "alice.fr@example.test", "France", "Ile-de-France", "Gustave Roussy"],
                ],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 1)
        self.assertEqual(row[headers.index("citeline_email")], "alice.fr@example.test")
        self.assertEqual(row[headers.index("citeline_match_status")], "matched_email")
        self.assertEqual(row[headers.index("citeline_match_reason")], "country_unique")
        self.assertEqual(row[headers.index("citeline_selected_organization")], "Gustave Roussy")

    def test_merge_missing_optional_citeline_columns_warns_without_crashing(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(
                early_path,
                ["first_author", "first_author_country", "first_author_affiliation", "first_author_location"],
                [["Alice Smith", "United States", "", "Houston, TX, USA"]],
            )
            write_workbook(
                citeline_path,
                ["Investigator Full Name", "Emails"],
                [["Alice Smith", "alice@example.test"]],
            )

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 1)
        self.assertEqual(row[headers.index("citeline_match_status")], "matched_email")
        warnings = row[headers.index("citeline_match_warnings")]
        self.assertIn("missing_source_country", warnings)
        self.assertIn("missing_source_subdivision", warnings)
        self.assertIn("missing_source_organization", warnings)

    def test_merge_missing_citeline_email_column_matches_without_email(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(early_path, ["first_author"], [["Alice Smith"]])
            write_workbook(citeline_path, ["Investigator Full Name"], [["Alice Smith"]])

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 0)
        self.assertEqual(row[headers.index("citeline_match_status")], "matched_no_email")
        self.assertEqual(row[headers.index("citeline_email")], None)
        self.assertIn("missing_source_email", row[headers.index("citeline_match_warnings")])

    def test_merge_missing_citeline_name_fields_warns_without_crashing(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            early_path = directory_path / "early.xlsx"
            citeline_path = directory_path / "citeline.xlsx"
            out_path = directory_path / "merged.xlsx"

            write_workbook(early_path, ["first_author"], [["Alice Smith"]])
            write_workbook(citeline_path, ["Emails", "Investigator Country"], [["alice@example.test", "United States"]])

            matched = merge.merge_emails(early_path, citeline_path, out_path)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 0)
        self.assertEqual(row[headers.index("citeline_match_status")], "source_missing_name_fields")
        self.assertIn("missing_source_name_fields", row[headers.index("citeline_match_warnings")])


if __name__ == "__main__":
    unittest.main()
