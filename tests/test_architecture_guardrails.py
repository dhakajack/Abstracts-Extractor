import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = PROJECT_ROOT / "tools"
SOURCE_METADATA_ALLOWED = {
    "abstractsonline_collect.py",
    "ash_collect.py",
    "asco_collect.py",
    "esmo_collect.py",
    "ena_collect.py",
    "meeting_spreadsheet_export.py",
    "meeting_records.py",
}


class ArchitectureGuardrailsTest(unittest.TestCase):
    def test_source_metadata_is_not_used_by_generic_downstream_tools(self):
        offenders = []
        for path in sorted(TOOLS_DIR.glob("*.py")):
            if path.name in SOURCE_METADATA_ALLOWED:
                continue
            if "source_metadata" in path.read_text(encoding="utf-8"):
                offenders.append(path.name)

        self.assertEqual(
            offenders,
            [],
            "Generic downstream tools must not depend on source_metadata. "
            "Promote reusable concepts into meeting_record.v1 fields or keep source-specific behavior in adapters.",
        )


if __name__ == "__main__":
    unittest.main()
