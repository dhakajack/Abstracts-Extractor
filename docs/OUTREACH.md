# Outlook outreach

[Project overview](../README.md)


Outlook automation runs from Windows Python with `pywin32`, not WSL. It uses
the signed-in desktop Outlook profile and does not store mailbox credentials in
the project.

Set up Windows Python once from PowerShell:

```powershell
py -m venv "$env:USERPROFILE\venvs\meeting-mailmerge"
& "$env:USERPROFILE\venvs\meeting-mailmerge\Scripts\Activate.ps1"
python -m pip install --upgrade pip
python -m pip install openpyxl pywin32
```

Create draft messages:

```powershell
cd "C:\path\to\Abstracts-Extractor"

& "$env:USERPROFILE\venvs\meeting-mailmerge\Scripts\python.exe" tools\outlook_mail_merge.py validate `
  --input data\asco_2026_annual_early_drug_authors_with_all_emails.xlsx `
  --template templates\asco_booth_invite_example2.html

& "$env:USERPROFILE\venvs\meeting-mailmerge\Scripts\python.exe" tools\outlook_mail_merge.py draft `
  --input data\asco_2026_annual_early_drug_authors_with_all_emails.xlsx `
  --out data\asco_2026_annual_early_drug_authors_with_email_tracking.xlsx `
  --template templates\asco_booth_invite_example2.html `
  --reply-to booth@example.com `
  --max-rows 5
```

Review drafts in Outlook, then send tracked drafts:

```powershell
& "$env:USERPROFILE\venvs\meeting-mailmerge\Scripts\python.exe" tools\outlook_mail_merge.py send-drafts `
  --input data\asco_2026_annual_early_drug_authors_with_email_tracking.xlsx `
  --out data\asco_2026_annual_early_drug_authors_with_email_tracking_sent.xlsx
```

Tracking columns include `email_sent`, `email_status`, `email_to`,
`email_reply_to`, `email_template_id`, `email_subject`,
`email_draft_created_at`, `email_sent_at`, `email_outlook_entry_id`, and
`email_error`.

Templates are HTML files with a small header block. Workbook columns can be
inserted with `{{first_author}}`, `{{abstract_number}}`, or any other exact
header name. Local images referenced from the template are embedded inline into
Outlook drafts.

The `validate` command is read-only. It checks template variables, recipient
columns, sendable/skipped/already-sent row counts, tracking column status, and
local template images without creating drafts or sending email.

## Review and recovery

Use a Windows checkout or an accessible shared checkout and replace the example
path above. Review template identity, reply-to, invitation details and branding
before drafts. The committed examples retain personal sender configuration and
legacy invitation content; they are examples to customize, not ready-to-send
public defaults. The invitation uses the generic `CompanyLogo.png` image.

Formula cells should be calculated and saved in Excel before use. If Outlook
reports an inline-response error, close compose panes and retry `send-drafts`;
already-sent rows are skipped. Rows with a send error and a stored Outlook
EntryID can be retried. Sending is sequential with configurable delay/jitter.
If input and output are the same path, the send command chooses a versioned
output rather than overwriting that workbook. Preserve the resulting tracking
file for later runs; tracking and recipient suppression are not a guarantee
against every duplicate or delivery failure.

Validation is read-only, draft creation writes to Outlook, and sending is an
explicit separate action. Review recipients and messages before either action.
Human supervision does not itself establish that a communication is appropriate
or permitted.
