import argparse
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import asco_llm_drug_discovery as llm
import asco_title_report as report


class LlmDrugDiscoveryTest(unittest.TestCase):
    def test_parse_response_subtracts_chembl_matches(self):
        batch = [
            llm.TitleInput(
                presentation_id="p1",
                abstract_number="1073",
                title="Ribociclib plus ABC-123 in breast cancer",
                first_author="First A",
                other_authors="",
                asco_url="",
                journal_citation="",
                chembl_drugs=("RIBOCICLIB",),
            )
        ]
        payload = {
            "titles": [
                {
                    "presentation_id": "p1",
                    "mentions": [
                        {
                            "span_text": "Ribociclib",
                            "normalized_name": "ribociclib",
                            "confidence": "high",
                            "reason": "named therapeutic agent",
                            "is_therapeutic_agent": True,
                        },
                        {
                            "span_text": "ABC-123",
                            "normalized_name": "ABC-123",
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

    def test_biology_receptor_status_can_be_recorded_as_non_therapeutic(self):
        batch = [
            llm.TitleInput(
                presentation_id="p2",
                abstract_number="2",
                title="Therapy in human epidermal growth factor receptor 2-negative breast cancer",
                first_author="First A",
                other_authors="",
                asco_url="",
                journal_citation="",
                chembl_drugs=(),
            )
        ]
        payload = {
            "titles": [
                {
                    "presentation_id": "p2",
                    "mentions": [
                        {
                            "span_text": "human epidermal growth factor receptor 2-negative",
                            "normalized_name": "HER2-negative",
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
                "presentation_id": "p3",
                "abstract_number": "3",
                "title_text": "Study of ABT-199 and XYZ-001",
                "authors": [{"name": "First A"}, {"name": "Second B"}],
            }
        ]
        patterns = report.compile_drug_patterns([report.DrugEntry("venetoclax", ("ABT-199",))])

        titles = llm.build_title_inputs(records, patterns)

        self.assertEqual(titles[0].chembl_drugs, ("venetoclax",))
        self.assertEqual(titles[0].first_author, "First A")
        self.assertEqual(titles[0].other_authors, "Second B")

    def test_sqlite_schema_stores_run_batch_and_mentions(self):
        mention = llm.LlmMention(
            presentation_id="p4",
            span_text="XYZ-001",
            normalized_name="XYZ-001",
            confidence="medium",
            reason="drug-like code",
            is_therapeutic_agent=True,
            chembl_matched=False,
            match_category="llm_only",
            synonyms=("ABC-123",),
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
                stored = connection.execute(
                    "select normalized_name, match_category, synonyms_json from drug_mentions where run_id = ?",
                    (run_id,),
                ).fetchone()

        self.assertEqual(stored, ("XYZ-001", "llm_only", '["ABC-123"]'))

    def test_resume_uses_cache_without_calling_openai(self):
        batch = [
            llm.TitleInput("p5", "5", "Title with ABC-123", "", "", "", "", ()),
        ]
        cached = {"titles": [{"presentation_id": "p5", "mentions": []}]}
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / "cached.json"
            cache_path.write_text(json.dumps(cached), encoding="utf-8")
            args = argparse.Namespace(resume=True, model="gpt-5-mini", delay=0.0)

            loaded = llm.load_or_fetch_batch(batch, args, cache_path)

        self.assertEqual(loaded, cached)

    def test_parenthetical_codes_are_stored_as_synonyms(self):
        batch = [
            llm.TitleInput(
                presentation_id="p6",
                abstract_number="1072",
                title="A phase 1/2 trial of tersolisib (LY4064809/STX-478).",
                first_author="First A",
                other_authors="",
                asco_url="",
                journal_citation="",
                chembl_drugs=(),
            )
        ]
        payload = {
            "titles": [
                {
                    "presentation_id": "p6",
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
                presentation_id="p7",
                abstract_number="4106",
                title="Safety and efficacy of puxitatug samrotecan (Puxi-Sam, AZD8205).",
                first_author="First A",
                other_authors="",
                asco_url="",
                journal_citation="",
                chembl_drugs=(),
            )
        ]
        payload = {
            "titles": [
                {
                    "presentation_id": "p7",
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
                presentation_id="p8",
                abstract_number="1112",
                title="Treated with CDK4/6 inhibitors and CAR T-cell therapy.",
                first_author="First A",
                other_authors="",
                asco_url="",
                journal_citation="",
                chembl_drugs=(),
            )
        ]
        payload = {
            "titles": [
                {
                    "presentation_id": "p8",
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


if __name__ == "__main__":
    unittest.main()
