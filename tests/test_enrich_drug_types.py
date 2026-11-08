import argparse
import json
import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import drug_type_enrichment_core as core
import enrich_drug_types as enrich


def searched_response(url="https://example.test/drug"):
    return {"output": [{"type": "web_search_call",
                         "action": {"sources": [{"url": url, "title": "Drug pipeline"}]}}]}


def high_confidence_payload(url="https://example.test/drug"):
    return {
        "drug_name": "ABC-123",
        "proposed_drug_type": "Bispecific antibody: CD3 x MAGEA-4",
        "confidence": "high",
        "identity_is_unambiguous": True,
        "evidence_supports_description": True,
        "web_search_used": True,
        "reason": "The sponsor explicitly identifies the modality and both targets.",
        "sources": [{"url": url, "title": "Drug pipeline", "source_type": "sponsor"}],
    }


class DrugTypeEnrichmentTest(unittest.TestCase):
    def test_high_confidence_requires_actual_web_source(self):
        accepted = core.classify_result(
            high_confidence_payload(), searched_response(), "gpt-6-luna",
            "2026-01-01T00:00:00+00:00",
        )
        rejected = core.classify_result(
            high_confidence_payload(), {"output": []}, "gpt-6-luna",
            "2026-01-01T00:00:00+00:00",
        )
        self.assertTrue(accepted.should_update)
        self.assertEqual(rejected.status, "unchanged_insufficient_evidence")

    def test_high_confidence_requires_authoritative_matching_source(self):
        payload = high_confidence_payload("https://unverified.test/drug")
        payload["sources"][0]["source_type"] = "other"
        result = core.classify_result(
            payload, searched_response("https://unverified.test/drug"), "gpt-6-luna"
        )
        self.assertFalse(result.should_update)
        self.assertEqual(result.status, "unchanged_insufficient_evidence")

    def test_run_updates_only_placeholder_rows_and_adds_audit_columns(self):
        from openpyxl import Workbook, load_workbook

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "input.xlsx"
            output_path = root / "output.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(["drug_name", "drug_type", "title", "target_cancer"])
            sheet.append(["ABC-123", "an investigational agent", "ABC-123 in melanoma", "melanoma"])
            sheet.append(["ABC-123", "an investigational agent", "ABC-123 combinations", "melanoma"])
            sheet.append(["KnownDrug", "a monoclonal antibody", "KnownDrug study", "lymphoma"])
            workbook.save(input_path)

            calls = []

            def researcher(item, model):
                calls.append((item, model))
                return core.classify_result(
                    high_confidence_payload(), searched_response(), model,
                    "2026-01-01T00:00:00+00:00",
                )

            args = argparse.Namespace(
                input=input_path, out=output_path,
                analysis_db=root / "analysis.sqlite", cache_dir=root / "cache",
                model="gpt-6-luna", sheet=None, limit=None, resume=True,
                delay=0.0, max_contexts_per_drug=20,
            )
            totals = enrich.run(args, researcher)

            self.assertEqual(totals, (1, 1, 0, 0))
            self.assertEqual(len(calls), 1)
            self.assertEqual(len(calls[0][0].contexts), 2)
            output = load_workbook(output_path)
            output_sheet = output.active
            headers = [cell.value for cell in output_sheet[1]]
            drug_type = headers.index("drug_type") + 1
            original = headers.index("drug_type_original") + 1
            status = headers.index("drug_type_enrichment_status") + 1
            self.assertEqual(output_sheet.cell(2, drug_type).value,
                             "Bispecific antibody: CD3 x MAGEA-4")
            self.assertEqual(output_sheet.cell(3, drug_type).value,
                             "Bispecific antibody: CD3 x MAGEA-4")
            self.assertEqual(output_sheet.cell(4, drug_type).value, "a monoclonal antibody")
            self.assertEqual(output_sheet.cell(2, original).value, "an investigational agent")
            self.assertEqual(output_sheet.cell(2, status).value, "updated_high_confidence")
            self.assertIsNone(output_sheet.cell(4, status).value)
            cached = json.loads(next((root / "cache").glob("*.json")).read_text(encoding="utf-8"))
            self.assertTrue(cached["web_search_used"])

    def test_same_input_and_output_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "same.xlsx"
            path.touch()
            args = argparse.Namespace(input=path, out=path)
            with self.assertRaisesRegex(ValueError, "must differ"):
                enrich.run(args)


if __name__ == "__main__":
    unittest.main()
