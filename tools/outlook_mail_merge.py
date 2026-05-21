#!/usr/bin/env python3
"""Create and send Outlook mail-merge drafts from an enriched ASCO workbook."""

from __future__ import annotations

import argparse
import copy
import html
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Protocol


DEFAULT_EMAIL_COLUMN = "all_email_addresses"
TRACKING_COLUMNS = [
    "email_sent",
    "email_status",
    "email_to",
    "email_reply_to",
    "email_template_id",
    "email_subject",
    "email_draft_created_at",
    "email_sent_at",
    "email_outlook_entry_id",
    "email_error",
]
TRUE_VALUES = {"1", "true", "yes", "y", "sent"}


@dataclass(frozen=True)
class MailTemplate:
    subject: str
    template_id: str
    body_html: str
    reply_to: str = ""


@dataclass(frozen=True)
class RenderedMessage:
    subject: str
    body_html: str
    template_id: str
    reply_to: str


class OutlookAdapter(Protocol):
    def create_draft(
        self,
        to: str,
        subject: str,
        body_html: str,
        reply_to: str = "",
        account: str = "",
    ) -> str:
        ...

    def send_draft(self, entry_id: str) -> None:
        ...


class RealOutlookAdapter:
    def __init__(self) -> None:
        try:
            import win32com.client  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "Outlook automation requires Windows Python with pywin32. "
                "Install it from Windows PowerShell with: python -m pip install pywin32"
            ) from exc
        self.outlook = win32com.client.Dispatch("Outlook.Application")
        self.namespace = self.outlook.Session

    def create_draft(
        self,
        to: str,
        subject: str,
        body_html: str,
        reply_to: str = "",
        account: str = "",
    ) -> str:
        message = self.outlook.CreateItem(0)
        if account:
            send_account = self.find_account(account)
            if send_account is None:
                raise RuntimeError(f"Outlook account not found: {account}")
            message.SendUsingAccount = send_account
        message.To = to
        message.Subject = subject
        message.HTMLBody = body_html
        if reply_to:
            message.ReplyRecipients.Add(reply_to)
        message.Save()
        return str(message.EntryID or "")

    def send_draft(self, entry_id: str) -> None:
        message = self.namespace.GetItemFromID(entry_id)
        message.Send()

    def find_account(self, account_name: str) -> Any:
        wanted = account_name.casefold()
        for account in self.namespace.Accounts:
            display_name = str(getattr(account, "DisplayName", "") or "")
            smtp = str(getattr(account, "SmtpAddress", "") or "")
            if wanted in {display_name.casefold(), smtp.casefold()}:
                return account
        return None


def clean_cell(value: Any) -> str:
    return str(value or "").strip()


def normalized_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", clean_cell(value).casefold())


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_template(path: Path) -> MailTemplate:
    text = path.read_text(encoding="utf-8")
    if "\n\n" in text:
        header_text, body = text.split("\n\n", 1)
    elif "\r\n\r\n" in text:
        header_text, body = text.split("\r\n\r\n", 1)
    else:
        raise ValueError(f"{path} must contain a header block, a blank line, and an HTML body")

    headers: dict[str, str] = {}
    for line in header_text.splitlines():
        if not line.strip():
            continue
        if ":" not in line:
            raise ValueError(f"Invalid template header line: {line}")
        key, value = line.split(":", 1)
        headers[key.strip().casefold()] = value.strip()

    subject = headers.get("subject", "")
    template_id = headers.get("template-id", "")
    if not subject:
        raise ValueError(f"{path} must include a Subject header")
    if not template_id:
        raise ValueError(f"{path} must include a Template-Id header")
    return MailTemplate(
        subject=subject,
        template_id=template_id,
        reply_to=headers.get("reply-to", ""),
        body_html=body,
    )


def render_message(template: MailTemplate, row: dict[str, str], reply_to_override: str = "") -> RenderedMessage:
    subject = render_text(template.subject, row, escape=False)
    body = render_text(template.body_html, row, escape=True)
    return RenderedMessage(
        subject=subject,
        body_html=body,
        template_id=template.template_id,
        reply_to=reply_to_override or template.reply_to,
    )


def render_text(text: str, row: dict[str, str], escape: bool) -> str:
    def conditional(match: re.Match[str]) -> str:
        field = match.group(1).strip()
        inner = match.group(2)
        require_columns([field], row)
        return render_text(inner, row, escape) if clean_cell(row.get(field)) else ""

    rendered = re.sub(r"\{\{#if\s+([^}]+)\}\}(.*?)\{\{/if\}\}", conditional, text, flags=re.DOTALL)

    def placeholder(match: re.Match[str]) -> str:
        field = match.group(1).strip()
        require_columns([field], row)
        value = clean_cell(row.get(field))
        return html.escape(value, quote=True) if escape else value

    return re.sub(r"\{\{\s*([^#/][^}]*)\}\}", placeholder, rendered)


