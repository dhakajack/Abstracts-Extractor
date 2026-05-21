import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import outlook_mail_merge as merge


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

    workbook = load_workbook(path, read_only=True, data_only=True)
    sheet = workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    return list(rows[0]), rows[1:]


def write_template(path: Path, body: str | None = None) -> None:
    path.write_text(
        body
        or """Subject: Visit us, {{first_author}}
Template-Id: test-template-v1
Reply-To: replies@example.test

<p>Hello {{first_author}}</p>
{{#if abstract_number}}<p>Abstract {{abstract_number}}</p>{{/if}}
<p>{{drug_name}}</p>
""",
        encoding="utf-8",
    )


class FakeOutlookAdapter:
    def __init__(self, fail_send: set[str] | None = None) -> None:
        self.drafts: list[dict[str, str]] = []
        self.sent: list[str] = []
        self.fail_send = fail_send or set()

    def create_draft(self, to: str, subject: str, body_html: str, reply_to: str = "", account: str = "") -> str:
        entry_id = f"entry-{len(self.drafts) + 1}"
        self.drafts.append(
            {
                "entry_id": entry_id,
                "to": to,
                "subject": subject,
                "body_html": body_html,
                "reply_to": reply_to,
                "account": account,
            }
        )
        return entry_id

    def send_draft(self, entry_id: str) -> None:
        if entry_id in self.fail_send:
            raise RuntimeError("send failed")
        self.sent.append(entry_id)


class OutlookMailMergeTest(unittest.TestCase):
    def test_template_renders_subject_body_optional_blocks_and_html_escapes(self):
        template = merge.MailTemplate(
            subject="Hello {{first_author}}",
            template_id="template-1",
            reply_to="reply@example.test",
            body_html="<p>{{first_author}}</p>{{#if abstract_number}}<b>{{abstract_number}}</b>{{/if}}",
        )

        rendered = merge.render_message(
            template,
            {"first_author": "Alice <Smith>", "abstract_number": "1001"},
        )
        blank = merge.render_message(
            template,
            {"first_author": "Alice <Smith>", "abstract_number": ""},
        )

        self.assertEqual(rendered.subject, "Hello Alice <Smith>")
        self.assertIn("Alice &lt;Smith&gt;", rendered.body_html)
        self.assertIn("<b>1001</b>", rendered.body_html)
        self.assertNotIn("<b>", blank.body_html)

    def test_template_missing_column_errors(self):
        template = merge.MailTemplate("Hello {{missing}}", "template-1", "<p>Body</p>")

        with self.assertRaisesRegex(ValueError, "missing"):
            merge.render_message(template, {"first_author": "Alice"})

    def test_draft_creates_outlook_draft_and_tracking_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            out_path = directory_path / "out.xlsx"
            template_path = directory_path / "template.html"
            write_template(template_path)
            write_workbook(
                input_path,
                ["first_author", "abstract_number", "drug_name", "all_email_addresses"],
                [["Alice Smith", "1001", "DrugA", "alice@example.test; old@example.test"]],
            )
            adapter = FakeOutlookAdapter()

            created = merge.draft_messages(
                input_path,
                out_path,
                template_path,
                adapter,
                reply_to="override@example.test",
                account="company@example.test",
            )
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(created, 1)
        self.assertEqual(len(adapter.drafts), 1)
        self.assertEqual(adapter.drafts[0]["to"], "alice@example.test; old@example.test")
        self.assertEqual(adapter.drafts[0]["reply_to"], "override@example.test")
        self.assertEqual(adapter.drafts[0]["account"], "company@example.test")
        self.assertIn("Visit us, Alice Smith", adapter.drafts[0]["subject"])
        self.assertIn("<p>Abstract 1001</p>", adapter.drafts[0]["body_html"])
        self.assertEqual(row[headers.index("email_status")], "draft_created")
        self.assertEqual(row[headers.index("email_sent")], None)
        self.assertEqual(row[headers.index("email_outlook_entry_id")], "entry-1")

    def test_draft_skips_blank_duplicate_and_existing_sent_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            out_path = directory_path / "out.xlsx"
            template_path = directory_path / "template.html"
            write_template(template_path)
            write_workbook(
                input_path,
                ["first_author", "abstract_number", "drug_name", "all_email_addresses", "email_sent"],
                [
                    ["Alice Smith", "1001", "DrugA", "alice@example.test", ""],
                    ["Alice Smith", "1002", "DrugB", "ALICE@example.test", ""],
                    ["Bob Jones", "1003", "DrugC", "", ""],
                    ["Carol Lee", "1004", "DrugD", "carol@example.test", "TRUE"],
                ],
            )
            adapter = FakeOutlookAdapter()

            created = merge.draft_messages(input_path, out_path, template_path, adapter)
            headers, rows = read_workbook(out_path)
            statuses = [row[headers.index("email_status")] for row in rows]

        self.assertEqual(created, 1)
        self.assertEqual(statuses, ["draft_created", "skipped_duplicate_recipient", "skipped_no_email", "skipped_already_sent"])

    def test_manual_address_correction_after_clearing_tracking_is_eligible(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            out_path = directory_path / "out.xlsx"
            template_path = directory_path / "template.html"
            write_template(template_path)
            write_workbook(
                input_path,
                [
                    "first_author",
                    "abstract_number",
                    "drug_name",
                    "all_email_addresses",
                    "email_sent",
                    "email_status",
                    "email_sent_at",
                    "email_outlook_entry_id",
                ],
                [["Alice Smith", "1001", "DrugA", "new@example.test", "", "ready", "", ""]],
            )
            adapter = FakeOutlookAdapter()

            created = merge.draft_messages(input_path, out_path, template_path, adapter)
            headers, rows = read_workbook(out_path)

        self.assertEqual(created, 1)
        self.assertEqual(adapter.drafts[0]["to"], "new@example.test")
        self.assertEqual(rows[0][headers.index("email_status")], "draft_created")

    def test_send_drafts_marks_sent_only_after_send_succeeds_and_records_failures(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            out_path = directory_path / "out.xlsx"
            write_workbook(
                input_path,
                ["first_author", "email_outlook_entry_id", "email_sent"],
                [
                    ["Alice Smith", "entry-1", ""],
                    ["Bob Jones", "entry-2", ""],
                ],
            )
            adapter = FakeOutlookAdapter(fail_send={"entry-2"})

            sent = merge.send_drafts(input_path, out_path, adapter)
            headers, rows = read_workbook(out_path)

        self.assertEqual(sent, 1)
        self.assertEqual(adapter.sent, ["entry-1"])
        self.assertEqual(rows[0][headers.index("email_sent")], "TRUE")
        self.assertEqual(rows[0][headers.index("email_status")], "sent")
        self.assertEqual(rows[1][headers.index("email_sent")], None)
        self.assertEqual(rows[1][headers.index("email_status")], "send_error")
        self.assertIn("send failed", rows[1][headers.index("email_error")])


if __name__ == "__main__":
    unittest.main()
