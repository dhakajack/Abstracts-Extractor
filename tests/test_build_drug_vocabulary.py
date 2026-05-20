import unittest
import sqlite3
import tempfile
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import build_drug_vocabulary as vocab


class FakeClient:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get_json(self, url, params=None):
        self.calls.append((url, params or {}))
        key = vocab.build_url(url, params)
        if key in self.pages:
            return self.pages[key]
        if url in self.pages:
            return self.pages[url]
        raise AssertionError(f"Unexpected URL: {key}")


class BuildDrugVocabularyTest(unittest.TestCase):
    def test_double_urlencode_for_ols_term_paths(self):
        self.assertEqual(
            vocab.double_urlencode("http://www.ebi.ac.uk/efo/EFO_0000311"),
            "http%253A%252F%252Fwww.ebi.ac.uk%252Fefo%252FEFO_0000311",
        )

    def test_clean_aliases_deduplicates_and_drops_ambiguous_short_aliases(self):
        aliases = vocab.clean_aliases(
            ["Venetoclax", "ABT-199", "abt-199", "BE", "GDC-0199", "  GDC-0199  "],
            canonical_name="venetoclax",
        )

        self.assertEqual([alias.alias for alias in aliases], ["ABT-199", "BE", "GDC-0199"])
        self.assertEqual([alias.alias for alias in aliases if alias.include_for_matching], ["ABT-199", "GDC-0199"])
        self.assertEqual([alias.exclusion_reason for alias in aliases if alias.alias == "BE"], ["short alias without digits"])

    def test_common_word_alias_is_stored_but_excluded_from_matching(self):
        aliases = vocab.clean_aliases(
            [
                vocab.AliasRecord(alias="Choice", syn_type="TRADE_NAME"),
                vocab.AliasRecord(alias="NSC-59813", syn_type="RESEARCH_CODE"),
                vocab.AliasRecord(alias="Warfarina", syn_type="INN_SPANISH"),
                vocab.AliasRecord(alias="Warfarine", syn_type="INN_FRENCH"),
            ],
            canonical_name="WARFARIN",
            common_word_zipf_cutoff=3.5,
        )

        self.assertEqual([alias.alias for alias in aliases], ["Choice", "NSC-59813", "Warfarina", "Warfarine"])
        self.assertEqual([alias.alias for alias in aliases if alias.include_for_matching], ["NSC-59813", "Warfarina", "Warfarine"])
        choice = next(alias for alias in aliases if alias.alias == "Choice")
        self.assertIn("common English word", choice.exclusion_reason)
        self.assertIsNotNone(choice.english_zipf)

    def test_drug_like_suffix_alias_remains_included(self):
        aliases = vocab.clean_aliases(
            [vocab.AliasRecord(alias="alectinib", syn_type="TRADE_NAME")],
            canonical_name="example",
            common_word_zipf_cutoff=3.5,
        )

        self.assertEqual([alias.alias for alias in aliases if alias.include_for_matching], ["alectinib"])
        self.assertIsNone(aliases[0].english_zipf)

    def test_other_biology_phrase_alias_is_stored_but_excluded(self):
        aliases = vocab.clean_aliases(
            [
                vocab.AliasRecord(alias="Epidermal growth factor", syn_type="OTHER"),
                vocab.AliasRecord(alias="(-)-paclitaxel", syn_type="OTHER"),
            ],
            canonical_name="NEPIDERMIN",
            common_word_zipf_cutoff=3.5,
        )

        self.assertEqual([alias.alias for alias in aliases], ["(-)-paclitaxel", "Epidermal growth factor"])
        self.assertEqual([alias.alias for alias in aliases if alias.include_for_matching], ["(-)-paclitaxel"])
        egf = next(alias for alias in aliases if alias.alias == "Epidermal growth factor")
        self.assertEqual(egf.exclusion_reason, "biology phrase alias")

    def test_biology_target_aliases_are_stored_but_excluded(self):
        aliases = vocab.clean_aliases(
            [
                vocab.AliasRecord(alias="Interleukin-2", syn_type="OTHER"),
                vocab.AliasRecord(alias="IL-2a", syn_type="RESEARCH_CODE"),
                vocab.AliasRecord(alias="NY-ESO-1", syn_type="OTHER"),
                vocab.AliasRecord(alias="toll-like receptor 9", syn_type="OTHER"),
                vocab.AliasRecord(alias="toll like receptor 7", syn_type="OTHER"),
                vocab.AliasRecord(alias="tumor-infiltrating lymphocyte", syn_type="OTHER"),
                vocab.AliasRecord(alias="lymphocyte activation gene 3 protein", syn_type="OTHER"),
                vocab.AliasRecord(alias="ALDESLEUKIN", syn_type="INN"),
                vocab.AliasRecord(alias="IL-13-PE38", syn_type="RESEARCH_CODE"),
            ],
            canonical_name="example",
            common_word_zipf_cutoff=3.5,
        )

        included = [alias.alias for alias in aliases if alias.include_for_matching]
        self.assertEqual(included, ["ALDESLEUKIN", "IL-13-PE38"])
        for alias in aliases:
            if alias.alias in {
                "Interleukin-2",
                "IL-2a",
                "NY-ESO-1",
                "toll-like receptor 9",
                "toll like receptor 7",
                "tumor-infiltrating lymphocyte",
                "lymphocyte activation gene 3 protein",
            }:
                self.assertEqual(alias.exclusion_reason, "biology target alias")

    def test_build_row_prefers_pref_name_and_extracts_synonyms(self):
        row = vocab.build_vocabulary_row(
            "CHEMBL3137309",
            {
                "pref_name": "VENETOCLAX",
                "max_phase": 4,
                "molecule_synonyms": [
                    {"molecule_synonym": "ABT-199"},
                    {"synonyms": "Venclexta"},
                    {"molecule_synonym": "VENETOCLAX"},
                    {"molecule_synonym": "BC"},
                ],
            },
            [{"efo_term": "Chronic lymphocytic leukemia"}],
        )

        self.assertIsNotNone(row)
        self.assertEqual(row.name, "VENETOCLAX")
        self.assertEqual(row.matching_aliases, ["ABT-199", "Venclexta"])
        self.assertEqual(row.max_phase, "4")
        self.assertEqual(row.indication_count, 1)

    def test_drug_blocklist_marks_whole_compound_unmatchable(self):
        row = vocab.build_vocabulary_row(
            "CHEMBL1464",
            {
                "pref_name": "WARFARIN",
                "max_phase": 4,
                "molecule_synonyms": [{"molecule_synonym": "NSC-59813", "syn_type": "RESEARCH_CODE"}],
            },
            [{"efo_term": "cancer"}],
            drug_blocklist={"chembl1464": "non-oncology supportive/other; anticoagulant"},
        )

        self.assertIsNotNone(row)
        self.assertFalse(row.include_for_matching)
        self.assertEqual(row.exclusion_reason, "non-oncology supportive/other; anticoagulant")
        self.assertEqual(row.matching_aliases, [])

    def test_drug_blocklist_marks_bortezomib_record_and_aliases_unmatchable(self):
        row = vocab.build_vocabulary_row(
            "CHEMBL5315122",
            {
                "pref_name": "BORTEZOMIB D-MANNITOL",
                "max_phase": 4,
                "molecule_synonyms": [
                    {"molecule_synonym": "Bortezomib", "syn_type": "INN"},
                    {"molecule_synonym": "Velcade", "syn_type": "TRADE_NAME"},
                ],
            },
            [{"efo_term": "multiple myeloma"}],
            drug_blocklist={
                "chembl5315122": "established/non-target outreach drug; manual review",
                "bortezomib": "established/non-target outreach drug; manual review",
                "velcade": "established/non-target outreach drug; manual review",
            },
        )

        self.assertIsNotNone(row)
        self.assertFalse(row.include_for_matching)
        self.assertEqual(row.exclusion_reason, "established/non-target outreach drug; manual review")
        self.assertEqual(row.matching_aliases, [])

    def test_canonical_biology_targets_are_unmatchable(self):
        examples = [
            "PROGRAMMED CELL DEATH 1 LIGAND 1",
            "PROGRAMMED DEATH LIGAND 1",
            "INTERLEUKIN-12 HUMAN RECOMBINANT",
            "IL-16",
            "IL-2a",
            "NY-ESO-1",
            "TOLL-LIKE RECEPTOR 9",
            "TOLL LIKE RECEPTOR 7",
            "TUMOR-INFILTRATING LYMPHOCYTE",
            "TUMOR INFILTRATING LYMPHOCYTE",
            "LYMPHOCYTE ACTIVATION GENE 3 PROTEIN",
        ]

        for name in examples:
            with self.subTest(name=name):
                row = vocab.build_vocabulary_row(
                    "CHEMBL_TARGET",
                    {"pref_name": name, "max_phase": 2, "molecule_synonyms": []},
                    [{"efo_term": "cancer"}],
                )

                self.assertIsNotNone(row)
                self.assertFalse(row.include_for_matching)
                self.assertEqual(row.exclusion_reason, "canonical biology target")
                self.assertEqual(row.matching_aliases, [])

    def test_drug_blocklist_can_match_name_without_chembl_id(self):
        row = vocab.build_vocabulary_row(
            "CHEMBL_FUTURE",
            {"pref_name": "LOW MOLECULAR WEIGHT HEPARIN", "max_phase": 4, "molecule_synonyms": []},
            [{"efo_term": "cancer"}],
            drug_blocklist={"low molecular weight heparin": "non-oncology supportive/other; anticoagulant"},
        )

        self.assertIsNotNone(row)
        self.assertFalse(row.include_for_matching)
        self.assertIn("non-oncology supportive/other", row.exclusion_reason)

    def test_collect_cancer_indications_filters_and_follows_pagination(self):
        first_url = "https://www.ebi.ac.uk/chembl/api/data/drug_indication.json?format=json&limit=1000"
        second_path = "/chembl/api/data/drug_indication.json?format=json&limit=1000&offset=1000"
        second_url = "https://www.ebi.ac.uk/chembl/api/data/drug_indication.json?format=json&limit=1000&offset=1000"
        client = FakeClient(
            {
                first_url: {
                    "drug_indications": [
                        {
                            "molecule_chembl_id": "CHEMBL1",
                            "efo_id": "EFO:0000311",
                            "efo_term": "cancer",
                            "max_phase_for_ind": 4,
                        },
                        {
                            "molecule_chembl_id": "CHEMBL2",
                            "efo_term": "hypertension",
                            "max_phase_for_ind": 4,
                        },
                    ],
                    "page_meta": {"next": second_path},
                },
                second_url: {
                    "drug_indications": [
                        {
                            "molecule_chembl_id": "CHEMBL3",
                            "mesh_heading": "Breast Carcinoma",
                            "max_phase_for_ind": 3,
                        },
                        {
                            "molecule_chembl_id": "CHEMBL4",
                            "mesh_heading": "Lymphoma",
                        },
                    ],
                    "page_meta": {"next": None},
                },
            }
        )

        result = vocab.collect_cancer_indications(
            client,
            cancer_ids={"EFO:0000311", "EFO_0000311"},
            include_all_phases=False,
        )

        self.assertEqual(set(result), {"CHEMBL1", "CHEMBL3"})
        self.assertEqual([vocab.indication_label(item) for item in result["CHEMBL1"]], ["cancer"])
        self.assertEqual([vocab.indication_label(item) for item in result["CHEMBL3"]], ["Breast Carcinoma"])

    def test_build_vocabulary_fetches_molecules_and_sorts_rows(self):
        indication_url = "https://www.ebi.ac.uk/chembl/api/data/drug_indication.json?format=json&limit=1000"
        client = FakeClient(
            {
                indication_url: {
                    "drug_indications": [
                        {
                            "molecule_chembl_id": "CHEMBL2",
                            "mesh_heading": "Melanoma",
                            "max_phase_for_ind": 4,
                        },
                        {
                            "molecule_chembl_id": "CHEMBL1",
                            "mesh_heading": "Breast Cancer",
                            "max_phase_for_ind": 4,
                        },
                    ],
                    "page_meta": {"next": None},
                },
                "https://www.ebi.ac.uk/chembl/api/data/molecule/CHEMBL1.json?format=json": {
                    "pref_name": "trastuzumab",
                    "max_phase": 4,
                    "molecule_synonyms": [{"molecule_synonym": "Herceptin"}],
                },
                "https://www.ebi.ac.uk/chembl/api/data/molecule/CHEMBL2.json?format=json": {
                    "pref_name": "dabrafenib",
                    "max_phase": 4,
                    "molecule_synonyms": [{"molecule_synonym": "Tafinlar"}],
                },
            }
        )

        rows = vocab.build_vocabulary(client, use_ols=False)

        self.assertEqual([row.name for row in rows], ["dabrafenib", "trastuzumab"])
        self.assertEqual(rows[1].matching_aliases, ["Herceptin"])

    def test_sqlite_schema_stores_one_to_many_drug_data(self):
        row = vocab.VocabularyRow(
            chembl_id="CHEMBL1",
            name="trastuzumab",
            aliases=[
                vocab.AliasRecord(alias="Herceptin", syn_type="TRADE_NAME"),
                vocab.AliasRecord(alias="Kanjinti", syn_type="TRADE_NAME"),
            ],
            max_phase="4",
            indications=[
                {
                    "efo_id": "EFO:0000305",
                    "efo_term": "breast carcinoma",
                    "mesh_id": "D001943",
                    "mesh_heading": "Breast Neoplasms",
                    "max_phase_for_ind": "4",
                }
            ],
        )
        mechanisms = {
            "CHEMBL1": [
                {
                    "mec_id": "1",
                    "mechanism_of_action": "HER2 antagonist",
                    "action_type": "ANTAGONIST",
                    "target_chembl_id": "CHEMBL1824",
                }
            ]
        }
        targets = {
            "CHEMBL1824": {
                "pref_name": "Receptor protein-tyrosine kinase erbB-2",
                "target_type": "SINGLE PROTEIN",
                "organism": "Homo sapiens",
            }
        }

        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "drugs.sqlite"
            vocab.write_sqlite([row], db_path, mechanisms_by_drug=mechanisms, targets_by_id=targets)
            with sqlite3.connect(db_path) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM drugs").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM drug_aliases").fetchone()[0], 2)
                self.assertEqual(connection.execute("SELECT count(*) FROM drug_indications").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM mechanisms").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM targets").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM drug_targets").fetchone()[0], 1)

    def test_sqlite_stores_blocklisted_drug_but_tsv_omits_it(self):
        rows = [
            vocab.VocabularyRow(
                chembl_id="CHEMBL1464",
                name="WARFARIN",
                aliases=[vocab.AliasRecord(alias="NSC-59813", syn_type="RESEARCH_CODE")],
                max_phase="4",
                indications=[{"efo_term": "cancer"}],
                include_for_matching=False,
                exclusion_reason="non-oncology supportive/other",
            ),
            vocab.VocabularyRow(
                chembl_id="CHEMBL1",
                name="ribociclib",
                aliases=[vocab.AliasRecord(alias="LEE011", syn_type="RESEARCH_CODE")],
                max_phase="4",
                indications=[{"efo_term": "breast cancer"}],
            ),
        ]

        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "drugs.sqlite"
            tsv_path = Path(directory) / "drugs.tsv"
            vocab.write_sqlite(rows, db_path)
            with sqlite3.connect(db_path) as connection:
                stored = connection.execute(
                    "SELECT include_for_matching, exclusion_reason FROM drugs WHERE chembl_id = 'CHEMBL1464'"
                ).fetchone()
            vocab.write_tsv(vocab.load_rows_from_sqlite(db_path), tsv_path)
            tsv_text = tsv_path.read_text(encoding="utf-8")

        self.assertEqual(stored, (0, "non-oncology supportive/other"))
        self.assertNotIn("WARFARIN", tsv_text)
        self.assertIn("ribociclib", tsv_text)

    def test_tsv_export_from_sqlite_preserves_name_and_aliases(self):
        row = vocab.VocabularyRow(
            chembl_id="CHEMBL3137309",
            name="venetoclax",
            aliases=[
                vocab.AliasRecord(alias="ABT-199", syn_type="RESEARCH_CODE"),
                vocab.AliasRecord(alias="Venclexta", syn_type="TRADE_NAME"),
                vocab.AliasRecord(
                    alias="Choice",
                    syn_type="TRADE_NAME",
                    include_for_matching=False,
                    exclusion_reason="common English word, zipf=4.72",
                    english_zipf=4.72,
                ),
            ],
            max_phase="4",
            indications=[{"efo_term": "Chronic lymphocytic leukemia"}],
        )

        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "drugs.sqlite"
            tsv_path = Path(directory) / "drugs.tsv"
            vocab.write_sqlite([row], db_path)
            vocab.write_tsv(vocab.load_rows_from_sqlite(db_path), tsv_path)

            lines = tsv_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0].split("\t")[:2], ["name", "aliases"])
            self.assertIn("venetoclax\tABT-199; Venclexta\t", lines[1])

    def test_sqlite_stores_english_zipf_for_excluded_aliases(self):
        row = vocab.VocabularyRow(
            chembl_id="CHEMBL1464",
            name="WARFARIN",
            aliases=[
                vocab.AliasRecord(
                    alias="Choice",
                    syn_type="TRADE_NAME",
                    include_for_matching=False,
                    exclusion_reason="common English word, zipf=4.72",
                    english_zipf=4.72,
                )
            ],
            max_phase="4",
            indications=[{"efo_term": "cancer"}],
        )

        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "drugs.sqlite"
            vocab.write_sqlite([row], db_path)
            with sqlite3.connect(db_path) as connection:
                result = connection.execute(
                    """
                    SELECT alias, include_for_matching, exclusion_reason, english_zipf
                    FROM drug_aliases
                    WHERE chembl_id = 'CHEMBL1464'
                    """
                ).fetchone()

        self.assertEqual(result[0], "Choice")
        self.assertEqual(result[1], 0)
        self.assertEqual(result[2], "common English word, zipf=4.72")
        self.assertAlmostEqual(result[3], 4.72)


if __name__ == "__main__":
    unittest.main()
