import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import drug_type_enrichment_core as core


class FakeResponse:
    output_text = json.dumps({
        "drug_name": "ABC-123",
        "proposed_drug_type": "Bispecific antibody: CD3 x MAGEA-4",
        "confidence": "high",
        "identity_is_unambiguous": True,
        "evidence_supports_description": True,
        "web_search_used": True,
        "reason": "Supported by the sponsor pipeline.",
        "sources": [{
            "url": "https://example.test/drug",
            "title": "Drug pipeline",
            "source_type": "sponsor",
        }],
    })

    def model_dump(self, mode="json"):
        return {
            "output": [{
                "type": "web_search_call",
                "action": {"sources": [{
                    "url": "https://example.test/drug",
                    "title": "Drug pipeline",
                }]},
            }]
        }


class DrugTypeEnrichmentApiTest(unittest.TestCase):
    def test_call_requires_web_search_and_structured_output(self):
        captured = {}

        class Responses:
            def create(self, **kwargs):
                captured.update(kwargs)
                return FakeResponse()

        class OpenAI:
            def __init__(self):
                self.responses = Responses()

        fake_openai = types.ModuleType("openai")
        fake_openai.OpenAI = OpenAI
        item = core.DrugResearchInput(
            drug_key="abc123",
            drug_name="ABC-123",
            contexts=({"title": "ABC-123 in melanoma"},),
        )

        with mock.patch.dict(sys.modules, {"openai": fake_openai}):
            result = core.call_openai(item, "gpt-6-luna")

        self.assertTrue(result.should_update)
        self.assertEqual(captured["model"], "gpt-6-luna")
        self.assertEqual(captured["tool_choice"], "required")
        self.assertEqual(captured["tools"][0]["type"], "web_search")
        self.assertEqual(captured["include"], ["web_search_call.action.sources"])
        self.assertTrue(captured["text"]["format"]["strict"])
        self.assertEqual(captured["prompt_cache_options"]["mode"], "explicit")
        breakpoint = captured["input"][1]["content"][0]["prompt_cache_breakpoint"]
        self.assertEqual(breakpoint, {"mode": "explicit"})


if __name__ == "__main__":
    unittest.main()
