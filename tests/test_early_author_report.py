import sqlite3
import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import early_author_report as early
import title_drug_report as title_report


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


class EarlyAuthorReportTest(unittest.TestCase):
    def test_report_columns_put_outreach_fields_first_and_preserve_all_columns(self):
        expected_outreach_columns = [
            "last_name",
            "first_author_last_first",
            "paste_into_citeline",
            "first_author_country",
            "first_author_city",
            "first_author_affiliation",
            "first_author_location",
            "author_is_commercial",
            "drug_name",
            "drug_type",
            "drug_use_context",
            "target_cancer",
            "abstract_number",
            "title",
        ]
        expected_all_columns = {
            *expected_outreach_columns,
            "first_author",
            "first_author_country_iso3",
            "first_author_country_source",
            "drug_source",
            "early_development_tier",
            "early_development_reason",
            "chembl_id",
            "chembl_max_phase",
            "llm_synonyms",
            "llm_confidence",
            "llm_reason",
            "record_id",
            "source_url",
            "journal_citation",
            "all_chembl_drugs",
            "all_llm_only_drugs",
        }

        self.assertEqual(early.REPORT_COLUMNS[: len(expected_outreach_columns)], expected_outreach_columns)
        self.assertEqual(set(early.REPORT_COLUMNS), expected_all_columns)
        self.assertEqual(len(early.REPORT_COLUMNS), len(expected_all_columns))

    def test_paste_into_citeline_name_uses_citeline_friendly_initials(self):
        self.assertEqual(early.paste_into_citeline_name("E. Garralda"), "Garralda, E")
        self.assertEqual(early.paste_into_citeline_name("Garralda, E."), "Garralda, E")
        self.assertEqual(early.paste_into_citeline_name("T. A. Yap"), "Yap, T A")
        self.assertEqual(early.paste_into_citeline_name("Timothy Anthony Yap"), "Yap, Timothy A")
        self.assertEqual(early.paste_into_citeline_name("Alice Smith"), "Smith, Alice")
        self.assertEqual(early.paste_into_citeline_name("Eileen M. O'Reilly"), "O'Reilly, Eileen M")
        self.assertEqual(early.paste_into_citeline_name("Ghassan K. Abou-Alfa"), "Abou-Alfa, Ghassan K")
        self.assertEqual(early.paste_into_citeline_name("Roth, Gaël"), "Roth, Gael")
        self.assertEqual(early.paste_into_citeline_name("Michael Möhler"), "Möhler, Michael")
        self.assertEqual(early.paste_into_citeline_name("Möhler, Michael"), "Möhler, Michael")
        self.assertEqual(early.paste_into_citeline_name("Anna Müller"), "Müller, Anna")
        self.assertEqual(early.paste_into_citeline_name("Ünal, Özlem"), "Ünal, Özlem")

    def test_write_xlsx_groups_and_collapses_diagnostic_columns(self):
        row = {column: "" for column in early.REPORT_COLUMNS}
        row.update(
            {
                "last_name": "Author",
                "first_author_last_first": "Author, First",
                "paste_into_citeline": "First Author",
                "first_author_country": "United States",
                "first_author_city": "Boston",
                "first_author_affiliation": "Cancer Center",
                "first_author_location": "Boston, MA",
                "author_is_commercial": False,
                "drug_name": "DrugA",
                "drug_type": "an investigational agent",
                "drug_use_context": "interventional",
                "target_cancer": "NSCLC",
                "abstract_number": "1001",
                "title": "Phase 1 study of DrugA in NSCLC.",
                "first_author": "First Author",
                "llm_reason": "Title explicitly names BCG\x00 therapy.",
            }
        )
        with tempfile.TemporaryDirectory() as directory:
            out_path = Path(directory) / "early.xlsx"
            early.write_xlsx([row], out_path)

            from openpyxl import load_workbook

            sheet = load_workbook(out_path).active

        headers = [cell.value for cell in sheet[1]]
        self.assertEqual(headers, early.REPORT_COLUMNS)
        llm_reason_col = headers.index("llm_reason") + 1
        self.assertEqual(sheet.cell(row=2, column=llm_reason_col).value, "Title explicitly names BCG therapy.")
        from openpyxl.utils import get_column_letter

        for index in range(1, len(early.OUTREACH_COLUMNS) + 1):
            column_letter = get_column_letter(index)
            self.assertFalse(sheet.column_dimensions[column_letter].hidden)
            self.assertEqual(sheet.column_dimensions[column_letter].outlineLevel, 0)
        diagnostic_start = len(early.OUTREACH_COLUMNS) + 1
        diagnostic_group = sheet.column_dimensions[get_column_letter(diagnostic_start)]
        self.assertEqual(diagnostic_group.min, diagnostic_start)
        self.assertEqual(diagnostic_group.max, len(early.REPORT_COLUMNS))
        self.assertTrue(diagnostic_group.hidden)
        self.assertEqual(diagnostic_group.outlineLevel, 1)
        self.assertTrue(sheet.column_dimensions[get_column_letter(len(early.REPORT_COLUMNS) + 1)].collapsed)
        self.assertEqual(sheet.row_dimensions[1].height, 15)
        self.assertEqual(sheet.row_dimensions[2].height, 15)

    def test_phase_tiers(self):
        cases = {
            "0.5": "definite_early_phase",
            "1": "definite_early_phase",
            "1.0": "definite_early_phase",
            "2": "phase_2_or_mixed",
            "2.0": "phase_2_or_mixed",
            "-1": "phase_unknown_candidate",
            "-1.0": "phase_unknown_candidate",
            "": "phase_missing_preclinical",
            None: "phase_missing_preclinical",
        }
        for value, tier in cases.items():
            self.assertEqual(early.early_tier_for_phase(value)[0], tier)

        self.assertIsNone(early.early_tier_for_phase("3"))
        self.assertIsNone(early.early_tier_for_phase("4"))
        self.assertIsNone(early.early_tier_for_phase("4.0"))

    def test_late_phase_title_detection(self):
        excluded = [
            "Phase 3 study of DrugA in lung cancer.",
            "PHASE 3A study of DrugA.",
            "A phase 3b randomized trial.",
            "A phase III study of DrugA.",
            "A phase IIIa study of DrugA.",
            "A phase IIIb study of DrugA.",
            "A phase 2/3 study of DrugA.",
            "A phase 2 / 3 study of DrugA.",
            "A phase 2-3 study of DrugA.",
            "A phase 2\u20133 study of DrugA.",
            "A phase 2 to 3 study of DrugA.",
            "A phase II/III study of DrugA.",
            "A phase II / III study of DrugA.",
            "A phase II-III study of DrugA.",
            "A phase II\u2013III study of DrugA.",
            "A phase II to III study of DrugA.",
        ]
        allowed = [
            "Phase 1 study of DrugA.",
            "Phase 1/2 study of DrugA.",
            "Phase 2 study of DrugA.",
            "Phase 2a study of DrugA.",
            "Phase II study of DrugA.",
            "Study of DrugA after prior phase 2a therapy.",
        ]

        for title in excluded:
            with self.subTest(title=title):
                self.assertTrue(early.is_late_phase_title(title))
        for title in allowed:
            with self.subTest(title=title):
                self.assertFalse(early.is_late_phase_title(title))

    def test_author_last_first_formatting(self):
        self.assertEqual(early.author_last_first("Nicole Metri"), "Metri, Nicole")
        self.assertEqual(early.author_last_first("John Q. Public Jr."), "Public, John Q., Jr.")
        self.assertEqual(early.author_last_first("Madonna"), "Madonna")
        self.assertEqual(early.author_last_first("Garcia, Maria"), "Garcia, Maria")

    def test_last_name_from_last_first(self):
        self.assertEqual(early.last_name_from_last_first(early.author_last_first("Nicole Metri")), "Metri")
        self.assertEqual(early.last_name_from_last_first(early.author_last_first("Madonna")), "Madonna")
        self.assertEqual(early.last_name_from_last_first(early.author_last_first("Garcia, Maria")), "Garcia")

    def test_country_inference_from_author_affiliation(self):
        cases = [
            ("TILT Biotherapeutics Ltd., Helsinki, Finland", ("Finland", "FIN", "explicit_country_suffix")),
            ("Nizam's Institute, Hyderabad, Telangana, India", ("India", "IND", "explicit_country_suffix")),
            ("Royal Marsden Hospital, London, United Kingdom", ("United Kingdom", "GBR", "explicit_country_suffix")),
            ("Seoul National University Hospital, Seoul, South Korea", ("South Korea", "KOR", "manual_alias")),
            ("Erzurum, Turkiye", ("Türkiye", "TUR", "manual_alias")),
            ("Allegheny Health Network, Pittsburgh, PA", ("United States", "USA", "us_subdivision_suffix")),
            ("Cancer Center, San Juan, PR", ("United States", "USA", "us_subdivision_suffix")),
            ("Princess Margaret Cancer Centre, Toronto, ON, Canada", ("Canada", "CAN", "explicit_country_suffix")),
            ("Research Center, Yellowknife, NT", ("Canada", "CAN", "canada_subdivision_suffix")),
            ("School of Pharmacy, The Chinese University of Hong Kong, Hong Kong, N/A, Hong Kong", ("Hong Kong", "HKG", "manual_alias")),
            ("", ("", "", "unresolved")),
            ("Cancer Center", ("", "", "unresolved")),
        ]

        for affiliation, expected in cases:
            self.assertEqual(early.infer_country(affiliation), expected)

    def test_author_country_inference_prefers_structured_location(self):
        author = {"affiliation": "", "location": "Erzurum, Turkiye", "country": "Turkiye"}

        self.assertEqual(early.infer_author_country(author), ("Türkiye", "TUR", "author_country_manual_alias"))

    def test_author_country_inference_uses_asco_derived_location_and_preserves_affiliation(self):
        author = {
            "affiliation": "Memorial Sloan Kettering Cancer Center, New York, NY",
            "location": "New York, NY",
            "country": "United States",
        }

        self.assertEqual(
            early.infer_author_country(author),
            ("United States", "USA", "author_country_explicit_country_suffix"),
        )

    def test_latest_run_id_and_llm_only_loading(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "llm.sqlite"
            with sqlite3.connect(db_path) as connection:
                connection.executescript(
                    """
                    CREATE TABLE llm_runs (
                        run_id INTEGER PRIMARY KEY,
                        created_at TEXT,
                        model TEXT,
                        prompt_version TEXT,
                        input_path TEXT,
                        drug_db_path TEXT,
                        batch_size INTEGER
                    );
                    CREATE TABLE drug_mentions (
                        run_id INTEGER,
                        record_id TEXT,
                        span_text TEXT,
                        normalized_name TEXT,
                        confidence TEXT,
                        reason TEXT,
                        is_therapeutic_agent INTEGER,
                        chembl_matched INTEGER,
                        match_category TEXT,
                        synonyms_json TEXT
                    );
                    INSERT INTO llm_runs VALUES (1, '', '', '', '', '', 20);
                    INSERT INTO llm_runs VALUES (2, '', '', '', '', '', 20);
                    INSERT INTO drug_mentions VALUES (1, 'p1', 'OLD', 'OLD', 'low', 'old', 1, 0, 'llm_only', '[]');
                    INSERT INTO drug_mentions VALUES (2, 'p1', 'ABC-123', 'ABC-123', 'high', 'specific code', 1, 0, 'llm_only', '["ALT-1"]');
                    INSERT INTO drug_mentions VALUES (2, 'p1', 'IL-2', 'IL-2', 'high', 'biology target', 1, 0, 'llm_only', '[]');
                    INSERT INTO drug_mentions VALUES (2, 'p1', 'PD-L1', 'PROGRAMMED CELL DEATH 1 LIGAND 1', 'high', 'biology target', 1, 0, 'llm_only', '[]');
                    INSERT INTO drug_mentions VALUES (2, 'p1', 'LAG-3', 'LYMPHOCYTE ACTIVATION GENE 3 PROTEIN', 'high', 'biology target', 1, 0, 'llm_only', '[]');
                    INSERT INTO drug_mentions VALUES (2, 'p1', 'class', 'PD-1 blockade', 'high', 'not included', 0, 0, 'llm_only', '[]');
                    INSERT INTO drug_mentions VALUES (2, 'p1', 'drug', 'Known', 'high', 'not included', 1, 1, 'chembl_matched', '[]');
                    """
                )

            self.assertEqual(early.latest_run_id(db_path), 2)
            mentions = early.load_llm_only_mentions(db_path, blocked_drug_keys={"unfractionatedheparin"})

        self.assertEqual(len(mentions["p1"]), 1)
        self.assertEqual(mentions["p1"][0].drug_name, "ABC-123")
        self.assertEqual(mentions["p1"][0].synonyms, ("ALT-1",))
        self.assertEqual(mentions["p1"][0].drug_type, "NA")

    def test_llm_only_loading_sanitizes_excel_illegal_text_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "llm.sqlite"
            with sqlite3.connect(db_path) as connection:
                connection.executescript(
                    """
                    CREATE TABLE drug_mentions (
                        run_id INTEGER,
                        record_id TEXT,
                        span_text TEXT,
                        normalized_name TEXT,
                        confidence TEXT,
                        reason TEXT,
                        is_therapeutic_agent INTEGER,
                        chembl_matched INTEGER,
                        match_category TEXT,
                        synonyms_json TEXT
                    );
                    """
                )
                connection.execute(
                    """
                    INSERT INTO drug_mentions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        2,
                        "p\x001",
                        "XYZ-001",
                        "XYZ-001",
                        "hi\x00gh",
                        "Title explicitly names BCG\x00 therapy.",
                        1,
                        0,
                        "llm_only",
                        '["ALT\\u0000XYZ"]',
                    ),
                )

            mentions = early.load_llm_only_mentions(db_path, 2)

        self.assertEqual(list(mentions), ["p1"])
        self.assertEqual(mentions["p1"][0].record_id, "p1")
        self.assertEqual(mentions["p1"][0].confidence, "high")
        self.assertEqual(mentions["p1"][0].reason, "Title explicitly names BCG therapy.")
        self.assertEqual(mentions["p1"][0].synonyms, ("ALTXYZ",))

    def test_llm_context_loaders_read_drug_types_and_target_cancers(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "llm.sqlite"
            with sqlite3.connect(db_path) as connection:
                connection.executescript(
                    """
                    CREATE TABLE llm_runs (
                        run_id INTEGER PRIMARY KEY,
                        created_at TEXT,
                        model TEXT,
                        prompt_version TEXT,
                        input_path TEXT,
                        drug_db_path TEXT,
                        batch_size INTEGER
                    );
                    CREATE TABLE drug_mentions (
                        run_id INTEGER,
                        record_id TEXT,
                        span_text TEXT,
                        normalized_name TEXT,
                        confidence TEXT,
                        reason TEXT,
                        is_therapeutic_agent INTEGER,
                        chembl_matched INTEGER,
                        match_category TEXT,
                        synonyms_json TEXT,
                        drug_type TEXT
                    );
                    CREATE TABLE title_annotations (
                        run_id INTEGER,
                        record_id TEXT,
                        target_cancer TEXT,
                        author_is_commercial INTEGER,
                        drug_use_context TEXT
                    );
                    INSERT INTO llm_runs VALUES (2, '', '', '', '', '', 20);
                    INSERT INTO drug_mentions VALUES (2, 'p1', 'DrugA', 'DrugA', 'high', '', 1, 1, 'chembl_matched', '[]', 'monoclonal antibody');
                    INSERT INTO drug_mentions VALUES (2, 'p1', 'XYZ-001', 'XYZ-001', 'high', '', 1, 0, 'llm_only', '[]', 'VEGFR inhibitor');
                    INSERT INTO title_annotations VALUES (2, 'p1', 'NSCLC', 1, 'interventional');
                    """
                )

            drug_types = early.load_llm_drug_types(db_path, 2)
            target_cancers = early.load_target_cancers(db_path, 2)
            title_annotations = early.load_title_annotation_contexts(db_path, 2)
            mentions = early.load_llm_only_mentions(db_path, 2)

        self.assertEqual(drug_types["p1"]["druga"], "monoclonal antibody")
        self.assertEqual(drug_types["p1"]["xyz001"], "VEGFR inhibitor")
        self.assertEqual(target_cancers["p1"], "NSCLC")
        self.assertEqual(title_annotations["p1"].target_cancer, "NSCLC")
        self.assertTrue(title_annotations["p1"].author_is_commercial)
        self.assertEqual(title_annotations["p1"].drug_use_context, "interventional")
        self.assertEqual(mentions["p1"][0].drug_type, "VEGFR inhibitor")

    def test_build_rows_includes_qualifying_chembl_and_llm_only_drugs(self):
        records = [
            {
                "schema_version": "meeting_record.v1",
                "source": "test",
                "record_id": "p1",
                "abstract_number": "1072",
                "title": "Phase 1 study of DrugA, DrugB, DrugC, DrugD, and XYZ-001.",
                "authors": [{"name": "First Author", "affiliation": "Cancer Center"}],
                "url": "https://example.test/p1",
                "journal_citation": "J Clin Oncol test",
            }
        ]
        drug_entries = [
            title_report.DrugEntry("DrugA", ()),
            title_report.DrugEntry("DrugB", ()),
            title_report.DrugEntry("DrugC", ()),
            title_report.DrugEntry("DrugD", ()),
        ]
        metadata = {
            "druga": early.DrugMetadata("CHEMBL_A", "DrugA", "1.0"),
            "drugb": early.DrugMetadata("CHEMBL_B", "DrugB", "2.0"),
            "drugc": early.DrugMetadata("CHEMBL_C", "DrugC", "3.0"),
            "drugd": early.DrugMetadata("CHEMBL_D", "DrugD", ""),
        }
        llm_mentions = {
            "p1": [
                early.LlmOnlyMention("p1", "XYZ-001", ("ALT-XYZ",), "high", "specific development code"),
                early.LlmOnlyMention("p1", "IL-2", (), "high", "biology target"),
                early.LlmOnlyMention("p1", "LYMPHOCYTE ACTIVATION GENE 3 PROTEIN", (), "high", "biology target"),
                early.LlmOnlyMention("p1", "unfractionated heparin", (), "high", "supportive anticoagulant"),
            ]
        }
        blocked = {"unfractionatedheparin"}

        rows = early.build_rows(normalized_records(records), drug_entries, metadata, llm_mentions, blocked)

        self.assertEqual([row["drug_name"] for row in rows], ["DrugA", "DrugB", "DrugD", "XYZ-001"])
        self.assertEqual([row["early_development_tier"] for row in rows], [
            "definite_early_phase",
            "phase_2_or_mixed",
            "phase_missing_preclinical",
            "not_in_chembl_llm_only",
        ])
        self.assertEqual(rows[-1]["llm_synonyms"], "ALT-XYZ")
        self.assertEqual(rows[-1]["last_name"], "Author")
        self.assertEqual(rows[-1]["first_author_last_first"], "Author, First")
        self.assertEqual(rows[-1]["first_author_country"], "")
        self.assertEqual(rows[-1]["first_author_country_iso3"], "")
        self.assertEqual(rows[-1]["first_author_country_source"], "unresolved")
        self.assertEqual([row["drug_type"] for row in rows], [
            "an investigational agent",
            "an investigational agent",
            "an investigational agent",
            "an investigational agent",
        ])
        self.assertEqual([row["target_cancer"] for row in rows], ["cancer", "cancer", "cancer", "cancer"])
        self.assertEqual([row["author_is_commercial"] for row in rows], [False, False, False, False])
        self.assertEqual([row["drug_use_context"] for row in rows], ["ambiguous", "ambiguous", "ambiguous", "ambiguous"])

    def test_build_rows_accepts_normalized_non_asco_record(self):
        records = [
            {
                "schema_version": "meeting_record.v1",
                "source": "esmo",
                "record_id": "ESMO-1",
                "abstract_number": "LBA7",
                "title": "Phase 1 study of DrugA and XYZ-001 in melanoma.",
                "authors": [
                    {
                        "name": "Maria Garcia",
                        "affiliation": "",
                        "location": "Barcelona, Spain",
                        "city": "Barcelona",
                        "country": "Spain",
                    }
                ],
                "url": "https://example.org/esmo/LBA7",
                "journal_citation": "Ann Oncol test",
            }
        ]
        drug_entries = [title_report.DrugEntry("DrugA", ())]
        metadata = {"druga": early.DrugMetadata("CHEMBL_A", "DrugA", "1.0")}
        llm_mentions = {"ESMO-1": [early.LlmOnlyMention("ESMO-1", "XYZ-001", (), "high", "specific code")]}

        rows = early.build_rows(normalized_records(records), drug_entries, metadata, llm_mentions)

        self.assertEqual([row["drug_name"] for row in rows], ["DrugA", "XYZ-001"])
        self.assertEqual(rows[0]["record_id"], "ESMO-1")
        self.assertEqual(rows[0]["source_url"], "https://example.org/esmo/LBA7")
        self.assertEqual(rows[0]["journal_citation"], "Ann Oncol test")
        self.assertEqual(rows[0]["abstract_number"], "LBA7")
        self.assertEqual(rows[0]["title"], "Phase 1 study of DrugA and XYZ-001 in melanoma.")
        self.assertEqual(rows[0]["first_author"], "Maria Garcia")
        self.assertEqual(rows[0]["first_author_city"], "Barcelona")
        self.assertEqual(rows[0]["first_author_affiliation"], "")
        self.assertEqual(rows[0]["first_author_location"], "Barcelona, Spain")
        self.assertEqual(rows[0]["first_author_country"], "Spain")
        self.assertEqual(rows[0]["first_author_country_iso3"], "ESP")
        self.assertEqual(rows[0]["first_author_country_source"], "author_country_explicit_country_suffix")

    def test_build_rows_preserves_asco_affiliation_and_uses_derived_location(self):
        records = [
            {
                "schema_version": "meeting_record.v1",
                "source": "asco",
                "record_id": "ASCO-1",
                "abstract_number": "1001",
                "title": "Phase 1 study of DrugA.",
                "authors": [
                    {
                        "name": "First Author",
                        "affiliation": "Memorial Sloan Kettering Cancer Center, New York, NY",
                        "location": "New York, NY",
                        "city": "New York",
                        "country": "United States",
                    }
                ],
                "url": "https://asco.example/abstract/ASCO-1",
            }
        ]
        drug_entries = [title_report.DrugEntry("DrugA", ())]
        metadata = {"druga": early.DrugMetadata("CHEMBL_A", "DrugA", "1.0")}

        rows = early.build_rows(normalized_records(records), drug_entries, metadata, {})

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["first_author_city"], "New York")
        self.assertEqual(rows[0]["first_author_affiliation"], "Memorial Sloan Kettering Cancer Center, New York, NY")
        self.assertEqual(rows[0]["first_author_location"], "New York, NY")
        self.assertEqual(rows[0]["first_author_country"], "United States")
        self.assertEqual(rows[0]["first_author_country_iso3"], "USA")
        self.assertEqual(rows[0]["first_author_country_source"], "author_country_explicit_country_suffix")

    def test_display_drug_type_adds_indefinite_article(self):
        cases = {
            "": "an investigational agent",
            None: "an investigational agent",
            "NA": "an investigational agent",
            "monoclonal antibody": "a monoclonal antibody",
            "ADC": "an ADC",
            "VEGFR inhibitor": "a VEGFR inhibitor",
            "alpha-emitter": "an alpha-emitter",
            "α-emitter": "an α-emitter",
            "beta-emitter": "a beta-emitter",
            "β-emitter": "a β-emitter",
            "(ADC)": "an (ADC)",
            "8-aminoquinoline derivative": "an 8-aminoquinoline derivative",
            "2 receptor agonist": "a 2 receptor agonist",
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(early.display_drug_type(value), expected)

    def test_display_target_cancer_normalizes_report_output(self):
        cases = {
            "": "cancer",
            None: "cancer",
            "NA": "cancer",
            "solid tumor": "solid tumors",
            "Solid Tumor": "solid tumors",
            "solid tumors": "solid tumors",
            "advanced solid tumors": "advanced solid tumors",
            "advanced solid tumor": "advanced solid tumor",
            "NSCLC": "NSCLC",
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(early.display_target_cancer(value), expected)

    def test_build_rows_excludes_late_phase_title(self):
        records = [
            {
                "schema_version": "meeting_record.v1",
                "source": "test",
                "record_id": "p3",
                "abstract_number": "3001",
                "title": "Phase II/III study of DrugA and XYZ-001 in breast cancer.",
                "authors": [{"name": "First Author", "affiliation": "Cancer Center"}],
            }
        ]
        drug_entries = [title_report.DrugEntry("DrugA", ())]
        metadata = {"druga": early.DrugMetadata("CHEMBL_A", "DrugA", "1.0")}
        llm_mentions = {
            "p3": [
                early.LlmOnlyMention("p3", "XYZ-001", (), "high", "specific development code"),
            ]
        }

        rows = early.build_rows(normalized_records(records), drug_entries, metadata, llm_mentions)

        self.assertEqual(rows, [])

    def test_build_rows_propagates_llm_drug_type_and_target_cancer(self):
        records = [
            {
                "schema_version": "meeting_record.v1",
                "source": "test",
                "record_id": "p1x",
                "abstract_number": "1072",
                "title": "Phase 1 study of monoclonal antibody DrugA and VEGFR inhibitor XYZ-001 in NSCLC.",
                "authors": [{"name": "First Author", "affiliation": "Cancer Center"}],
            }
        ]
        drug_entries = [title_report.DrugEntry("DrugA", ())]
        metadata = {"druga": early.DrugMetadata("CHEMBL_A", "DrugA", "1.0")}
        llm_mentions = {
            "p1x": [
                early.LlmOnlyMention(
                    "p1x",
                    "XYZ-001",
                    (),
                    "high",
                    "specific development code",
                    drug_type="VEGFR inhibitor",
                )
            ]
        }
        llm_drug_types = {"p1x": {"druga": "monoclonal antibody", "xyz001": "VEGFR inhibitor"}}
        title_annotations = {
            "p1x": early.TitleAnnotationContext(
                target_cancer="NSCLC",
                author_is_commercial=True,
                drug_use_context="interventional",
            )
        }

        rows = early.build_rows(
            normalized_records(records),
            drug_entries,
            metadata,
            llm_mentions,
            llm_drug_types=llm_drug_types,
            title_annotations=title_annotations,
        )

        self.assertEqual([row["drug_name"] for row in rows], ["DrugA", "XYZ-001"])
        self.assertEqual([row["drug_type"] for row in rows], ["a monoclonal antibody", "a VEGFR inhibitor"])
        self.assertEqual([row["target_cancer"] for row in rows], ["NSCLC", "NSCLC"])
        self.assertEqual([row["author_is_commercial"] for row in rows], [True, True])
        self.assertEqual([row["drug_use_context"] for row in rows], ["interventional", "interventional"])

    def test_build_rows_dedupes_equivalent_chembl_drug_entries(self):
        records = [
            {
                "schema_version": "meeting_record.v1",
                "source": "test",
                "record_id": "p4",
                "abstract_number": "4001",
                "title": "Phase 1 study of DrugA and XYZ-001 in solid tumor.",
                "authors": [{"name": "First Author", "affiliation": "Cancer Center"}],
            }
        ]
        drug_entries = [
            title_report.DrugEntry("XYZ-001", ()),
            title_report.DrugEntry("DrugA", ("XYZ-001",)),
            title_report.DrugEntry("DrugB", ()),
        ]
        metadata = {
            "druga": early.DrugMetadata("CHEMBL_A", "DrugA", "1.0"),
            "xyz-001": early.DrugMetadata("CHEMBL_X", "XYZ-001", "1.0"),
            "drugb": early.DrugMetadata("CHEMBL_B", "DrugB", "1.0"),
        }

        rows = early.build_rows(normalized_records(records), drug_entries, metadata, {})

        self.assertEqual([row["drug_name"] for row in rows], ["DrugA"])
        self.assertEqual(rows[0]["all_chembl_drugs"], "DrugA")

    def test_build_rows_keeps_unrelated_chembl_drugs_separate(self):
        records = [
            {
                "schema_version": "meeting_record.v1",
                "source": "test",
                "record_id": "p5",
                "abstract_number": "4002",
                "title": "Phase 1 study of DrugA and DrugB in solid tumor.",
                "authors": [{"name": "First Author", "affiliation": "Cancer Center"}],
            }
        ]
        drug_entries = [title_report.DrugEntry("DrugA", ()), title_report.DrugEntry("DrugB", ())]
        metadata = {
            "druga": early.DrugMetadata("CHEMBL_A", "DrugA", "1.0"),
            "drugb": early.DrugMetadata("CHEMBL_B", "DrugB", "1.0"),
        }

        rows = early.build_rows(normalized_records(records), drug_entries, metadata, {})

        self.assertEqual([row["drug_name"] for row in rows], ["DrugA", "DrugB"])

    def test_build_rows_dedupes_equivalent_llm_only_mentions(self):
        records = [
            {
                "schema_version": "meeting_record.v1",
                "source": "test",
                "record_id": "p6",
                "abstract_number": "4003",
                "title": "Phase 1 study of ABC-123 and XYZ-001 in solid tumor.",
                "authors": [{"name": "First Author", "affiliation": "Cancer Center"}],
            }
        ]
        llm_mentions = {
            "p6": [
                early.LlmOnlyMention("p6", "ABC-123", ("XYZ-001",), "high", "specific development code"),
                early.LlmOnlyMention("p6", "XYZ-001", (), "medium", "alternate name"),
            ]
        }

        rows = early.build_rows(normalized_records(records), [], {}, llm_mentions)

        self.assertEqual([row["drug_name"] for row in rows], ["ABC-123"])
        self.assertEqual(rows[0]["llm_synonyms"], "XYZ-001")

    def test_load_blocked_drug_keys_includes_database_and_tsv_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "drugs.sqlite"
            blocklist_path = Path(directory) / "drug_blocklist.tsv"
            blocklist_path.write_text(
                "chembl_id\tname\tcategory\treason\n"
                "\tUNFRACTIONATED HEPARIN\tnon-oncology supportive/other\tAnticoagulant\n"
                "\tNAB-PACLITAXEL\testablished/non-target outreach drug\tManual review\n"
                "\tBORTEZOMIB\testablished/non-target outreach drug\tManual review\n"
                "\tVELCADE\testablished/non-target outreach drug\tManual review\n"
                "\tBCG\testablished/non-target outreach drug\tManual review\n"
                "\tBACILLUS CALMETTE-GUERIN\testablished/non-target outreach drug\tManual review\n"
                "\tBACILLUS CALMETTE GUERIN\testablished/non-target outreach drug\tManual review\n"
                "\tBACILLE CALMETTE-GUERIN\testablished/non-target outreach drug\tManual review\n"
                "\tBACILLE CALMETTE-GUÉRIN\testablished/non-target outreach drug\tManual review\n",
                encoding="utf-8",
            )
            with sqlite3.connect(db_path) as connection:
                connection.executescript(
                    """
                    CREATE TABLE drugs (
                        chembl_id TEXT PRIMARY KEY,
                        name TEXT,
                        include_for_matching INTEGER
                    );
                    CREATE TABLE drug_aliases (
                        chembl_id TEXT,
                        alias TEXT,
                        include_for_matching INTEGER
                    );
                    INSERT INTO drugs VALUES ('CHEMBL1464', 'WARFARIN', 0);
                    INSERT INTO drug_aliases VALUES ('CHEMBL1464', 'Choice', 1);
                    INSERT INTO drugs VALUES ('CHEMBL1', 'RIBOCICLIB', 1);
                    INSERT INTO drug_aliases VALUES ('CHEMBL1', 'unsafe alias', 0);
                    """
                )

            blocked = early.load_blocked_drug_keys(db_path, blocklist_path)

        self.assertIn("warfarin", blocked)
        self.assertIn("choice", blocked)
        self.assertIn("unsafealias", blocked)
        self.assertIn("unfractionatedheparin", blocked)
        self.assertIn("nabpaclitaxel", blocked)
        self.assertIn("bortezomib", blocked)
        self.assertIn("velcade", blocked)
        self.assertIn("bcg", blocked)
        self.assertIn("bacilluscalmetteguerin", blocked)
        self.assertIn("bacillecalmetteguerin", blocked)

    def test_build_rows_suppresses_component_rows_inside_compound_drug_name(self):
        records = [
            {
                "schema_version": "meeting_record.v1",
                "source": "test",
                "record_id": "p2",
                "abstract_number": "1053",
                "title": "Study of trastuzumab deruxtecan in breast cancer.",
                "authors": [{"name": "First Author", "affiliation": "Cancer Center"}],
            }
        ]
        drug_entries = [
            title_report.DrugEntry("TRASTUZUMAB DERUXTECAN", ()),
            title_report.DrugEntry("TRASTUZUMAB", ()),
            title_report.DrugEntry("DERUXTECAN", ()),
        ]
        metadata = {
            "trastuzumab deruxtecan": early.DrugMetadata("CHEMBL_FULL", "TRASTUZUMAB DERUXTECAN", "2.0"),
            "trastuzumab": early.DrugMetadata("CHEMBL_TARGET", "TRASTUZUMAB", "4.0"),
            "deruxtecan": early.DrugMetadata("CHEMBL_PAYLOAD", "DERUXTECAN", "1.0"),
        }

        rows = early.build_rows(normalized_records(records), drug_entries, metadata, {})

        self.assertEqual([row["drug_name"] for row in rows], ["TRASTUZUMAB DERUXTECAN"])
        self.assertEqual(rows[0]["all_chembl_drugs"], "TRASTUZUMAB DERUXTECAN")


if __name__ == "__main__":
    unittest.main()
