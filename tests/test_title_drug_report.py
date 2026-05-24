import argparse
import sqlite3
import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import title_drug_report as report


def normalized_records(records):
    return [normalized_record(record) for record in records]


def normalized_record(record):
    value = {
        "url": "",
        "meeting": {},
        "session": {},
        "abstract": {},
        "source_metadata": {},
        **record,
    }
    value["authors"] = [normalized_author(author, index + 1) for index, author in enumerate(value.get("authors", []))]
    return value


def normalized_author(author, order):
    return {
        "name": "",
        "affiliation": "",
        "location": "",
        "city": "",
        "country": "",
        "order": order,
        "role": "",
        **author,
    }


class TitleReportTest(unittest.TestCase):
    def test_drug_matching_is_case_insensitive_boundary_aware_and_canonical(self):
        entries = [
            report.DrugEntry("galunisertib", ("LY2157299",)),
            report.DrugEntry("enzalutamide", ()),
            report.DrugEntry("bevacizumab", ("BEV",)),
        ]
        patterns = report.compile_drug_patterns(entries)

        title = "Can TGF-beta inhibition (LY2157299) enhance response to enzalutamide? BEV-like controls."

        self.assertEqual(report.find_drugs(title, patterns), ["galunisertib", "enzalutamide"])

    def test_compound_drug_match_suppresses_overlapping_component_names(self):
        entries = [
            report.DrugEntry("TRASTUZUMAB DERUXTECAN", ()),
            report.DrugEntry("TRASTUZUMAB", ()),
            report.DrugEntry("DERUXTECAN", ()),
        ]
        patterns = report.compile_drug_patterns(entries)

        self.assertEqual(
            report.find_drugs("Updated results for trastuzumab deruxtecan in breast cancer.", patterns),
            ["TRASTUZUMAB DERUXTECAN"],
        )

    def test_compound_drug_match_keeps_separate_component_mentions(self):
        entries = [
            report.DrugEntry("TRASTUZUMAB DERUXTECAN", ()),
            report.DrugEntry("TRASTUZUMAB", ()),
            report.DrugEntry("DERUXTECAN", ()),
        ]
        patterns = report.compile_drug_patterns(entries)

        self.assertEqual(
            report.find_drugs("Trastuzumab deruxtecan versus trastuzumab maintenance.", patterns),
            ["TRASTUZUMAB DERUXTECAN", "TRASTUZUMAB"],
        )

    def test_other_adc_component_names_are_suppressed_inside_compound(self):
        entries = [
            report.DrugEntry("PUXITATUG SAMROTECAN", ()),
            report.DrugEntry("PUXITATUG", ()),
            report.DrugEntry("SAMROTECAN", ()),
        ]
        patterns = report.compile_drug_patterns(entries)

        self.assertEqual(
            report.find_drugs("Safety of puxitatug samrotecan in biliary tract cancer.", patterns),
            ["PUXITATUG SAMROTECAN"],
        )

    def test_rows_sort_by_numeric_abstract_number_and_split_authors(self):
        records = [
            {
                "schema_version": "meeting_record.v1",
                "source": "test",
                "record_id": "1",
                "abstract_number": "e23012",
                "title": "Oral darolutamide therapy.",
                "authors": [{"name": "First A"}, {"name": "Second B"}, {"name": "Third C"}],
            },
            {
                "schema_version": "meeting_record.v1",
                "source": "test",
                "record_id": "2",
                "abstract_number": "2527",
                "title": "QLF31907 in melanoma.",
                "authors": [{"name": "Only Author"}],
            },
        ]
        args = argparse.Namespace(first_author=None, author=None, drug=None)
        rows = report.build_rows(
            normalized_records(records),
            [report.DrugEntry("darolutamide", ()), report.DrugEntry("QLF31907", ())],
            args,
        )

        self.assertEqual([row["abstract_number"] for row in rows], ["2527", "e23012"])
        self.assertEqual(rows[1]["first_author"], "First A")
        self.assertEqual(rows[1]["other_authors"], "Second B; Third C")
        self.assertEqual(rows[1]["drugs"], "darolutamide")

    def test_build_rows_accepts_normalized_non_asco_record(self):
        records = [
            {
                "schema_version": "meeting_record.v1",
                "source": "esmo",
                "record_id": "ESMO-1",
                "abstract_number": "LBA7",
                "title": "First-in-human study of XYZ-001 in melanoma.",
                "authors": [{"name": "Maria Garcia", "affiliation": "Hospital Clinic, Barcelona, Spain"}],
                "url": "https://example.org/esmo/LBA7",
                "journal_citation": "Ann Oncol test",
            }
        ]
        args = argparse.Namespace(first_author=None, author=None, drug=None)

        rows = report.build_rows(normalized_records(records), [report.DrugEntry("XYZ-001", ())], args)

        self.assertEqual(rows[0]["abstract_number"], "LBA7")
        self.assertEqual(rows[0]["title"], "First-in-human study of XYZ-001 in melanoma.")
        self.assertEqual(rows[0]["first_author"], "Maria Garcia")
        self.assertEqual(rows[0]["drugs"], "XYZ-001")
        self.assertEqual(rows[0]["record_id"], "ESMO-1")
        self.assertEqual(rows[0]["source_url"], "https://example.org/esmo/LBA7")
        self.assertEqual(rows[0]["journal_citation"], "Ann Oncol test")

    def test_filters_apply_to_first_author_any_author_and_drug(self):
        rows = [
            {
                "first_author": "Nicole Metri",
                "_all_authors": ["Nicole Metri", "Russell Szmulewitz"],
                "_drug_names": ["galunisertib", "enzalutamide"],
            },
            {
                "first_author": "Jun Guo",
                "_all_authors": ["Jun Guo", "Lu Si"],
                "_drug_names": ["QLF31907"],
            },
        ]

        self.assertEqual(len(report.filter_rows(rows, first_author="nicole")), 1)
        self.assertEqual(len(report.filter_rows(rows, author="szmulewitz")), 1)
        self.assertEqual(len(report.filter_rows(rows, drug="qlf")), 1)

    def test_load_drugs_from_sqlite_matches_tsv_shape(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "drugs.sqlite"
            with sqlite3.connect(db_path) as connection:
                connection.executescript(
                    """
                    CREATE TABLE drugs (
                        chembl_id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        max_phase TEXT,
                        include_for_matching INTEGER NOT NULL DEFAULT 1,
                        exclusion_reason TEXT
                    );
                    CREATE TABLE drug_aliases (
                        chembl_id TEXT NOT NULL,
                        alias TEXT NOT NULL,
                        alias_key TEXT NOT NULL,
                        syn_type TEXT,
                        include_for_matching INTEGER NOT NULL DEFAULT 1,
                        exclusion_reason TEXT,
                        english_zipf REAL,
                        PRIMARY KEY (chembl_id, alias_key)
                    );
                    INSERT INTO drugs VALUES ('CHEMBL1', 'venetoclax', '4', 1, NULL);
                    INSERT INTO drugs VALUES ('CHEMBL2', 'WARFARIN', '4', 0, 'non-oncology supportive/other');
                    INSERT INTO drug_aliases VALUES ('CHEMBL1', 'ABT-199', 'abt-199', 'RESEARCH_CODE', 1, NULL, NULL);
                    INSERT INTO drug_aliases VALUES ('CHEMBL1', 'Venclexta', 'venclexta', 'TRADE_NAME', 1, NULL, NULL);
                    INSERT INTO drug_aliases VALUES ('CHEMBL1', 'Choice', 'choice', 'TRADE_NAME', 0, 'common English word, zipf=4.72', 4.72);
                    INSERT INTO drug_aliases VALUES ('CHEMBL2', 'NSC-59813', 'nsc-59813', 'RESEARCH_CODE', 1, NULL, NULL);
                    """
                )

            entries = report.load_drugs_from_sqlite(db_path)

        self.assertEqual(entries, [report.DrugEntry("venetoclax", ("ABT-199", "Venclexta"))])

    def test_load_drug_entries_requires_exactly_one_source(self):
        neither = argparse.Namespace(drug_db=None, drugs=None)
        both = argparse.Namespace(drug_db=Path("drugs.sqlite"), drugs=Path("drugs.tsv"))

        with self.assertRaises(ValueError):
            report.load_drug_entries(neither)
        with self.assertRaises(ValueError):
            report.load_drug_entries(both)

    def test_parser_accepts_drug_db_or_drugs(self):
        parser = report.build_parser()

        sqlite_args = parser.parse_args(["--input", "in.jsonl", "--drug-db", "drugs.sqlite", "--out", "out.xlsx"])
        tsv_args = parser.parse_args(["--input", "in.jsonl", "--drugs", "drugs.tsv", "--out", "out.xlsx"])

        self.assertEqual(sqlite_args.drug_db, Path("drugs.sqlite"))
        self.assertEqual(tsv_args.drugs, Path("drugs.tsv"))

    def test_clean_cell_removes_excel_illegal_control_characters(self):
        self.assertEqual(report.clean_cell("ALK mutation\x00efpositive"), "ALK mutationefpositive")


if __name__ == "__main__":
    unittest.main()
