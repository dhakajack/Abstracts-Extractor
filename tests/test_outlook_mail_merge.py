import tempfile
import unittest
import zipfile
import io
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
    def __init__(self, fail_send: set[str] | None = None, fail_messages: dict[str, str] | None = None) -> None:
        self.drafts: list[dict[str, str]] = []
        self.sent: list[str] = []
        self.fail_send = fail_send or set()
        self.fail_messages = fail_messages or {}

    def create_draft(
        self,
        to: str,
        subject: str,
        body_html: str,
        reply_to: str = "",
        account: str = "",
        inline_images: tuple[merge.InlineImage, ...] = (),
    ) -> str:
        entry_id = f"entry-{len(self.drafts) + 1}"
        self.drafts.append(
            {
                "entry_id": entry_id,
                "to": to,
                "subject": subject,
                "body_html": body_html,
                "reply_to": reply_to,
                "account": account,
                "inline_images": inline_images,
            }
        )
        return entry_id

    def send_draft(self, entry_id: str) -> None:
        if entry_id in self.fail_messages:
            raise RuntimeError(self.fail_messages[entry_id])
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

    def test_preflight_passes_complete_workbook_without_mutating_it(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            template_path = directory_path / "template.html"
            write_template(
                template_path,
                """Subject: Visit us, {{first_author}}
Template-Id: test-template-v1
Reply-To: replies@example.test

{{#if customization}}<p>{{customization}}</p>{{/if}}
<p>{{drug_name}}</p>
""",
            )
            write_workbook(
                input_path,
                [
                    "customization",
                    "first_author",
                    "drug_name",
                    "all_email_addresses",
                    *merge.TRACKING_COLUMNS,
                ],
                [["Nice work", "Alice Smith", "DrugA", "alice@example.test", *[""] * len(merge.TRACKING_COLUMNS)]],
            )
            before = input_path.read_bytes()

            report = merge.preflight_workbook(input_path, template_path)
            after = input_path.read_bytes()

        self.assertEqual(report.errors, ())
        self.assertEqual(report.rows_checked, 1)
        self.assertEqual(report.sendable_rows, 1)
        self.assertEqual(report.rows_with_recipients, 1)
        self.assertEqual(report.reply_to, "replies@example.test")
        self.assertTrue(report.tracking_columns_present)
        self.assertIn("customization", report.referenced_columns)
        self.assertEqual(before, after)

    def test_preflight_report_prints_reply_to(self):
        report = merge.PreflightReport(
            input_path=Path("input.xlsx"),
            sheet_name="Sheet",
            rows_checked=1,
            sendable_rows=1,
            skipped_rows=0,
            already_sent_rows=0,
            template_path=Path("template.html"),
            template_id="template-v1",
            subject="Hello",
            reply_to="replies@example.test",
            referenced_columns=("first_author",),
            recipient_column="all_email_addresses",
            rows_with_recipients=1,
            tracking_columns_present=True,
            missing_tracking_columns=(),
        )
        stream = io.StringIO()

        merge.print_preflight_report(report, stream)

        self.assertIn("reply_to: replies@example.test", stream.getvalue())

    def test_preflight_fails_for_missing_customization_column(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            template_path = directory_path / "template.html"
            write_template(
                template_path,
                """Subject: Visit us, {{first_author}}
Template-Id: test-template-v1

{{#if customization}}<p>{{customization}}</p>{{/if}}
""",
            )
            write_workbook(input_path, ["first_author", "all_email_addresses"], [["Alice Smith", "alice@example.test"]])

            report = merge.preflight_workbook(input_path, template_path)

        self.assertIn("Template references missing workbook column: customization", report.errors)

    def test_preflight_reports_missing_recipient_column(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            template_path = directory_path / "template.html"
            write_template(template_path)
            write_workbook(input_path, ["first_author", "abstract_number", "drug_name"], [["Alice Smith", "1001", "DrugA"]])

            report = merge.preflight_workbook(input_path, template_path)

        self.assertIn("Required recipient column is missing: all_email_addresses", report.errors)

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
            from openpyxl import load_workbook

            sheet = load_workbook(out_path).active
            row_heights = (sheet.row_dimensions[1].height, sheet.row_dimensions[2].height)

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
        self.assertEqual(row_heights, (15, 15))

    def test_draft_embeds_relative_local_image_once(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            out_path = directory_path / "out.xlsx"
            template_path = directory_path / "template.html"
            image_path = directory_path / "CompanyLogo.png"
            image_path.write_bytes(b"fake png")
            write_template(
                template_path,
                """Subject: Image test
Template-Id: image-template-v1

<p>Hello {{first_author}}</p>
<img src="CompanyLogo.png" alt="logo" />
<img src='CompanyLogo.png' />
""",
            )
            write_workbook(input_path, ["first_author", "all_email_addresses"], [["Alice Smith", "alice@example.test"]])
            adapter = FakeOutlookAdapter()

            created = merge.draft_messages(input_path, out_path, template_path, adapter)

        self.assertEqual(created, 1)
        body = adapter.drafts[0]["body_html"]
        self.assertIn('src="cid:CompanyLogo.png"', body)
        self.assertIn("src='cid:CompanyLogo.png'", body)
        self.assertEqual(adapter.drafts[0]["inline_images"], (merge.InlineImage(image_path.resolve(), "CompanyLogo.png"),))

    def test_embed_local_images_leaves_existing_remote_cid_and_data_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            template_path = Path(directory) / "template.html"
            html = """
            <img src="cid:already.png" />
            <img src="https://example.test/logo.png" />
            <img src="data:image/png;base64,abc" />
            """

            rewritten, images = merge.embed_local_images(html, template_path)

        self.assertEqual(rewritten, html)
        self.assertEqual(images, ())

    def test_missing_local_image_records_draft_error(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            out_path = directory_path / "out.xlsx"
            template_path = directory_path / "template.html"
            write_template(
                template_path,
                """Subject: Missing image
Template-Id: image-template-v1

<img src="missing.png" />
""",
            )
            write_workbook(input_path, ["first_author", "all_email_addresses"], [["Alice Smith", "alice@example.test"]])
            adapter = FakeOutlookAdapter()

            created = merge.draft_messages(input_path, out_path, template_path, adapter)
            headers, rows = read_workbook(out_path)
            row = rows[0]

        self.assertEqual(created, 0)
        self.assertEqual(adapter.drafts, [])
        self.assertEqual(row[headers.index("email_status")], "draft_error")
        self.assertIn("Template image not found", row[headers.index("email_error")])

    def test_draft_uses_cached_formula_values_for_template_variables(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            cached_path = directory_path / "cached.xlsx"
            out_path = directory_path / "out.xlsx"
            template_path = directory_path / "template.html"
            write_template(
                template_path,
                """Subject: Hello Dr. {{last_name}}
Template-Id: test-template-v1

<p>Dear Dr. {{last_name}},</p>
""",
            )
            write_workbook(
                input_path,
                ["first_author", "last_name", "all_email_addresses"],
                [["Martin Wermke", '=TEXTBEFORE(A2," ")', "martin@example.test"]],
            )
            with zipfile.ZipFile(input_path, "r") as source, zipfile.ZipFile(cached_path, "w") as target:
                for item in source.infolist():
                    data = source.read(item.filename)
                    if item.filename == "xl/worksheets/sheet1.xml":
                        text = data.decode("utf-8")
                        text = text.replace(
                            '<c r="B2"><f>TEXTBEFORE(A2," ")</f><v /></c>',
                            '<c r="B2" t="str"><f>TEXTBEFORE(A2," ")</f><v>Wermke</v></c>',
                        )
                        data = text.encode("utf-8")
                    target.writestr(item, data)
            adapter = FakeOutlookAdapter()

            created = merge.draft_messages(cached_path, out_path, template_path, adapter)

        self.assertEqual(created, 1)
        self.assertEqual(adapter.drafts[0]["subject"], "Hello Dr. Wermke")
        self.assertIn("Dear Dr. Wermke", adapter.drafts[0]["body_html"])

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

            sent = merge.send_drafts(input_path, out_path, adapter, send_delay=0, send_jitter=0, progress_stream=None)
            headers, rows = read_workbook(out_path)

        self.assertEqual(sent, 1)
        self.assertEqual(adapter.sent, ["entry-1"])
        self.assertEqual(rows[0][headers.index("email_sent")], "TRUE")
        self.assertEqual(rows[0][headers.index("email_status")], "sent")
        self.assertEqual(rows[1][headers.index("email_sent")], None)
        self.assertEqual(rows[1][headers.index("email_status")], "send_error")
        self.assertIn("send failed", rows[1][headers.index("email_error")])

    def test_send_drafts_delays_between_successful_sends(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            out_path = directory_path / "out.xlsx"
            write_workbook(
                input_path,
                ["first_author", "email_to", "email_outlook_entry_id", "email_sent"],
                [
                    ["Alice Smith", "alice@example.test", "entry-1", ""],
                    ["Bob Jones", "bob@example.test", "entry-2", ""],
                ],
            )
            adapter = FakeOutlookAdapter()
            delays: list[float] = []

            result = merge.send_drafts(
                input_path,
                out_path,
                adapter,
                send_delay=10,
                send_jitter=2,
                sleeper=delays.append,
                rng=FakeRandom(1.5),
                progress_stream=None,
            )

        self.assertEqual(result.sent, 2)
        self.assertEqual(adapter.sent, ["entry-1", "entry-2"])
        self.assertEqual(delays, [11.5])

    def test_send_drafts_zero_delay_skips_sleep(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            out_path = directory_path / "out.xlsx"
            write_workbook(
                input_path,
                ["first_author", "email_to", "email_outlook_entry_id", "email_sent"],
                [
                    ["Alice Smith", "alice@example.test", "entry-1", ""],
                    ["Bob Jones", "bob@example.test", "entry-2", ""],
                ],
            )
            adapter = FakeOutlookAdapter()
            delays: list[float] = []

            result = merge.send_drafts(
                input_path,
                out_path,
                adapter,
                send_delay=0,
                send_jitter=0,
                sleeper=delays.append,
                progress_stream=None,
            )

        self.assertEqual(result.sent, 2)
        self.assertEqual(delays, [])

    def test_send_drafts_annotates_inline_response_error_and_retries_unsent_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "input.xlsx"
            first_out_path = directory_path / "first.xlsx"
            second_out_path = directory_path / "second.xlsx"
            write_workbook(
                input_path,
                ["first_author", "email_to", "email_outlook_entry_id", "email_sent"],
                [
                    ["Already Sent", "sent@example.test", "entry-sent", "TRUE"],
                    ["Alice Smith", "alice@example.test", "entry-1", ""],
                    ["Bob Jones", "bob@example.test", "entry-2", ""],
                ],
            )
            adapter = FakeOutlookAdapter(
                fail_messages={
                    "entry-1": "This method can't be used with an inline response mail item.",
                }
            )

            first = merge.send_drafts(input_path, first_out_path, adapter, send_delay=0, send_jitter=0, progress_stream=None)
            headers, rows = read_workbook(first_out_path)
            retry_adapter = FakeOutlookAdapter()
            second = merge.send_drafts(
                first_out_path,
                second_out_path,
                retry_adapter,
                send_delay=0,
                send_jitter=0,
                progress_stream=None,
            )

        self.assertEqual(first.sent, 1)
        self.assertEqual(first.errors, 1)
        self.assertEqual(adapter.sent, ["entry-2"])
        self.assertEqual(rows[1][headers.index("email_status")], "send_error")
        self.assertIn("Outlook inline response state", rows[1][headers.index("email_error")])
        self.assertEqual(second.sent, 1)
        self.assertEqual(retry_adapter.sent, ["entry-1"])

    def test_send_drafts_versions_output_when_input_and_output_are_same_path(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            path = directory_path / "tracking.xlsx"
            write_workbook(
                path,
                ["first_author", "email_to", "email_outlook_entry_id", "email_sent"],
                [["Alice Smith", "alice@example.test", "entry-1", ""]],
            )
            adapter = FakeOutlookAdapter()

            result = merge.send_drafts(path, path, adapter, send_delay=0, send_jitter=0, progress_stream=None)
            headers, rows = read_workbook(result.out_path)
            original_headers, original_rows = read_workbook(path)
            original_exists = path.exists()

        self.assertEqual(result.out_path, directory_path / "tracking_v1.xlsx")
        self.assertTrue(original_exists)
        self.assertEqual(original_rows[0][original_headers.index("email_sent")], None)
        self.assertEqual(rows[0][headers.index("email_sent")], "TRUE")

    def test_send_drafts_increments_existing_versioned_same_path(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            path = directory_path / "tracking_v1.xlsx"
            write_workbook(
                path,
                ["first_author", "email_to", "email_outlook_entry_id", "email_sent"],
                [["Alice Smith", "alice@example.test", "entry-1", ""]],
            )
            adapter = FakeOutlookAdapter()

            result = merge.send_drafts(path, path, adapter, send_delay=0, send_jitter=0, progress_stream=None)

        self.assertEqual(result.out_path, directory_path / "tracking_v2.xlsx")

    def test_send_drafts_skips_existing_increment_target(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            path = directory_path / "tracking.xlsx"
            existing = directory_path / "tracking_v1.xlsx"
            write_workbook(
                path,
                ["first_author", "email_to", "email_outlook_entry_id", "email_sent"],
                [["Alice Smith", "alice@example.test", "entry-1", ""]],
            )
            write_workbook(existing, ["sentinel"], [["do not overwrite"]])
            adapter = FakeOutlookAdapter()

            result = merge.send_drafts(path, path, adapter, send_delay=0, send_jitter=0, progress_stream=None)
            headers, rows = read_workbook(existing)

        self.assertEqual(result.out_path, directory_path / "tracking_v2.xlsx")
        self.assertEqual(headers, ["sentinel"])
        self.assertEqual(rows[0][0], "do not overwrite")

    def test_send_drafts_keeps_different_output_path(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            input_path = directory_path / "tracking.xlsx"
            out_path = directory_path / "tracking_retry.xlsx"
            write_workbook(
                input_path,
                ["first_author", "email_to", "email_outlook_entry_id", "email_sent"],
                [["Alice Smith", "alice@example.test", "entry-1", ""]],
            )
            adapter = FakeOutlookAdapter()

            result = merge.send_drafts(input_path, out_path, adapter, send_delay=0, send_jitter=0, progress_stream=None)

        self.assertEqual(result.out_path, out_path)


class FakeRandom:
    def __init__(self, value: float) -> None:
        self.value = value

    def uniform(self, left: float, right: float) -> float:
        return self.value


if __name__ == "__main__":
    unittest.main()
