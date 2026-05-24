import argparse
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import title_llm_drug_discovery as llm
import title_drug_report as report


class LlmDrugDiscoveryTest(unittest.TestCase):
    def test_parse_response_subtracts_chembl_matches(self):
        batch = [
            llm.TitleInput(
                record_id="p1",
                abstract_number="1073",
                title="Ribociclib plus ABC-123 in breast cancer",
                first_author="First A",
                other_authors="",
                source_url="",
                journal_citation="",
                chembl_drugs=("RIBOCICLIB",),
            )
        ]
        payload = {
            "titles": [
                {
                    "record_id": "p1",
                    "mentions": [
                        {
                            "span_text": "Ribociclib",
                            "normalized_name": "ribociclib",
                            "drug_type": "NA",
                            "confidence": "high",
                            "reason": "named therapeutic agent",
                            "is_therapeutic_agent": True,
                        },
                        {
                            "span_text": "ABC-123",
                            "normalized_name": "ABC-123",
                            "drug_type": "NA",
                            "confidence": "medium",
                            "reason": "drug-like development code",
                            "is_therapeutic_agent": True,
                        },
                    ],
                }
            ]
        }

        mentions = llm.parse_llm_response(payload, batch, {"ribociclib"})

        self.assertEqual([mention.match_category for mention in mentions], ["chembl_matched", "llm_only"])
        self.assertTrue(mentions[0].chembl_matched)
        self.assertFalse(mentions[1].chembl_matched)

    def test_parse_response_accepts_legacy_presentation_id_payload(self):
        batch = [
            llm.TitleInput("p1legacy", "1073", "Ribociclib plus ABC-123 in breast cancer", "", "", "", "", ())
        ]
        payload = {
            "titles": [
                {
                    "presentation_id": "p1legacy",
                    "mentions": [
                        {
                            "span_text": "ABC-123",
                            "normalized_name": "ABC-123",
                            "drug_type": "NA",
                            "confidence": "medium",
                            "reason": "drug-like development code",
                            "is_therapeutic_agent": True,
                        },
                    ],
                }
            ]
        }

        mentions = llm.parse_llm_response(payload, batch, set())

        self.assertEqual(len(mentions), 1)
        self.assertEqual(mentions[0].record_id, "p1legacy")

    def test_parse_response_extracts_drug_types_and_target_cancer(self):
        batch = [
            llm.TitleInput(
                record_id="p1a",
                abstract_number="1",
                title="A phase 1a study of monoclonal antibody tipimab and VEGFR-receptor inhibitor fusumib in NSCLC",
                first_author="First A",
                other_authors="",
                source_url="",
                journal_citation="",
                chembl_drugs=(),
            )
        ]
        payload = {
            "titles": [
                {
                    "record_id": "p1a",
                    "target_cancer": "NSCLC",
                    "author_is_commercial": True,
                    "drug_use_context": "interventional",
                    "mentions": [
                        {
                            "span_text": "tipimab",
                            "normalized_name": "tipimab",
                            "synonyms": [],
                            "drug_type": "monoclonal antibody",
                            "confidence": "high",
                            "reason": "title states monoclonal antibody",
                            "is_therapeutic_agent": True,
                        },
                        {
                            "span_text": "fusumib",
                            "normalized_name": "fusumib",
                            "synonyms": [],
                            "drug_type": "VEGFR-receptor inhibitor",
                            "confidence": "high",
                            "reason": "title states VEGFR-receptor inhibitor",
                            "is_therapeutic_agent": True,
                        },
                    ],
                }
            ]
        }

        mentions = llm.parse_llm_response(payload, batch, set())
        annotations = llm.parse_title_annotations(payload, batch)
        rows = llm.build_rows(batch, mentions, annotations)

        self.assertEqual([mention.drug_type for mention in mentions], ["monoclonal antibody", "VEGFR-receptor inhibitor"])
        self.assertEqual(annotations["p1a"].target_cancer, "NSCLC")
        self.assertTrue(annotations["p1a"].author_is_commercial)
        self.assertEqual(annotations["p1a"].drug_use_context, "interventional")
        self.assertEqual(rows[0]["target_cancer"], "NSCLC")
        self.assertTrue(rows[0]["author_is_commercial"])
        self.assertEqual(rows[0]["drug_use_context"], "interventional")
        self.assertEqual(rows[0]["llm_drug_types"], "tipimab: monoclonal antibody | fusumib: VEGFR-receptor inhibitor")

    def test_suffix_only_type_does_not_infer_drug_type_but_cancer_is_extracted(self):
        batch = [
            llm.TitleInput(
                record_id="p1b",
                abstract_number="1",
                title="Biomarker analysis of tipimab in NSCLC",
                first_author="First A",
                other_authors="",
                source_url="",
                journal_citation="",
                chembl_drugs=(),
            )
        ]
        payload = {
            "titles": [
                {
                    "record_id": "p1b",
                    "target_cancer": "NA",
                    "author_is_commercial": False,
                    "drug_use_context": "other",
                    "mentions": [
                        {
                            "span_text": "tipimab",
                            "normalized_name": "tipimab",
                            "synonyms": [],
                            "drug_type": "NA",
                            "confidence": "high",
                            "reason": "title names the drug but does not state type",
                            "is_therapeutic_agent": True,
                        }
                    ],
                }
            ]
        }

        mentions = llm.parse_llm_response(payload, batch, set())
        annotations = llm.parse_title_annotations(payload, batch)

        self.assertEqual(mentions[0].drug_type, "NA")
        self.assertEqual(annotations["p1b"].target_cancer, "NSCLC")
        self.assertFalse(annotations["p1b"].author_is_commercial)
        self.assertEqual(annotations["p1b"].drug_use_context, "other")

    def test_title_annotation_defaults_and_context_validation(self):
        batch = [
            llm.TitleInput("p1c", "1", "Safety analysis of ABC-123 in lung cancer", "", "", "", "", ()),
            llm.TitleInput("p1d", "2", "Study of XYZ-001", "", "", "", "", ()),
        ]
        payload = {
            "titles": [
                {
                    "record_id": "p1c",
                    "target_cancer": "lung cancer",
                    "author_is_commercial": False,
                    "drug_use_context": "diagnostic",
                    "mentions": [],
                }
            ]
        }

        annotations = llm.parse_title_annotations(payload, batch)

        self.assertEqual(annotations["p1c"].drug_use_context, "ambiguous")
        self.assertFalse(annotations["p1c"].author_is_commercial)
        self.assertEqual(annotations["p1d"].target_cancer, "NA")
        self.assertEqual(annotations["p1d"].drug_use_context, "ambiguous")

    def test_target_cancer_fallback_extracts_explicit_cancer_phrases(self):
        cases = [
            (
                "Neoadjuvant atirmociclib plus letrozole versus letrozole alone in HR+/HER2− breast cancer: Results from FourLight-2.",
                "breast cancer",
            ),
            (
                "Overall survival subgroup analyses for relacorilant plus nab-paclitaxel in patients with platinum-resistant ovarian cancer.",
                "platinum-resistant ovarian cancer",
            ),
            (
                "First-line therapy in EGFR-mutant NSCLC.",
                "EGFR-mutant NSCLC",
            ),
            ("Dose escalation of ABC-123 in advanced solid tumors.", "advanced solid tumors"),
            ("Pharmacokinetic analysis of ABC-123.", "NA"),
        ]

        for title, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(llm.target_cancer_from_title(title), expected)

    def test_biology_receptor_status_can_be_recorded_as_non_therapeutic(self):
        batch = [
            llm.TitleInput(
                record_id="p2",
                abstract_number="2",
                title="Therapy in human epidermal growth factor receptor 2-negative breast cancer",
                first_author="First A",
                other_authors="",
                source_url="",
                journal_citation="",
                chembl_drugs=(),
            )
        ]
        payload = {
            "titles": [
                {
                    "record_id": "p2",
                    "mentions": [
                        {
                            "span_text": "human epidermal growth factor receptor 2-negative",
                            "normalized_name": "HER2-negative",
                            "drug_type": "NA",
                            "confidence": "high",
                            "reason": "receptor status, not a therapeutic agent",
                            "is_therapeutic_agent": False,
                        }
                    ],
                }
            ]
        }

        mentions = llm.parse_llm_response(payload, batch, set())
        rows = llm.build_rows(batch, mentions)

        self.assertEqual(mentions[0].is_therapeutic_agent, False)
        self.assertEqual(rows[0]["llm_only_drug_candidates"], "")

    def test_build_title_inputs_uses_existing_chembl_matcher(self):
        records = [
            {
                "record_id": "p3",
                "abstract_number": "3",
                "title_text": "Study of ABT-199 and XYZ-001",
                "authors": [{"name": "First A", "affiliation": "Example Biotech, Boston, MA"}, {"name": "Second B"}],
            }
        ]
        patterns = report.compile_drug_patterns([report.DrugEntry("venetoclax", ("ABT-199",))])

        titles = llm.build_title_inputs(records, patterns)

        self.assertEqual(titles[0].chembl_drugs, ("venetoclax",))
        self.assertEqual(titles[0].first_author, "First A")
        self.assertEqual(titles[0].first_author_affiliation, "Example Biotech, Boston, MA")
        self.assertEqual(titles[0].other_authors, "Second B")

    def test_build_title_inputs_accepts_normalized_non_asco_record(self):
        records = [
            {
                "schema_version": "meeting_record.v1",
                "source": "esmo",
                "record_id": "ESMO-1",
                "abstract_number": "LBA7",
                "title": "Study of XYZ-001 and ABT-199 in melanoma.",
                "authors": [
                    {"name": "Maria Garcia", "affiliation": "Example Biotech, Madrid, Spain"},
                    {"name": "Second Author"},
                ],
                "url": "https://example.org/esmo/LBA7",
                "journal_citation": "Ann Oncol test",
            }
        ]
        patterns = report.compile_drug_patterns([report.DrugEntry("venetoclax", ("ABT-199",))])

        titles = llm.build_title_inputs(records, patterns)

        self.assertEqual(titles[0].record_id, "ESMO-1")
        self.assertEqual(titles[0].abstract_number, "LBA7")
        self.assertEqual(titles[0].chembl_drugs, ("venetoclax",))
        self.assertEqual(titles[0].first_author, "Maria Garcia")
        self.assertEqual(titles[0].first_author_affiliation, "Example Biotech, Madrid, Spain")
        self.assertEqual(titles[0].other_authors, "Second Author")
        self.assertEqual(titles[0].source_url, "https://example.org/esmo/LBA7")
        self.assertEqual(titles[0].journal_citation, "Ann Oncol test")

    def test_sqlite_schema_stores_run_batch_and_mentions(self):
        mention = llm.LlmMention(
            record_id="p4",
            span_text="XYZ-001",
            normalized_name="XYZ-001",
            confidence="medium",
            reason="drug-like code",
            is_therapeutic_agent=True,
            chembl_matched=False,
            match_category="llm_only",
            synonyms=("ABC-123",),
            drug_type="small molecule inhibitor",
        )
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "analysis.sqlite"
            cache_path = Path(directory) / "cache.json"
            args = argparse.Namespace(
                model="gpt-5-mini",
                input=Path("input.jsonl"),
                drug_db=Path("drugs.sqlite"),
                batch_size=20,
            )
            with sqlite3.connect(db_path) as connection:
                llm.create_schema(connection)
                run_id = llm.start_run(connection, args)
                llm.write_batch_status(connection, run_id, "abc", "gpt-5-mini", "ok", 1, cache_path)
                llm.write_mentions(connection, run_id, [mention])
                llm.write_title_annotations(
                    connection,
                    run_id,
                    [llm.TitleAnnotation("p4", "NSCLC", True, "interventional")],
                )
                stored = connection.execute(
                    "select normalized_name, match_category, synonyms_json, drug_type from drug_mentions where run_id = ?",
                    (run_id,),
                ).fetchone()
                annotation = connection.execute(
                    "select target_cancer, author_is_commercial, drug_use_context from title_annotations where run_id = ? and record_id = 'p4'",
                    (run_id,),
                ).fetchone()
                loaded_annotations = llm.load_title_annotations(connection, run_id)

        self.assertEqual(stored, ("XYZ-001", "llm_only", '["ABC-123"]', "small molecule inhibitor"))
        self.assertEqual(annotation, ("NSCLC", 1, "interventional"))
        self.assertTrue(loaded_annotations["p4"].author_is_commercial)
        self.assertEqual(loaded_annotations["p4"].drug_use_context, "interventional")

    def test_resume_uses_cache_without_calling_openai(self):
        batch = [
            llm.TitleInput("p5", "5", "Title with ABC-123", "", "", "", "", ()),
        ]
        cached = {"titles": [{"record_id": "p5", "mentions": []}]}
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / "cached.json"
            cache_path.write_text(json.dumps(cached), encoding="utf-8")
            args = argparse.Namespace(resume=True, model="gpt-5-mini", delay=0.0)

            loaded = llm.load_or_fetch_batch(batch, args, cache_path)

        self.assertEqual(loaded, cached)

    def test_schema_migrates_existing_drug_mentions(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "analysis.sqlite"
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
                        synonyms_json TEXT NOT NULL DEFAULT '[]',
                        PRIMARY KEY (run_id, record_id, normalized_name, span_text, match_category)
                    );
                    """
                )
                llm.create_schema(connection)
                mention_columns = {row[1] for row in connection.execute("PRAGMA table_info(drug_mentions)")}
                annotation_columns = {row[1] for row in connection.execute("PRAGMA table_info(title_annotations)")}

        self.assertIn("drug_type", mention_columns)
        self.assertIn("target_cancer", annotation_columns)
        self.assertIn("author_is_commercial", annotation_columns)
        self.assertIn("drug_use_context", annotation_columns)

    def test_load_title_annotations_reads_legacy_presentation_id_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "analysis.sqlite"
            with sqlite3.connect(db_path) as connection:
                connection.executescript(
                    """
                    CREATE TABLE title_annotations (
                        run_id INTEGER,
                        presentation_id TEXT,
                        target_cancer TEXT,
                        author_is_commercial INTEGER,
                        drug_use_context TEXT
                    );
                    INSERT INTO title_annotations VALUES (1, 'p-old', 'NSCLC', 1, 'interventional');
                    """
                )
                annotations = llm.load_title_annotations(connection, 1)

        self.assertIn("p-old", annotations)
        self.assertEqual(annotations["p-old"].target_cancer, "NSCLC")
        self.assertTrue(annotations["p-old"].author_is_commercial)

    def test_parenthetical_codes_are_stored_as_synonyms(self):
        batch = [
            llm.TitleInput(
                record_id="p6",
                abstract_number="1072",
                title="A phase 1/2 trial of tersolisib (LY4064809/STX-478).",
                first_author="First A",
                other_authors="",
                source_url="",
                journal_citation="",
                chembl_drugs=(),
            )
        ]
        payload = {
            "titles": [
                {
                    "record_id": "p6",
                    "mentions": [
                        {
                            "span_text": "tersolisib (LY4064809/STX-478)",
                            "normalized_name": "tersolisib",
                            "synonyms": ["LY4064809", "STX-478"],
                            "confidence": "high",
                            "reason": "specific drug followed by code synonyms",
                            "is_therapeutic_agent": True,
                        }
                    ],
                }
            ]
        }

        mentions = llm.parse_llm_response(payload, batch, set())
        rows = llm.build_rows(batch, mentions)

        self.assertEqual(mentions[0].normalized_name, "tersolisib")
        self.assertEqual(mentions[0].synonyms, ("LY4064809", "STX-478"))
        self.assertEqual(rows[0]["llm_only_drug_candidates"], "tersolisib")
        self.assertEqual(rows[0]["llm_drug_synonyms"], "tersolisib: LY4064809; STX-478")

    def test_brand_and_code_synonyms_are_preserved(self):
        batch = [
            llm.TitleInput(
                record_id="p7",
                abstract_number="4106",
                title="Safety and efficacy of puxitatug samrotecan (Puxi-Sam, AZD8205).",
                first_author="First A",
                other_authors="",
                source_url="",
                journal_citation="",
                chembl_drugs=(),
            )
        ]
        payload = {
            "titles": [
                {
                    "record_id": "p7",
                    "mentions": [
                        {
                            "span_text": "puxitatug samrotecan (Puxi-Sam, AZD8205)",
                            "normalized_name": "puxitatug samrotecan",
                            "synonyms": ["Puxi-Sam", "AZD8205"],
                            "confidence": "high",
                            "reason": "specific drug with brand/code alternatives",
                            "is_therapeutic_agent": True,
                        }
                    ],
                }
            ]
        }

        mentions = llm.parse_llm_response(payload, batch, set())

        self.assertEqual(mentions[0].synonyms, ("Puxi-Sam", "AZD8205"))

    def test_trivial_single_drug_abbreviation_is_not_kept_as_synonym(self):
        self.assertEqual(llm.clean_synonyms(["BEV"], "bevacizumab"), ())

    def test_class_and_modality_phrases_are_excluded_after_llm_response(self):
        batch = [
            llm.TitleInput(
                record_id="p8",
                abstract_number="1112",
                title="Treated with CDK4/6 inhibitors and CAR T-cell therapy.",
                first_author="First A",
                other_authors="",
                source_url="",
                journal_citation="",
                chembl_drugs=(),
            )
        ]
        payload = {
            "titles": [
                {
                    "record_id": "p8",
                    "mentions": [
                        {
                            "span_text": "CDK4/6 inhibitors",
                            "normalized_name": "CDK4/6 inhibitors",
                            "synonyms": [],
                            "confidence": "medium",
                            "reason": "class only",
                            "is_therapeutic_agent": True,
                        },
                        {
                            "span_text": "CAR T-cell therapy",
                            "normalized_name": "CAR T-cell therapy",
                            "synonyms": [],
                            "confidence": "medium",
                            "reason": "modality only",
                            "is_therapeutic_agent": True,
                        },
                        {
                            "span_text": "PD-1 blockade",
                            "normalized_name": "PD-1 blockade",
                            "synonyms": [],
                            "confidence": "medium",
                            "reason": "mechanism only",
                            "is_therapeutic_agent": True,
                        },
                        {
                            "span_text": "mFOLFIRINOX",
                            "normalized_name": "mFOLFIRINOX",
                            "synonyms": [],
                            "confidence": "medium",
                            "reason": "regimen acronym",
                            "is_therapeutic_agent": True,
                        },
                    ],
                }
            ]
        }

        mentions = llm.parse_llm_response(payload, batch, set())

        self.assertEqual(mentions, [])

    def test_specific_development_codes_are_not_excluded_as_classes(self):
        self.assertFalse(llm.is_generic_class_or_modality("IO102-IO103"))
        self.assertFalse(llm.is_generic_class_or_modality("GK01"))
        self.assertFalse(llm.is_generic_class_or_modality("RGL-270"))
        self.assertFalse(llm.is_generic_class_or_modality("tolododekin alfa"))
        self.assertFalse(llm.is_generic_class_or_modality("envafolimab"))
        self.assertFalse(llm.is_generic_class_or_modality("puxitatug samrotecan"))

    def test_leading_study_name_before_colon_is_excluded(self):
        batch = [
            llm.TitleInput(
                record_id="p9",
                abstract_number="144",
                title="CAR-144: A phase 1 study of umbolomab in lung cancer.",
                first_author="First A",
                other_authors="",
                source_url="",
                journal_citation="",
                chembl_drugs=(),
            )
        ]
        payload = {
            "titles": [
                {
                    "record_id": "p9",
                    "mentions": [
                        {
                            "span_text": "CAR-144",
                            "normalized_name": "CAR-144",
                            "synonyms": [],
                            "confidence": "medium",
                            "reason": "drug-like code",
                            "is_therapeutic_agent": True,
                        },
                        {
                            "span_text": "umbolomab",
                            "normalized_name": "umbolomab",
                            "synonyms": [],
                            "confidence": "high",
                            "reason": "specific drug name in title",
                            "is_therapeutic_agent": True,
                        },
                    ],
                }
            ]
        }

        mentions = llm.parse_llm_response(payload, batch, set())

        self.assertEqual([mention.normalized_name for mention in mentions], ["umbolomab"])


if __name__ == "__main__":
    unittest.main()
