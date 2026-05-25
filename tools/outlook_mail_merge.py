#!/usr/bin/env python3
"""Create and send Outlook mail-merge drafts from an enriched outreach workbook."""

from __future__ import annotations

import argparse
import copy
import html
import random
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Protocol

import excel_formatting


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
CID_PROPERTY = "http://schemas.microsoft.com/mapi/proptag/0x3712001F"
HIDDEN_ATTACHMENT_PROPERTY = "http://schemas.microsoft.com/mapi/proptag/0x7FFE000B"
IMG_SRC_RE = re.compile(r"(<img\b[^>]*?\bsrc\s*=\s*)([\"'])([^\"']+)(\2)", re.IGNORECASE)
PASSTHROUGH_IMAGE_SCHEMES = ("cid:", "http:", "https:", "data:")
DEFAULT_SEND_DELAY_SECONDS = 30.0
DEFAULT_SEND_JITTER_SECONDS = 5.0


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


@dataclass(frozen=True)
class InlineImage:
    path: Path
    content_id: str


@dataclass(frozen=True)
class SendResult:
    sent: int = 0
    errors: int = 0
    out_path: Path | None = None

    def __int__(self) -> int:
        return self.sent

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, int):
            return self.sent == other
        return super().__eq__(other)


@dataclass(frozen=True)
class PreflightReport:
    input_path: Path
    sheet_name: str
    rows_checked: int
    sendable_rows: int
    skipped_rows: int
    already_sent_rows: int
    template_path: Path
    template_id: str
    subject: str
    reply_to: str
    referenced_columns: tuple[str, ...]
    recipient_column: str
    rows_with_recipients: int
    tracking_columns_present: bool
    missing_tracking_columns: tuple[str, ...]
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


class OutlookAdapter(Protocol):
    def create_draft(
        self,
        to: str,
        subject: str,
        body_html: str,
        reply_to: str = "",
        account: str = "",
        inline_images: tuple[InlineImage, ...] = (),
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
        inline_images: tuple[InlineImage, ...] = (),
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
        for image in inline_images:
            attachment = message.Attachments.Add(str(image.path.resolve()))
            accessor = attachment.PropertyAccessor
            accessor.SetProperty(CID_PROPERTY, image.content_id)
            try:
                accessor.SetProperty(HIDDEN_ATTACHMENT_PROPERTY, True)
            except Exception:
                pass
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


def embed_local_images(body_html: str, template_path: Path) -> tuple[str, tuple[InlineImage, ...]]:
    images_by_path: dict[Path, InlineImage] = {}
    used_content_ids: set[str] = set()

    def replace(match: re.Match[str]) -> str:
        prefix, quote, src, suffix = match.groups()
        cleaned_src = html.unescape(src.strip())
        if image_src_is_passthrough(cleaned_src):
            return match.group(0)
        path = resolve_image_path(cleaned_src, template_path)
        if not path.exists():
            raise FileNotFoundError(f"Template image not found: {cleaned_src} resolved to {path}")
        key = path.resolve()
        image = images_by_path.get(key)
        if image is None:
            content_id = unique_content_id(path.name, used_content_ids)
            image = InlineImage(path=key, content_id=content_id)
            images_by_path[key] = image
            used_content_ids.add(content_id)
        return f"{prefix}{quote}cid:{html.escape(image.content_id, quote=True)}{suffix}"

    return IMG_SRC_RE.sub(replace, body_html), tuple(images_by_path.values())


def image_src_is_passthrough(src: str) -> bool:
    lowered = src.casefold()
    return lowered.startswith(PASSTHROUGH_IMAGE_SCHEMES)


def resolve_image_path(src: str, template_path: Path) -> Path:
    path = Path(src)
    if path.is_absolute() or re.match(r"^[A-Za-z]:[\\/]", src):
        return path
    return template_path.parent / path


def unique_content_id(filename: str, used: set[str]) -> str:
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "-", filename).strip("-") or "image"
    candidate = stem
    counter = 2
    while candidate in used:
        candidate = f"{stem}-{counter}"
        counter += 1
    return candidate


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


def template_referenced_columns(template: MailTemplate) -> tuple[str, ...]:
    text = f"{template.subject}\n{template.body_html}"
    fields: set[str] = set()
    for match in re.finditer(r"\{\{#if\s+([^}]+)\}\}", text):
        field = match.group(1).strip()
        if field:
            fields.add(field)
    for match in re.finditer(r"\{\{\s*([^#/][^}]*)\}\}", text):
        field = match.group(1).strip()
        if field:
            fields.add(field)
    return tuple(sorted(fields, key=str.casefold))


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


