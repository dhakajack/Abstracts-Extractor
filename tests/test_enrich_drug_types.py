import argparse
import json
import tempfile
import threading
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
                concurrency=1, delay=0.0, max_contexts_per_drug=20,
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

    def test_parallel_run_is_bounded_and_persists_on_main_thread(self):
        from openpyxl import Workbook

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "input.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(["drug_name", "drug_type", "title"])
            for index in range(5):
                sheet.append([f"Drug-{index}", "an investigational agent", f"Drug-{index} study"])
            workbook.save(input_path)

            lock = threading.Lock()
            two_workers_active = threading.Event()
            active = maximum_active = 0
            researcher_threads: list[int] = []

            def researcher(item, model):
                nonlocal active, maximum_active
                if item.drug_name == "Drug-0":
                    return core.classify_result(
                        high_confidence_payload(), searched_response(), model,
                        "2026-01-01T00:00:00+00:00",
                    )
                with lock:
                    researcher_threads.append(threading.get_ident())
                    active += 1
                    maximum_active = max(maximum_active, active)
                    if active == 2:
                        two_workers_active.set()
                self.assertTrue(two_workers_active.wait(timeout=2))
                with lock:
                    active -= 1
                return core.classify_result(
                    high_confidence_payload(), searched_response(), model,
                    "2026-01-01T00:00:00+00:00",
                )

            main_thread = threading.get_ident()
            write_threads: list[int] = []
            original_store = enrich.store_result
            original_write = enrich.write_raw_cache

            def recording_store(*args, **kwargs):
                write_threads.append(threading.get_ident())
                return original_store(*args, **kwargs)

            def recording_write(*args, **kwargs):
                write_threads.append(threading.get_ident())
                return original_write(*args, **kwargs)

            args = argparse.Namespace(
                input=input_path, out=root / "output.xlsx",
                analysis_db=root / "analysis.sqlite", cache_dir=root / "cache",
                model="gpt-6-luna", sheet=None, limit=None, resume=False,
                concurrency=2, delay=0.0, max_contexts_per_drug=20,
            )
            from unittest import mock
            with mock.patch.object(enrich, "store_result", side_effect=recording_store), \
                    mock.patch.object(enrich, "write_raw_cache", side_effect=recording_write):
                totals = enrich.run(args, researcher)

            self.assertEqual(totals, (5, 5, 0, 0))
            self.assertEqual(maximum_active, 2)
            self.assertTrue(all(thread_id != main_thread for thread_id in researcher_threads))
            self.assertTrue(write_threads)
            self.assertTrue(all(thread_id == main_thread for thread_id in write_threads))

    def test_parser_defaults_to_serial_concurrency(self):
        parser = enrich.build_parser()
        args = parser.parse_args(["--input", "in.xlsx", "--out", "out.xlsx"])
        self.assertEqual(args.concurrency, 1)


if __name__ == "__main__":
    unittest.main()