def require_columns(columns: Iterable[str], row: dict[str, str]) -> None:
    missing = [column for column in columns if column not in row]
    if missing:
        raise ValueError(f"Template references missing workbook column(s): {', '.join(missing)}")


def split_emails(value: str) -> list[str]:
    emails: list[str] = []
    seen: set[str] = set()
    for item in re.split(r";|,", clean_cell(value)):
        email_value = item.strip()
        key = normalize_email(email_value)
        if not key or key in seen:
            continue
        seen.add(key)
        emails.append(email_value)
    return emails


def normalize_email(value: str) -> str:
    return clean_cell(value).casefold()


def truthy(value: Any) -> bool:
    return clean_cell(value).casefold() in TRUE_VALUES


def load_workbook_for_update(path: Path) -> tuple[Any, Any, list[str], dict[str, int]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: python -m pip install openpyxl") from exc

    workbook = load_workbook(path)
    sheet = workbook.active
    headers = [clean_cell(cell.value) for cell in sheet[1]]
    columns = {normalized_header(value): index + 1 for index, value in enumerate(headers) if normalized_header(value)}
    return workbook, sheet, headers, columns


def ensure_tracking_columns(sheet: Any, headers: list[str], columns: dict[str, int]) -> dict[str, int]:
    try:
        from openpyxl.styles import Font
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: python -m pip install openpyxl") from exc

    for column in TRACKING_COLUMNS:
        key = normalized_header(column)
        if key in columns:
            continue
        index = sheet.max_column + 1
        cell = sheet.cell(row=1, column=index, value=column)
        cell.font = Font(bold=True)
        columns[key] = index
        headers.append(column)
    return columns


def row_as_dict(sheet: Any, row_number: int, headers: list[str]) -> dict[str, str]:
    return {
        header: clean_cell(sheet.cell(row=row_number, column=index).value)
        for index, header in enumerate(headers, start=1)
        if header
    }


def write_tracking(sheet: Any, row_number: int, columns: dict[str, int], values: dict[str, Any]) -> None:
    for column, value in values.items():
        index = columns[normalized_header(column)]
        cell = sheet.cell(row=row_number, column=index, value=value)
        alignment = copy.copy(cell.alignment)
        alignment.wrap_text = True
        alignment.vertical = "top"
        cell.alignment = alignment


def draft_messages(
    input_path: Path,
    out_path: Path,
    template_path: Path,
    adapter: OutlookAdapter,
    email_column: str = DEFAULT_EMAIL_COLUMN,
    reply_to: str = "",
    account: str = "",
    max_rows: int | None = None,
    force_redraft: bool = False,
) -> int:
    template = parse_template(template_path)
    workbook, sheet, headers, columns = load_workbook_for_update(input_path)
    ensure_tracking_columns(sheet, headers, columns)
    email_key = normalized_header(email_column)
    if email_key not in columns:
        raise ValueError(f"{input_path} must contain an {email_column} column")

    created = 0
    seen_recipients: set[str] = set()
    for row_number in range(2, sheet.max_row + 1):
        row = row_as_dict(sheet, row_number, headers)
        email_values = split_emails(sheet.cell(row=row_number, column=columns[email_key]).value)
        recipient_keys = [normalize_email(value) for value in email_values]
        sent = truthy(sheet.cell(row=row_number, column=columns[normalized_header("email_sent")]).value)
        status = clean_cell(sheet.cell(row=row_number, column=columns[normalized_header("email_status")]).value)
        existing_entry_id = clean_cell(
            sheet.cell(row=row_number, column=columns[normalized_header("email_outlook_entry_id")]).value
        )

        if sent:
            seen_recipients.update(recipient_keys)
            write_tracking(sheet, row_number, columns, {"email_status": status or "skipped_already_sent"})
            continue
        if existing_entry_id and not force_redraft:
            seen_recipients.update(recipient_keys)
            write_tracking(sheet, row_number, columns, {"email_status": status or "draft_exists"})
            continue
        if not email_values:
            write_tracking(sheet, row_number, columns, {"email_status": "skipped_no_email", "email_error": ""})
            continue
        if any(key in seen_recipients for key in recipient_keys):
            write_tracking(
                sheet,
                row_number,
                columns,
                {
                    "email_status": "skipped_duplicate_recipient",
                    "email_to": "; ".join(email_values),
                    "email_error": "",
                },
            )
            continue
        if max_rows is not None and created >= max_rows:
            continue

        rendered = render_message(template, row, reply_to_override=reply_to)
        to = "; ".join(email_values)
        try:
            entry_id = adapter.create_draft(to, rendered.subject, rendered.body_html, rendered.reply_to, account)
            now = utc_now()
            write_tracking(
                sheet,
                row_number,
                columns,
                {
                    "email_sent": "",
                    "email_status": "draft_created",
                    "email_to": to,
                    "email_reply_to": rendered.reply_to,
                    "email_template_id": rendered.template_id,
                    "email_subject": rendered.subject,
                    "email_draft_created_at": now,
                    "email_sent_at": "",
                    "email_outlook_entry_id": entry_id,
                    "email_error": "",
                },
            )
            seen_recipients.update(recipient_keys)
            created += 1
        except Exception as exc:  # pragma: no cover - real Outlook failures are environment-specific.
            write_tracking(
                sheet,
                row_number,
                columns,
                {
                    "email_status": "draft_error",
                    "email_to": to,
                    "email_error": str(exc),
                },
            )

    sheet.auto_filter.ref = sheet.dimensions
    out_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(out_path)
    return created


def send_drafts(
    input_path: Path,
    out_path: Path,
    adapter: OutlookAdapter,
    max_rows: int | None = None,
) -> int:
    workbook, sheet, headers, columns = load_workbook_for_update(input_path)
    ensure_tracking_columns(sheet, headers, columns)
    entry_key = normalized_header("email_outlook_entry_id")
    sent = 0
    for row_number in range(2, sheet.max_row + 1):
        if max_rows is not None and sent >= max_rows:
            break
        if truthy(sheet.cell(row=row_number, column=columns[normalized_header("email_sent")]).value):
            continue
        entry_id = clean_cell(sheet.cell(row=row_number, column=columns[entry_key]).value)
        if not entry_id:
            continue
        try:
            adapter.send_draft(entry_id)
            write_tracking(
                sheet,
                row_number,
                columns,
                {
                    "email_sent": "TRUE",
                    "email_status": "sent",
                    "email_sent_at": utc_now(),
                    "email_error": "",
                },
            )
            sent += 1
        except Exception as exc:  # pragma: no cover - real Outlook failures are environment-specific.
            write_tracking(sheet, row_number, columns, {"email_status": "send_error", "email_error": str(exc)})

    sheet.auto_filter.ref = sheet.dimensions
    out_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(out_path)
    return sent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)

    draft = subparsers.add_parser("draft", help="Create Outlook drafts and update tracking columns")
    draft.add_argument("--input", type=Path, required=True, help="Workbook containing recipient variables")
    draft.add_argument("--out", type=Path, required=True, help="Output workbook with email tracking")
    draft.add_argument("--template", type=Path, required=True, help="Template file with headers and HTML body")
    draft.add_argument("--email-column", default=DEFAULT_EMAIL_COLUMN)
    draft.add_argument("--reply-to", default="", help="Override template Reply-To")
    draft.add_argument("--account", default="", help="Optional Outlook account/shared mailbox display name or SMTP")
    draft.add_argument("--max-rows", type=int, help="Limit drafts for a smoke test")
    draft.add_argument("--force-redraft", action="store_true", help="Create a new draft even when a draft EntryID exists")

    send = subparsers.add_parser("send-drafts", help="Send tracked Outlook drafts and mark rows sent")
    send.add_argument("--input", type=Path, required=True, help="Workbook with draft tracking")
    send.add_argument("--out", type=Path, required=True, help="Output workbook with send tracking")
    send.add_argument("--max-rows", type=int, help="Limit sent drafts for a smoke test")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        adapter = RealOutlookAdapter()
        if args.action == "draft":
            count = draft_messages(
                args.input,
                args.out,
                args.template,
                adapter,
                email_column=args.email_column,
                reply_to=args.reply_to,
                account=args.account,
                max_rows=args.max_rows,
                force_redraft=args.force_redraft,
            )
            print(f"Created {count} Outlook draft(s); wrote {args.out}", file=sys.stderr)
        elif args.action == "send-drafts":
            count = send_drafts(args.input, args.out, adapter, max_rows=args.max_rows)
            print(f"Sent {count} Outlook draft(s); wrote {args.out}", file=sys.stderr)
        else:  # pragma: no cover - argparse prevents this.
            parser.error(f"Unknown action: {args.action}")
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
