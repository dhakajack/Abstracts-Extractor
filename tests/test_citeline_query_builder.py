import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import citeline_query_builder as query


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


class CitelineQueryBuilderTest(unittest.TestCase):
    def test_resolves_runtime_defaults(self):
        args = query.build_parser().parse_args(
            ["--early-report", "data/combined/early.xlsx", "--batch-size", "50"]
        )

        config = query.run_config_from_args(args)

        self.assertEqual(config.download_dir, Path("data/combined/download"))
        self.assertEqual(config.export_prefix, "citeline-50")
        self.assertEqual(config.browser_channel, "chrome")
        self.assertTrue(config.oncology_filter)

    def test_preserves_explicit_runtime_paths_and_prefix(self):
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

        config = query.run_config_from_args(args)

        self.assertEqual(config.download_dir, Path("data/citeline/custom"))
        self.assertEqual(config.export_prefix, "esmo")

    def test_rejects_nonpositive_numeric_arguments(self):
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

    def test_rejects_out_of_range_batch_before_browser_launch(self):
        with (
            mock.patch(
                "sys.argv",
                [
                    "citeline_query_builder.py",
                    "--early-report",
                    "early.xlsx",
                    "--batch-start",
                    "2",
                ],
            ),
            mock.patch.object(
                query,
                "read_early_report_names",
                return_value=[query.SearchName("Name 1", 1)],
            ),
            mock.patch.object(query, "run_browser") as run_browser,
            mock.patch("sys.stderr"),
        ):
            result = query.main()

        self.assertEqual(result, 1)
        run_browser.assert_not_called()

    def test_extracts_unique_paste_into_citeline_names(self):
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

    def test_uses_paste_into_citeline_as_is(self):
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

        self.assertEqual(
            [item.name for item in names],
            ["Yap, Timothy A", "Foote, Michael B", "Smith, Alice", "Yap, T A"],
        )
        self.assertEqual([item.row_count for item in names], [1, 1, 1, 1])

    def test_requires_paste_into_citeline_column(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "early.xlsx"
            write_workbook(
                path,
                ["first_author", "drug_name"],
                [["E. Garralda", "DrugA"]],
            )

            with self.assertRaisesRegex(ValueError, "paste_into_citeline"):
                query.read_early_report_names(path)

    def test_closes_read_only_workbook(self):
        workbook = mock.Mock()
        workbook.active.iter_rows.return_value = iter(
            [
                ("paste_into_citeline",),
                ("Smith, Alice",),
            ]
        )

        with mock.patch("openpyxl.load_workbook", return_value=workbook):
            names = query.read_early_report_names(
                Path("early.xlsx"),
                alias_file=None,
                use_aliases=False,
            )

        self.assertEqual([item.name for item in names], ["Smith, Alice"])
        workbook.close.assert_called_once_with()

    def test_prefers_paste_into_citeline_column(self):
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

    def test_adds_curated_citeline_aliases(self):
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
            write_aliases(
                alias_path,
                [["Ruth Plummer", "Elizabeth R Plummer", "known Citeline name"]],
            )

            names = query.read_early_report_names(path, alias_path)

        self.assertEqual(
            [item.name for item in names],
            ["Plummer, Ruth", "Elizabeth R Plummer", "Smith, Alice"],
        )
        self.assertEqual([item.row_count for item in names], [1, 1, 1])

    def test_deduplicates_curated_aliases(self):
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

        self.assertEqual(
            [item.name for item in names],
            ["Plummer, Ruth", "Elizabeth R Plummer"],
        )
        self.assertEqual([item.row_count for item in names], [2, 2])

    def test_can_disable_curated_aliases(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            path = directory_path / "early.xlsx"
            alias_path = directory_path / "aliases.tsv"
            write_workbook(
                path,
                ["first_author", "paste_into_citeline", "drug_name"],
                [["Ruth Plummer", "Plummer, Ruth", "DrugA"]],
            )
            write_aliases(
                alias_path,
                [["Ruth Plummer", "Elizabeth R Plummer", "known Citeline name"]],
            )

            names = query.read_early_report_names(
                path,
                alias_path,
                use_aliases=False,
            )

        self.assertEqual([item.name for item in names], ["Plummer, Ruth"])

    def test_writes_names_tsv(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "names.tsv"
            query.write_names_tsv([query.SearchName("Alice Smith", 2)], path)

            text = path.read_text(encoding="utf-8")

        self.assertIn("search_name\tearly_report_row_count", text)
        self.assertIn("Alice Smith\t2", text)

    def test_splits_names_into_batches(self):
        names = [query.SearchName(f"Name {index}", index) for index in range(1, 8)]

        batches = query.split_batches(names, 3)

        self.assertEqual(
            [[item.name for item in batch] for batch in batches],
            [
                ["Name 1", "Name 2", "Name 3"],
                ["Name 4", "Name 5", "Name 6"],
                ["Name 7"],
            ],
        )

    def test_builds_resumable_batch_plan(self):
        names = [query.SearchName(f"Name {index}", index) for index in range(1, 11)]

        batches = query.build_batch_plan(
            names,
            batch_size=3,
            batch_start=2,
            batch_limit=2,
        )

        self.assertEqual([batch.number for batch in batches], [2, 3])
        self.assertEqual(
            [[item.name for item in batch.names] for batch in batches],
            [
                ["Name 4", "Name 5", "Name 6"],
                ["Name 7", "Name 8", "Name 9"],
            ],
        )

    def test_writes_batch_name_tsvs(self):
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

    def test_formats_bulk_upload_names(self):
        names = (
            query.SearchName("Paz-Ares, Luis", 2),
            query.SearchName("Tan, David S", 1),
        )

        self.assertEqual(query.bulk_upload_text(names), "Paz-Ares, Luis\nTan, David S")

    def test_uses_prefix_and_batch_number_for_download_filename(self):
        self.assertEqual(
            query.batch_export_filename("citeline-100", 3, "Investigator Export.xlsx"),
            "citeline-100_003.xlsx",
        )
        self.assertEqual(
            query.batch_export_filename("ESMO / Europe", 12, "Investigators.csv"),
            "ESMO _ Europe_012.csv",
        )

    def test_only_records_successfully_saved_downloads(self):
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
                target = query.save_batch_download(
                    successful,
                    directory_path,
                    "citeline-100",
                    2,
                    saved,
                )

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


if __name__ == "__main__":
    unittest.main()
