import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import asco_member_lookup as asco
import investigator_matcher as matcher


EXAMPLE_RESULT = Path("ExampleWebPages/Member Directory - American Society of Clinical Oncology_with_result.html")
EXAMPLE_NO_RESULT = Path("ExampleWebPages/Member Directory - American Society of Clinical Oncology.html")


def write_workbook(path: Path, headers: list[str], rows: list[list[object]]) -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    workbook.save(path)


def read_workbook(path: Path) -> tuple[list[object], list[tuple[object, ...]]]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True)
    sheet = workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    return list(rows[0]), rows[1:]


class AscoMemberLookupTest(unittest.TestCase):
    def test_parse_saved_result_page(self):
        if not EXAMPLE_RESULT.exists():
            self.skipTest(f"{EXAMPLE_RESULT} is not available")

        records = asco.parse_asco_member_directory_html(EXAMPLE_RESULT.read_text(encoding="utf-8", errors="ignore"))

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].source_name, "Jack Welch, MD, PhD")
        self.assertEqual(records[0].email, "dhakajack@gmail.com")
        self.assertEqual(records[0].organizations, ("Theradex Oncology",))
        self.assertEqual(records[0].city, "Crawley")
        self.assertEqual(records[0].country, "United Kingdom")
        self.assertIn("UserKey=", records[0].metadata["profile_url"])

    def test_parse_saved_no_result_page(self):
        if not EXAMPLE_NO_RESULT.exists():
            self.skipTest(f"{EXAMPLE_NO_RESULT} is not available")

        records = asco.parse_asco_member_directory_html(EXAMPLE_NO_RESULT.read_text(encoding="utf-8", errors="ignore"))

        self.assertEqual(records, [])

    def test_parse_minimal_result_html(self):
        html = """
        <div id="MainCopy_ctl11_Contacts_pnlRow_0">
          <a id="MainCopy_ctl11_Contacts_DisplayName_0"
             href="https://myconnection.asco.org/profile?UserKey=abc">Alice Smith</a>
          <a id="MainCopy_ctl11_Contacts_EmailAddress_0"
             href="mailto:alice@example.test?subject=">alice@example.test</a>
          <div id="MainCopy_ctl11_Contacts_CompanyNamePanel_0">Cancer Center</div>
          <div id="MainCopy_ctl11_Contacts_Addr1Panel3_0">Texas</div>
          <div id="MainCopy_ctl11_Contacts_Addr1Panel4_0">Houston</div>
          <div id="MainCopy_ctl11_Contacts_Addr1Panel5_0">United States</div>
        </div>
        """

        records = asco.parse_asco_member_directory_html(html)

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].source_name, "Alice Smith")
        self.assertEqual(records[0].email, "alice@example.test")
        self.assertEqual(records[0].organizations, ("Cancer Center",))
        self.assertEqual(records[0].city, "Houston")
        self.assertEqual(records[0].subdivision, "Texas")
        self.assertEqual(records[0].country, "United States")
        self.assertEqual(records[0].metadata["user_key"], "abc")

    def test_unique_queries_read_each_author_once(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.xlsx"
            write_workbook(
                path,
                ["first_author", "first_author_country", "first_author_affiliation", "first_author_location"],
                [
                    ["Alice Smith", "United States", "Cancer Center", "Houston, TX, USA"],
                    ["Alice Smith", "United States", "Cancer Center", "Houston, TX, USA"],
                    ["Bob Jones", "France", "Gustave Roussy", "Villejuif, France"],
                ],
            )

            queries, by_key = asco.read_unique_queries(path)

        self.assertEqual([query.name for query in queries], ["Alice Smith", "Bob Jones"])
        self.assertEqual(set(by_key), {matcher.compact_key("Alice Smith"), matcher.compact_key("Bob Jones")})
        self.assertEqual(queries[0].affiliation, "Cancer Center")
        self.assertEqual(queries[0].location, "Houston, TX, USA")
        self.assertEqual(queries[0].subdivision, "TX")

    def test_lookup_cache_round_trip_and_skips_search(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = asco.LookupCache(Path(directory) / "cache.sqlite")
            query = matcher.QueryInvestigator("Alice Smith")
            calls: list[str] = []

            def search(item: matcher.QueryInvestigator) -> str:
                calls.append(item.name)
                return """
                <a id="MainCopy_ctl11_Contacts_DisplayName_0">Alice Smith</a>
                <a id="MainCopy_ctl11_Contacts_EmailAddress_0" href="mailto:alice@example.test?subject=">
                  alice@example.test
                </a>
                """

            first = asco.lookup_queries([query], cache, search, delay=0)
            second = asco.lookup_queries([query], cache, search, delay=0)
            cache.close()

        self.assertEqual(calls, ["Alice Smith"])
        self.assertEqual(first[matcher.compact_key("Alice Smith")][0].email, "alice@example.test")
        self.assertEqual(second[matcher.compact_key("Alice Smith")][0].email, "alice@example.test")

    def test_merge_adds_asco_and_combined_email_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            out_path = directory_path / "out.xlsx"
            write_workbook(
                input_path,
                ["first_author", "first_author_country", "first_author_affiliation", "citeline_email"],
                [["Alice Smith", "United States", "Cancer Center, Houston, TX, USA", "old@example.test"]],
            )
            results = {
                matcher.compact_key("Alice Smith"): [
                    matcher.SourceInvestigator(
                        "Alice Smith",
                        email="alice@example.test",
                        country="United States",
                        subdivision="Texas",
                        city="Houston",
                        organizations=("Cancer Center",),
                        metadata={"profile_url": "https://myconnection.asco.org/profile?UserKey=abc"},
                    )
                ]
            }

            matched = asco.merge_asco_member_results(input_path, out_path, results)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 1)
        self.assertEqual(row[headers.index("asco_member_email")], "alice@example.test")
        self.assertEqual(row[headers.index("asco_member_match_status")], "matched_email")
        self.assertEqual(row[headers.index("asco_member_profile_url")], "https://myconnection.asco.org/profile?UserKey=abc")
        self.assertEqual(row[headers.index("all_email_addresses")], "alice@example.test; old@example.test")

    def test_merge_keeps_title_as_last_visible_column_and_collapses_remainder(self):
        from openpyxl import load_workbook
        from openpyxl.utils import get_column_letter

        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            out_path = directory_path / "out.xlsx"
            write_workbook(
                input_path,
                [
                    "first_author_last_first",
                    "first_author_country",
                    "first_author_affiliation",
                    "author_is_commercial",
                    "drug_name",
                    "drug_type",
                    "drug_use_context",
                    "target_cancer",
                    "abstract_number",
                    "title",
                    "first_author",
                    "citeline_email",
                ],
                [
                    [
                        "Smith, Alice",
                        "United States",
                        "Cancer Center, Houston, TX, USA",
                        False,
                        "drug-a",
                        "agent",
                        "interventional",
                        "cancer",
                        "1",
                        "Study title",
                        "Alice Smith",
                        "old@example.test",
                    ]
                ],
            )
            workbook = load_workbook(input_path)
            sheet = workbook.active
            sheet.column_dimensions.group("K", "L", outline_level=1, hidden=True)
            sheet.column_dimensions["M"].collapsed = True
            sheet.sheet_properties.outlinePr.summaryRight = True
            workbook.save(input_path)
            results = {
                matcher.compact_key("Alice Smith"): [
                    matcher.SourceInvestigator(
                        "Alice Smith",
                        email="alice@example.test",
                        country="United States",
                        subdivision="Texas",
                        city="Houston",
                        organizations=("Cancer Center",),
                    )
                ]
            }

            asco.merge_asco_member_results(input_path, out_path, results)
            workbook = load_workbook(out_path)
            sheet = workbook.active
            headers = [cell.value for cell in sheet[1]]

        self.assertEqual(headers[10], "all_email_addresses")
        self.assertEqual(sheet.cell(row=2, column=11).value, "alice@example.test; old@example.test")
        title_column = headers.index("title") + 1
        for index in range(1, title_column + 1):
            column = sheet.column_dimensions[get_column_letter(index)]
            self.assertFalse(column.hidden)
            self.assertEqual(column.outlineLevel, 0)

        diagnostic_start = title_column + 1
        diagnostic_end = len(headers)
        diagnostic_group = sheet.column_dimensions[get_column_letter(diagnostic_start)]
        self.assertEqual(diagnostic_group.min, diagnostic_start)
        self.assertEqual(diagnostic_group.max, diagnostic_end)
        self.assertTrue(diagnostic_group.hidden)
        self.assertEqual(diagnostic_group.outlineLevel, 1)
        self.assertTrue(sheet.column_dimensions[get_column_letter(diagnostic_end + 1)].collapsed)
        self.assertEqual(sheet.row_dimensions[1].height, 15)
        self.assertEqual(sheet.row_dimensions[2].height, 15)

    def test_combined_email_deduplicates_case_insensitively(self):
        self.assertEqual(
            asco.combine_emails("Alice@Example.test", "alice@example.test; bob@example.test"),
            "Alice@Example.test; bob@example.test",
        )

    def test_merge_unresolved_duplicate_keeps_candidates_without_asco_email(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            out_path = directory_path / "out.xlsx"
            write_workbook(
                input_path,
                ["first_author", "first_author_country", "first_author_affiliation", "citeline_email"],
                [["Alice Smith", "United States", "University Cancer Center, USA", "old@example.test"]],
            )
            results = {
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

            matched = asco.merge_asco_member_results(input_path, out_path, results)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 0)
        self.assertEqual(row[headers.index("asco_member_email")], None)
        self.assertEqual(row[headers.index("asco_member_match_status")], "multiple_matches")
        self.assertEqual(row[headers.index("asco_member_candidate_count")], 2)
        self.assertEqual(row[headers.index("all_email_addresses")], "old@example.test")

    def test_merge_missing_citeline_email_still_uses_asco_email(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            out_path = directory_path / "out.xlsx"
            write_workbook(input_path, ["first_author"], [["Alice Smith"]])
            results = {
                matcher.compact_key("Alice Smith"): [
                    matcher.SourceInvestigator("Alice Smith", email="alice@example.test")
                ]
            }

            matched = asco.merge_asco_member_results(input_path, out_path, results)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(matched, 1)
        self.assertEqual(row[headers.index("all_email_addresses")], "alice@example.test")


if __name__ == "__main__":
    unittest.main()
