import tempfile
import unittest
from pathlib import Path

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


def read_workbook(path: Path) -> tuple[list[object], list[tuple[object, ...]]]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True)
    sheet = workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    return list(rows[0]), rows[1:]


class CitelineWorkflowTest(unittest.TestCase):
    def test_query_builder_extracts_unique_first_author_names(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "early.xlsx"
            write_workbook(
                path,
                ["first_author", "drug_name"],
                [
                    ["Alice Smith", "DrugA"],
                    ["", "DrugB"],
                    ["Bob Jones", "DrugC"],
                    ["Alice Smith", "DrugD"],
                ],
            )

            names = query.read_early_report_names(path)

        self.assertEqual([item.name for item in names], ["Alice Smith", "Bob Jones"])
        self.assertEqual([item.row_count for item in names], [2, 1])

    def test_query_builder_shortens_middle_names_to_initials_for_citeline(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "early.xlsx"
            write_workbook(
                path,
                ["first_author", "drug_name"],
                [
                    ["Timothy Anthony Yap", "DrugA"],
                    ["Michael Bonner B. Foote", "DrugB"],
                    ["Alice Smith", "DrugC"],
                    ["Timothy A. Yap", "DrugD"],
                ],
            )

            names = query.read_early_report_names(path)

        self.assertEqual([item.name for item in names], ["Timothy A Yap", "Michael B Foote", "Alice Smith"])
        self.assertEqual([item.row_count for item in names], [2, 1, 1])

    def test_query_builder_writes_names_tsv(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "names.tsv"
            query.write_names_tsv([query.SearchName("Alice Smith", 2)], path)

            text = path.read_text(encoding="utf-8")

        self.assertIn("search_name\tearly_report_row_count", text)
        self.assertIn("Alice Smith\t2", text)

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
