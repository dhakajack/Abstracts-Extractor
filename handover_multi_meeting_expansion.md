# Handover: Expanding the ASCO Outreach Pipeline to Other Oncology Meetings

## Current State

The current pipeline is working end-to-end for ASCO:

1. Collect ASCO abstracts/presentations into JSONL.
2. Build an outreach-oriented ChEMBL vocabulary.
3. Use deterministic and LLM-assisted title drug discovery.
4. Generate an early-development first-author workbook.
5. Enrich investigator email addresses from Citeline and ASCO myConnection.
6. Create Outlook drafts from an HTML template.
7. Send tracked drafts safely through Windows Outlook.

The workflow has been tested through actual Outlook draft creation and sending
to controlled test addresses. Inline logo embedding, reply-to override,
tracking columns, duplicate-recipient suppression, cached ASCO member lookup,
and retryable send tracking are all in place.

## Important Current Files

- `tools/asco_collect.py`: ASCO abstract/presentation collector.
- `tools/build_drug_vocabulary.py`: ChEMBL vocabulary builder with drug and biology-target blocklists.
- `tools/asco_llm_drug_discovery.py`: LLM-assisted title drug extraction and title-level annotations.
- `tools/asco_early_author_report.py`: early-development first-author workbook generator.
- `tools/citeline_merge_emails.py`: Citeline export email merge using the generic matcher.
- `tools/asco_member_lookup.py`: supervised ASCO member-directory email lookup.
- `tools/investigator_matcher.py`: reusable investigator disambiguation core.
- `tools/outlook_mail_merge.py`: Outlook draft/send workflow with tracking.
- `templates/asco_booth_invite_example.html`: starter email template.
- `templates/asco_booth_invite_example2.html`: tested ASCO booth invitation template with logo.

Key resources:

- `resources/drug_blocklist.tsv`
- `resources/biology_target_blocklist.txt`

## Current ASCO Workflow Commands

Typical downstream flow:

```bash
.venv/bin/python tools/build_drug_vocabulary.py ...
.venv/bin/python tools/asco_llm_drug_discovery.py ...
.venv/bin/python tools/asco_early_author_report.py ...
.venv/bin/python tools/citeline_merge_emails.py ...
.venv/bin/python tools/asco_member_lookup.py ...
```

Outlook mail merge runs from Windows PowerShell, not WSL:

```powershell
& "$env:USERPROFILE\venvs\asco-mailmerge\Scripts\python.exe" tools\outlook_mail_merge.py draft `
  --input data\...\*_with_all_emails.xlsx `
  --out data\...\*_with_email_tracking.xlsx `
  --template templates\asco_booth_invite_example2.html `
  --reply-to booth@example.com `
  --max-rows 5
```

Then:

```powershell
& "$env:USERPROFILE\venvs\asco-mailmerge\Scripts\python.exe" tools\outlook_mail_merge.py send-drafts `
  --input data\...\*_with_email_tracking.xlsx `
  --out data\...\*_with_email_tracking_sent.xlsx