def load_workbook_for_update(path: Path) -> tuple[Any, Any, Any, list[str], dict[str, int]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: python -m pip install openpyxl") from exc

    workbook = load_workbook(path)
    sheet = workbook.active
    value_workbook = load_workbook(path, read_only=True, data_only=True)
    value_sheet = value_workbook.active
    headers = [clean_cell(cell.value) for cell in sheet[1]]
    columns = {normalized_header(value): index + 1 for index, value in enumerate(headers) if normalized_header(value)}
    return workbook, sheet, value_sheet, headers, columns


def load_workbook_for_read(path: Path) -> tuple[Any, Any, list[str], dict[str, int]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: python -m pip install openpyxl") from exc

    workbook = load_workbook(path, read_only=True, data_only=True)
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


def value_cell(value_sheet: Any, row_number: int, column_number: int) -> str:
    return clean_cell(value_sheet.cell(row=row_number, column=column_number).value)


def write_tracking(sheet: Any, row_number: int, columns: dict[str, int], values: dict[str, Any]) -> None:
    for column, value in values.items():
        index = columns[normalized_header(column)]
        cell = sheet.cell(row=row_number, column=index, value=value)
        alignment = copy.copy(cell.alignment)
        alignment.wrap_text = True
        alignment.vertical = "top"
        cell.alignment = alignment


def preflight_workbook(
    input_path: Path,
    template_path: Path,
    email_column: str = DEFAULT_EMAIL_COLUMN,
) -> PreflightReport:
    template = parse_template(template_path)
    _workbook, sheet, headers, columns = load_workbook_for_read(input_path)
    referenced_columns = template_referenced_columns(template)
    normalized_columns = {normalized_header(header): header for header in headers if header}
    errors: list[str] = []
    warnings: list[str] = []

    for column in referenced_columns:
        if normalized_header(column) not in columns:
            errors.append(f"Template references missing workbook column: {column}")

    email_key = normalized_header(email_column)
    if email_key not in columns:
        errors.append(f"Required recipient column is missing: {email_column}")

    missing_tracking = tuple(column for column in TRACKING_COLUMNS if normalized_header(column) not in columns)
    if missing_tracking:
        warnings.append(
            "Tracking columns are missing and would be added by draft/send commands: "
            + ", ".join(missing_tracking)
        )

    rows_checked = max(0, sheet.max_row - 1)
    rows_with_recipients = 0
    sendable_rows = 0
    already_sent_rows = 0
    draft_exists_rows = 0
    no_email_rows = 0
    duplicate_rows = 0
    seen_recipients: set[str] = set()

    for row_number in range(2, sheet.max_row + 1):
        if email_key in columns:
            email_values = split_emails(value_cell(sheet, row_number, columns[email_key]))
        else:
            email_values = []
        recipient_keys = [normalize_email(value) for value in email_values]
        if email_values:
            rows_with_recipients += 1

        sent = False
        sent_key = normalized_header("email_sent")
        if sent_key in columns:
            sent = truthy(sheet.cell(row=row_number, column=columns[sent_key]).value)
        if sent:
            already_sent_rows += 1
            seen_recipients.update(recipient_keys)
            continue

        entry_id = ""
        entry_key = normalized_header("email_outlook_entry_id")
        if entry_key in columns:
            entry_id = value_cell(sheet, row_number, columns[entry_key])
        if entry_id:
            draft_exists_rows += 1
            seen_recipients.update(recipient_keys)
            continue

        if not email_values:
            no_email_rows += 1
            continue

        if any(key in seen_recipients for key in recipient_keys):
            duplicate_rows += 1
            continue

        seen_recipients.update(recipient_keys)
        sendable_rows += 1

    skipped_rows = rows_checked - sendable_rows
    if no_email_rows:
        warnings.append(f"{no_email_rows} row(s) have no recipient email and would be skipped")
    if duplicate_rows:
        warnings.append(f"{duplicate_rows} row(s) have duplicate recipients and would be skipped")
    if draft_exists_rows:
        warnings.append(f"{draft_exists_rows} row(s) already have draft EntryIDs and would be skipped")
    if already_sent_rows:
        warnings.append(f"{already_sent_rows} row(s) are already marked sent")

    missing_image_errors = template_image_errors(template.body_html, template_path)
    errors.extend(missing_image_errors)

    return PreflightReport(
        input_path=input_path,
        sheet_name=sheet.title,
        rows_checked=rows_checked,
        sendable_rows=sendable_rows,
        skipped_rows=skipped_rows,
        already_sent_rows=already_sent_rows,
        template_path=template_path,
        template_id=template.template_id,
        subject=template.subject,
        reply_to=template.reply_to,
        referenced_columns=referenced_columns,
        recipient_column=normalized_columns.get(email_key, email_column),
        rows_with_recipients=rows_with_recipients,
        tracking_columns_present=not missing_tracking,
        missing_tracking_columns=missing_tracking,
        errors=tuple(errors),
        warnings=tuple(warnings),
    )


def template_image_errors(body_html: str, template_path: Path) -> list[str]:
    errors: list[str] = []
    for match in IMG_SRC_RE.finditer(body_html):
        cleaned_src = html.unescape(match.group(3).strip())
        if image_src_is_passthrough(cleaned_src):
            continue
        path = resolve_image_path(cleaned_src, template_path)
        if not path.exists():
            errors.append(f"Template image not found: {cleaned_src} resolved to {path}")
    return errors


def print_preflight_report(report: PreflightReport, stream: Any = sys.stdout) -> None:
    status = "FAIL" if report.errors else "PASS"
    print(f"Template/workbook preflight: {status}", file=stream)
    print("", file=stream)
    print("Workbook:", file=stream)
    print(f"  input: {report.input_path}", file=stream)
    print(f"  sheet: {report.sheet_name}", file=stream)
    print(f"  rows checked: {report.rows_checked}", file=stream)
    print(f"  sendable rows: {report.sendable_rows}", file=stream)
    print(f"  skipped rows: {report.skipped_rows}", file=stream)
    print("", file=stream)
    print("Template:", file=stream)
    print(f"  file: {report.template_path}", file=stream)
    print(f"  template_id: {report.template_id}", file=stream)
    print(f"  subject: {report.subject}", file=stream)
    print(f"  reply_to: {report.reply_to or '(none)'}", file=stream)
    referenced = ", ".join(report.referenced_columns) if report.referenced_columns else "(none)"
    print(f"  referenced columns: {referenced}", file=stream)
    print("", file=stream)
    print("Email:", file=stream)
    print(f"  recipient column: {report.recipient_column}", file=stream)
    print(f"  rows with recipients: {report.rows_with_recipients}", file=stream)
    print(f"  rows already sent: {report.already_sent_rows}", file=stream)
    print("", file=stream)
    print("Tracking:", file=stream)
    tracking_status = "yes" if report.tracking_columns_present else "no"
    print(f"  tracking columns present: {tracking_status}", file=stream)
    if report.missing_tracking_columns:
        print(f"  missing tracking columns: {', '.join(report.missing_tracking_columns)}", file=stream)
    if report.errors:
        print("", file=stream)
        print("Errors:", file=stream)
        for error in report.errors:
            print(f"  - {error}", file=stream)
    if report.warnings:
        print("", file=stream)
        print("Warnings:", file=stream)
        for warning in report.warnings:
            print(f"  - {warning}", file=stream)
    print("", file=stream)
    print("No drafts were created. No emails were sent.", file=stream)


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
    workbook, sheet, value_sheet, headers, columns = load_workbook_for_update(input_path)
    ensure_tracking_columns(sheet, headers, columns)
    email_key = normalized_header(email_column)
    if email_key not in columns:
        raise ValueError(f"{input_path} must contain an {email_column} column")

    created = 0
    seen_recipients: set[str] = set()
    for row_number in range(2, sheet.max_row + 1):
        row = row_as_dict(value_sheet, row_number, headers)
        email_values = split_emails(value_cell(value_sheet, row_number, columns[email_key]))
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
            body_html, inline_images = embed_local_images(rendered.body_html, template_path)
            entry_id = adapter.create_draft(
                to,
                rendered.subject,
                body_html,
                rendered.reply_to,
                account,
                inline_images,
            )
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
    excel_formatting.set_standard_row_heights(sheet)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(out_path)
    return created


def send_drafts(
    input_path: Path,
    out_path: Path,
    adapter: OutlookAdapter,
    max_rows: int | None = None,
    send_delay: float = DEFAULT_SEND_DELAY_SECONDS,
    send_jitter: float = DEFAULT_SEND_JITTER_SECONDS,
    sleeper: Any = time.sleep,
    rng: Any = random,
    progress_stream: Any = sys.stderr,
) -> SendResult:
    out_path = safe_send_output_path(input_path, out_path)
    workbook, sheet, _, headers, columns = load_workbook_for_update(input_path)
    ensure_tracking_columns(sheet, headers, columns)
    entry_key = normalized_header("email_outlook_entry_id")
    sent = 0
    errors = 0
    for row_number in range(2, sheet.max_row + 1):
        if max_rows is not None and sent >= max_rows:
            break
        if truthy(sheet.cell(row=row_number, column=columns[normalized_header("email_sent")]).value):
            continue
        entry_id = clean_cell(sheet.cell(row=row_number, column=columns[entry_key]).value)
        if not entry_id:
            continue
        recipient = clean_cell(sheet.cell(row=row_number, column=columns[normalized_header("email_to")]).value)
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
            delay = next_send_delay(send_delay, send_jitter, rng)
            if should_sleep_after_send(sheet, row_number, columns, max_rows, sent, delay):
                if progress_stream:
                    print(
                        f"  sent row {row_number} to {recipient or '(unknown recipient)'}; waiting {delay:.1f}s",
                        file=progress_stream,
                    )
                sleeper(delay)
            else:
                if progress_stream:
                    print(f"  sent row {row_number} to {recipient or '(unknown recipient)'}", file=progress_stream)
        except Exception as exc:  # pragma: no cover - real Outlook failures are environment-specific.
            errors += 1
            message = send_error_message(exc)
            write_tracking(sheet, row_number, columns, {"email_status": "send_error", "email_error": message})
            if progress_stream:
                print(f"  error row {row_number} to {recipient or '(unknown recipient)'}: {message}", file=progress_stream)

    sheet.auto_filter.ref = sheet.dimensions
    excel_formatting.set_standard_row_heights(sheet)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(out_path)
    return SendResult(sent=sent, errors=errors, out_path=out_path)


def safe_send_output_path(input_path: Path, out_path: Path) -> Path:
    try:
        same_path = input_path.resolve() == out_path.resolve()
    except FileNotFoundError:
        same_path = input_path.absolute() == out_path.absolute()
    if not same_path:
        return out_path
    match = re.search(r"_v(\d+)$", out_path.stem)
    if match:
        base_stem = out_path.stem[: match.start()]
        version = int(match.group(1)) + 1
    else:
        base_stem = out_path.stem
        version = 1
    while True:
        candidate = out_path.with_name(f"{base_stem}_v{version}{out_path.suffix}")
        if not candidate.exists():
            return candidate
        version += 1


def next_send_delay(send_delay: float, send_jitter: float, rng: Any) -> float:
    base = max(0.0, float(send_delay or 0.0))
    jitter = max(0.0, float(send_jitter or 0.0))
    if not jitter:
        return base
    return base + rng.uniform(0.0, jitter)


def should_sleep_after_send(
    sheet: Any,
    row_number: int,
    columns: dict[str, int],
    max_rows: int | None,
    sent: int,
    delay: float,
) -> bool:
    if delay <= 0:
        return False
    if max_rows is not None and sent >= max_rows:
        return False
    sent_column = columns[normalized_header("email_sent")]
    entry_column = columns[normalized_header("email_outlook_entry_id")]
    for later_row in range(row_number + 1, sheet.max_row + 1):
        if truthy(sheet.cell(row=later_row, column=sent_column).value):
            continue
        if clean_cell(sheet.cell(row=later_row, column=entry_column).value):
            return True
    return False


def send_error_message(exc: Exception) -> str:
    text = str(exc)
    if "inline response mail item" in text.casefold():
        return (
            "Outlook inline response state: close open/selected draft compose panes and rerun send-drafts. "
            f"Original error: {text}"
        )
    return text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)

    validate = subparsers.add_parser("validate", help="Validate workbook/template readiness without Outlook side effects")
    validate.add_argument("--input", type=Path, required=True, help="Workbook containing recipient variables")
    validate.add_argument("--template", type=Path, required=True, help="Template file with headers and HTML body")
    validate.add_argument("--email-column", default=DEFAULT_EMAIL_COLUMN)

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
    send.add_argument("--send-delay", type=float, default=DEFAULT_SEND_DELAY_SECONDS)
    send.add_argument("--send-jitter", type=float, default=DEFAULT_SEND_JITTER_SECONDS)
    send.add_argument("--no-delay", action="store_true", help="Send without delay or jitter for very small tests")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.action == "validate":
            report = preflight_workbook(args.input, args.template, email_column=args.email_column)
            print_preflight_report(report)
            return 1 if report.errors else 0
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
            delay = 0.0 if args.no_delay else args.send_delay
            jitter = 0.0 if args.no_delay else args.send_jitter
            result = send_drafts(args.input, args.out, adapter, max_rows=args.max_rows, send_delay=delay, send_jitter=jitter)
            print(f"Sent {result.sent} Outlook draft(s), {result.errors} error(s); wrote {result.out_path}", file=sys.stderr)
        else:  # pragma: no cover - argparse prevents this.
            parser.error(f"Unknown action: {args.action}")
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