```

If `send-drafts` is given the same input and output path, it now writes a
versioned file such as `_v1.xlsx` instead of overwriting in place.

## Workbook Notes

The early-author workbook now puts outreach fields first. It includes:

- `last_name`
- `first_author_last_first`
- `first_author_country`
- `first_author_affiliation`
- `author_is_commercial`
- `drug_name`
- `drug_type`
- `drug_use_context`
- `target_cancer`
- `abstract_number`
- `title`

Diagnostic columns are grouped/collapsed to the right.

The ASCO member lookup output inserts `all_email_addresses` near the left side
and groups diagnostic/source columns to the right.

The Outlook workflow adds tracking columns:

- `email_sent`
- `email_status`
- `email_to`
- `email_reply_to`
- `email_template_id`
- `email_subject`
- `email_draft_created_at`
- `email_sent_at`
- `email_outlook_entry_id`
- `email_error`

Rows already marked `email_sent` are skipped. Rows with `send_error` and an
existing `email_outlook_entry_id` can be retried.

## What Is ASCO-Specific

The largest ASCO-specific pieces are:

- `asco_collect.py`: tied to ASCO/JCO GraphQL and ASCO page structure.
- `asco_llm_drug_discovery.py`: mostly generic, but names and prompts are ASCO-oriented.
- `asco_early_author_report.py`: ASCO JSONL schema assumptions.
- `asco_member_lookup.py`: ASCO myConnection-specific source adapter.
- README commands and file naming conventions.

The most reusable pieces are:

- `build_drug_vocabulary.py`
- `investigator_matcher.py`
- `citeline_merge_emails.py`, with some naming cleanup possible
- `outlook_mail_merge.py`
- drug/biology target blocklists
- most LLM title drug extraction logic

## Suggested Expansion Strategy

For ESMO, ENA, AACR, and ASH, avoid copying the whole ASCO pipeline verbatim.
Create a meeting-neutral core with thin meeting-specific adapters.

Recommended abstractions:

1. `MeetingRecord`
   - meeting name
   - year
   - abstract/presentation ID
   - abstract number
   - title
   - authors
   - affiliations
   - URL
   - citation/source metadata

2. Meeting collectors
   - `tools/asco_collect.py`
   - future `tools/esmo_collect.py`
   - future `tools/aacr_collect.py`
   - future `tools/ash_collect.py`
   - future `tools/ena_collect.py`

3. Shared title analysis/reporting
   - Generalize `asco_llm_drug_discovery.py` toward meeting-neutral title drug discovery.
   - Generalize `asco_early_author_report.py` to consume a common JSONL schema.
   - Keep meeting-specific fields in optional metadata columns.

4. Email enrichment
   - Citeline matching is already mostly generic via `investigator_matcher.py`.
   - ASCO member lookup remains ASCO-specific.
   - Future source adapters can be added for other membership directories or databases.

5. Outreach
   - `outlook_mail_merge.py` is already meeting-neutral.
   - Templates can be meeting-specific.

## Known Good Tests

These suites have been passing:

```bash
.venv/bin/python -m unittest tests/test_citeline_workflow.py
.venv/bin/python -m unittest tests/test_asco_member_lookup.py
.venv/bin/python -m unittest tests/test_outlook_mail_merge.py
.venv/bin/python -m unittest tests/test_asco_early_author_report.py
```

Recent combined run:

```bash
.venv/bin/python -m unittest tests/test_citeline_workflow.py tests/test_asco_member_lookup.py tests/test_outlook_mail_merge.py tests/test_asco_early_author_report.py
```

## Current Manual/Operational Lessons

- Filter out out-of-scope countries before Citeline and ASCO member lookup to
  save time.
- ASCO member lookup is supervised and cached. Use the same cache DB to resume.
- Outlook automation must run from Windows Python with `pywin32`, not WSL.
- Use `draft --max-rows 5` before large batches.
- `send-drafts` now sends sequentially with delay/jitter by default.
- Close open Outlook compose windows before `send-drafts`.
- If Outlook reports an inline-response error, rerun after closing compose panes;
  already-sent rows will be skipped.
- Template formula columns should ideally be literal values. Formula values can
  work only if Excel has calculated and saved cached values.
- Local template images such as `thx_logo.png` are embedded inline into Outlook drafts.

## Recommended First Task in Fresh Chat

Start by designing the meeting-neutral data model and deciding how much of the
ASCO-specific code should be refactored before adding the next meeting.

Suggested first implementation target:

1. Add a shared normalized abstract schema and adapter helpers.
2. Refactor ASCO report generation to consume that schema without changing ASCO behavior.
3. Add one new meeting collector as a proof of generality, probably the meeting
   with the easiest accessible abstract source.

The key design question for the next phase is whether each meeting provides
stable structured data, export files, APIs, or only HTML pages requiring scraping.
