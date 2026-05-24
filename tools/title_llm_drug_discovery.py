#!/usr/bin/env python3
"""Use an OpenAI LLM to discover meeting title drug mentions missed by ChEMBL."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sqlite3
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import title_drug_report as title_report
import meeting_records


PROMPT_VERSION = "meeting-title-drug-discovery-v1-title-annotations"
DEFAULT_MODEL = "gpt-5-mini"


def format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h{minutes:02d}m{sec:02d}s"
    if minutes:
        return f"{minutes}m{sec:02d}s"
    return f"{sec}s"


REPORT_COLUMNS = [
    "abstract_number",
    "title",
    "target_cancer",
    "author_is_commercial",
    "drug_use_context",
    "first_author",
    "other_authors",
    "chembl_drugs",
    "llm_only_drug_candidates",
    "llm_drug_synonyms",
    "llm_drug_types",
    "all_llm_drug_mentions",
    "record_id",
    "source_url",
    "journal_citation",
]


@dataclass(frozen=True)
class TitleInput:
    record_id: str
    abstract_number: str
    title: str
    first_author: str
    other_authors: str
    source_url: str
    journal_citation: str
    chembl_drugs: tuple[str, ...]
    first_author_affiliation: str = ""


@dataclass(frozen=True)
class LlmMention:
    record_id: str
    span_text: str
    normalized_name: str
    confidence: str
    reason: str
    is_therapeutic_agent: bool
    chembl_matched: bool
    match_category: str
    synonyms: tuple[str, ...] = ()
    drug_type: str = "NA"


@dataclass(frozen=True)
class TitleAnnotation:
    record_id: str
    target_cancer: str = "NA"
    author_is_commercial: bool = False
    drug_use_context: str = "ambiguous"


DRUG_USE_CONTEXTS = {"interventional", "other", "ambiguous"}


def normalize_drug_key(value: str | None) -> str:
    """Normalize a drug name for conservative ChEMBL-vs-LLM comparison."""

    return re.sub(r"[^a-z0-9]+", "", (value or "").casefold())


GENERIC_CLASS_PHRASES = {
    "angiogenesis inhibitor",
    "anthracycline",
    "antibody-drug conjugate",
    "antibody-drug conjugates",
    "aromatase inhibitor",
    "bispecific antibodies",
    "bispecific antibody",
    "car t-cell therapy",
    "cd3xcd20 bispecific antibody",
    "cdk4/6 inhibitor",
    "cdk4/6 inhibitors",
    "chemoradiotherapy",
    "chemotherapy",
    "chimeric antigen receptor t-cell therapy",
    "checkpoint blockade",
    "checkpoint inhibitor",
    "checkpoint inhibitors",
    "corticosteroids",
    "direct oral anticoagulants",
    "dual braf/mek inhibition",
    "egfr tyrosine kinase inhibitor",
    "egfr tyrosine kinase inhibitors",
    "immune checkpoint blockade",
    "immune checkpoint inhibitor",
    "immune checkpoint inhibitors",
    "low-molecular-weight heparin",
    "pd-1 blockade",
    "radiotherapy",
    "therapy",
}

REGIMEN_ACRONYMS = {
    "capox",
    "folfiri",
    "folfirinox",
    "folfox",
    "gemox",
    "mfolfirinox",
    "xelox",
}

GENERIC_CLASS_TERMS = (
    " inhibitor",
    " inhibitors",
    " blockade",
    " therapy",
    " therapies",
    " chemotherapy",
    " radiotherapy",
    " antibody-drug conjugate",
    " antibody-drug conjugates",
    " bispecific antibody",
    " bispecific antibodies",
    " checkpoint inhibitor",
    " checkpoint inhibitors",
)

SPECIFIC_DRUG_SUFFIXES = (
    "mab",
    "nib",
    "tinib",
    "ciclib",
    "parib",
    "platin",
    "limab",
    "zumab",
    "tug",
    "tecan",
    "lisib",
    "lisib",
    "alfa",
)

TARGET_CANCER_MODIFIER = (
    r"(?:advanced|metastatic|recurrent|relapsed|refractory|unresectable|"
    r"locally\s+advanced|platinum[-\u2010-\u2015]resistant|platinum[-\u2010-\u2015]sensitive|"
    r"castration[-\u2010-\u2015]resistant|hormone[-\u2010-\u2015]sensitive|"
    r"EGFR[-\u2010-\u2015]mutant|ALK[-\u2010-\u2015]positive|ROS1[-\u2010-\u2015]positive|"
    r"HER2[-\u2010-\u2015]positive|HER2[-\u2010-\u2015]negative|triple[-\u2010-\u2015]negative)"
)
TARGET_CANCER_ABBREVIATION_RE = re.compile(
    rf"\b(?:{TARGET_CANCER_MODIFIER}\s+){{0,3}}"
    r"(?:NSCLC|SCLC|HCC|CRC|TNBC|GIST|MDS|AML|CLL|CML|ALL|DLBCL|RCC|BTC)\b",
    re.IGNORECASE,
)
TARGET_CANCER_PHRASE_RE = re.compile(
    r"\b(?:[A-Za-z0-9]+(?:[-\u2010-\u2015/][A-Za-z0-9]+)?\s+){0,4}"
    r"(?:cancer|carcinoma|sarcoma|lymphoma|leukemia|leukaemia|melanoma|myeloma|glioma|glioblastoma|"
    r"mesothelioma|neoplasms?|adenocarcinoma|tumou?rs?)\b",
    re.IGNORECASE,
)
BIOMARKER_PREFIX_RE = re.compile(
    r"^(?:HR|HER2|ER|PR|PD-L1|PD-L1|TMB|MSI|MMR)[A-Za-z0-9+\-/\u2212\u2010-\u2015]*\s+",
    re.IGNORECASE,
)
TARGET_CANCER_CONTEXT_PREFIX_RE = re.compile(
    r"^(?:patients?|pts|people|adults?|children|survivors?)\s+(?:with|in|having)\s+",
    re.IGNORECASE,
)
TARGET_CANCER_LEADING_PREPOSITION_RE = re.compile(
    r"^(?:in|with|for|of|among)\s+",
    re.IGNORECASE,
)
TARGET_CANCER_TRAILING_CONTEXT_RE = re.compile(
    r"^.+\s+(?:in|with|among)\s+(.+)$",
    re.IGNORECASE,
)


def chembl_term_keys(entries: Iterable[title_report.DrugEntry]) -> set[str]:
    keys: set[str] = set()
    for entry in entries:
        for term in entry.terms:
            key = normalize_drug_key(term)
            if key:
                keys.add(key)
    return keys


def is_drug_like_specific_name(value: str) -> bool:
    text = value.strip()
    lowered = text.casefold()
    tokens = re.findall(r"[A-Za-z][A-Za-z-]*", lowered)
    if re.search(r"\b[A-Z]{1,6}[-/]\d{2,}[A-Z0-9/-]*\b", text):
        return True
    if re.search(r"\b[A-Z]{2,}\d{2,}[A-Z0-9/-]*\b", text):
        return True
    if any(token.endswith(SPECIFIC_DRUG_SUFFIXES) for token in tokens):
        return True
    if re.search(r"\b[A-Z]{2,}[/-][A-Z0-9-]{2,}\b", text):
        return True
    return False


def is_generic_class_or_modality(value: str) -> bool:
    normalized = re.sub(r"\s+", " ", value.casefold().strip())
    normalized = normalized.strip(" .,:;()[]")
    if not normalized:
        return False
    if re.sub(r"[^a-z0-9]+", "", normalized) in REGIMEN_ACRONYMS:
        return True
    if is_drug_like_specific_name(value):
        return False
    if normalized in GENERIC_CLASS_PHRASES:
        return True
    return any(term in f" {normalized}" for term in GENERIC_CLASS_TERMS)


def clean_synonyms(values: Any, primary_name: str) -> tuple[str, ...]:
    if not isinstance(values, list):
        return ()
    primary_key = normalize_drug_key(primary_name)
    found: list[str] = []
    seen: set[str] = set()
    for value in values:
        synonym = title_report.clean_cell(str(value))
        if not synonym:
            continue
        key = normalize_drug_key(synonym)
        if not key or key == primary_key or key in seen:
            continue
        if is_trivial_abbreviation(synonym, primary_name):
            continue
        if is_generic_class_or_modality(synonym):
            continue
        seen.add(key)
        found.append(synonym)
    return tuple(found)


def clean_optional_label(value: Any) -> str:
    cleaned = title_report.clean_cell(value)
    return cleaned if cleaned else "NA"


def clean_drug_use_context(value: Any) -> str:
    cleaned = title_report.clean_cell(value).casefold()
    return cleaned if cleaned in DRUG_USE_CONTEXTS else "ambiguous"


def is_trivial_abbreviation(synonym: str, primary_name: str) -> bool:
    letters = re.sub(r"[^A-Za-z]", "", synonym)
    primary_letters = re.sub(r"[^A-Za-z]", "", primary_name)
    if not letters or not primary_letters:
        return False
    if not letters.isupper() or len(letters) > 4:
        return False
    return primary_letters.casefold().startswith(letters.casefold())


def build_title_inputs(
    records: list[dict[str, Any]],
    patterns: list[title_report.DrugPattern],
    limit: int | None = None,
) -> list[TitleInput]:
    if limit is not None:
        records = records[:limit]

    titles: list[TitleInput] = []
    for record in records:
        meeting_record = meeting_records.from_json_record(record)
        authors = [author.name for author in meeting_record.authors if author.name]
        first_affiliation = meeting_record.first_author_affiliation
        title = meeting_record.title
        chembl_drugs = tuple(title_report.find_drugs(title, patterns))
        titles.append(
            TitleInput(
                record_id=meeting_record.record_id,
                abstract_number=meeting_record.abstract_number,
                title=title,
                first_author=authors[0] if authors else "",
                other_authors="; ".join(authors[1:]),
                source_url=meeting_record.url,
                journal_citation=meeting_record.journal_citation,
                chembl_drugs=chembl_drugs,
                first_author_affiliation=first_affiliation,
            )
        )
    return titles


def batched(items: list[TitleInput], size: int) -> Iterable[list[TitleInput]]:
    for index in range(0, len(items), size):
        yield items[index : index + size]


def batch_cache_key(batch: list[TitleInput], model: str) -> str:
    payload = {
        "prompt_version": PROMPT_VERSION,
        "model": model,
        "titles": [
            {
                "record_id": item.record_id,
                "abstract_number": item.abstract_number,
                "title": item.title,
                "first_author_affiliation": item.first_author_affiliation,
                "chembl_drugs": list(item.chembl_drugs),
            }
            for item in batch
        ],
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def response_schema() -> dict[str, Any]:
    mention_schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "span_text": {"type": "string"},
            "normalized_name": {"type": "string"},
            "synonyms": {"type": "array", "items": {"type": "string"}},
            "drug_type": {"type": "string"},
            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
            "reason": {"type": "string"},
            "is_therapeutic_agent": {"type": "boolean"},
        },
        "required": [
            "span_text",
            "normalized_name",
            "synonyms",
            "drug_type",
            "confidence",
            "reason",
            "is_therapeutic_agent",
        ],
    }
    title_schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "record_id": {"type": "string"},
            "target_cancer": {"type": "string"},
            "author_is_commercial": {"type": "boolean"},
            "drug_use_context": {"type": "string", "enum": ["interventional", "other", "ambiguous"]},
            "mentions": {"type": "array", "items": mention_schema},
        },
        "required": [
            "record_id",
            "target_cancer",
            "author_is_commercial",
            "drug_use_context",
            "mentions",
        ],
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "titles": {"type": "array", "items": title_schema},
        },
        "required": ["titles"],
    }


def system_prompt() -> str:
    return (
        "You extract only specific named drugs or investigational therapeutic agents from oncology abstract titles. "
        "A valid mention must literally appear in the title as a specific drug name, biologic name, cell product name, "
        "vaccine product name, radioligand name, regimen/product name, or development code. "
        "Do not return drug classes, modalities, mechanisms, targets, biomarkers, receptor status, diseases, assays, "
        "endpoints, or chemotherapy regimen acronyms. Do not return examples of drugs that belong to a class unless "
        "that exact drug name appears in the title. Exclude generic phrases such as CDK4/6 inhibitors, PD-1 blockade, "
        "CAR T-cell therapy, antibody-drug conjugates, aromatase inhibitor, chemotherapy, and radiotherapy. Exclude "
        "regimen acronyms such as GEMOX, FOLFOX, FOLFIRI, FOLFIRINOX, mFOLFIRINOX, CAPOX, and XELOX; extract the "
        "individual drug names only when they appear explicitly. "
        "For each returned drug mention, also extract drug_type only when the title explicitly states a type, modality, "
        "or mechanism tied to that specific named drug, such as monoclonal antibody, VEGFR-receptor inhibitor, ADC, "
        "radioligand, or CAR T-cell product. Do not infer drug_type from suffixes such as -mab, -nib, or -mib, and do "
        "not use outside knowledge. Use 'NA' when the title does not explicitly state the type for that drug. "
        "For each title, extract target_cancer as any explicit cancer or disease mention in the title, regardless of "
        "whether the title describes a clinical study, biomarker analysis, subgroup analysis, or other abstract type. "
        "Preserve literal title text and abbreviations such as NSCLC. Use 'NA' only if no cancer type is stated. "
        "Also set title-level author_is_commercial from first_author_affiliation only: true for an apparent drug, "
        "biotech, device, diagnostic, contract research, or other commercial company; false for clinical sites, "
        "hospitals, universities, cancer centers, cooperative groups, public institutions, or when commercial evidence "
        "is absent. Set title-level drug_use_context to interventional when the title context suggests treating, "
        "controlling, curing, or otherwise directly treating the cancer; other for supportive care, symptom management, "
        "nutrition, prevention, diagnostics, toxicity mitigation, pharmacokinetics without treatment intent, or similar "
        "non-treatment uses; ambiguous when the title is insufficient or mixed. Keep these title-level fields separate "
        "from mentions. "
        "If a specific drug is immediately followed by parenthetical alternative names, return those alternatives in "
        "synonyms only when they look like codes, brand names, INNs, or alternate drug names. Split obvious delimiters "
        "such as slash, comma, semicolon, or 'or'. Do not include mere abbreviations of a single drug name as synonyms, "
        "for example do not include BEV as a synonym for bevacizumab. "
        "For example, 'tersolisib (LY4064809/STX-478)' should return normalized_name 'tersolisib' with synonyms "
        "['LY4064809', 'STX-478']."
    )


def user_prompt(batch: list[TitleInput]) -> str:
    payload = [
        {
            "record_id": item.record_id,
            "abstract_number": item.abstract_number,
            "title": item.title,
            "first_author": item.first_author,
            "first_author_affiliation": item.first_author_affiliation,
            "chembl_drugs_already_found": list(item.chembl_drugs),
        }
        for item in batch
    ]
    return (
        "Extract all specific named drug mentions from these oncology meeting abstract titles. "
        "Include known drugs even if they are already listed in chembl_drugs_already_found; "
        "the calling code will subtract those later. Use the exact title text for span_text. "
        "For each mention, set drug_type to a title-supported drug type or 'NA'. For each title, set target_cancer to "
        "any literal cancer/disease text present in the title, or 'NA' only if no cancer type is stated. "
        "For each title, set author_is_commercial from first_author_affiliation and set drug_use_context as a "
        "best-effort title-level classification. "
        "Return no mention for class-only or modality-only language. If a title says only a class such as "
        "'CDK4/6 inhibitors' or 'CAR T-cell therapy', return an empty mentions list for that phrase. "
        "When a drug has parenthetical alternatives, keep the primary drug in normalized_name and put valid "
        "alternatives in synonyms. If a candidate is uncertain, include it with low confidence rather than "
        "inventing context.\n\n"
        + json.dumps({"titles": payload}, ensure_ascii=False, indent=2)
    )


def load_dotenv_if_available() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv()


def call_openai(batch: list[TitleInput], model: str) -> dict[str, Any]:
    load_dotenv_if_available()
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("openai is required. Install with: .venv/bin/pip install -r requirements.txt") from exc

    client = OpenAI()
    response = client.responses.create(
        model=model,
        input=[
            {"role": "system", "content": system_prompt()},
            {"role": "user", "content": user_prompt(batch)},
        ],
        text={
            "format": {
                "type": "json_schema",
                "name": "meeting_title_drug_mentions",
                "schema": response_schema(),
                "strict": True,
            }
        },
    )
    return json.loads(response.output_text)


def parse_llm_response(
    payload: dict[str, Any],
    batch: list[TitleInput],
    chembl_keys: set[str],
) -> list[LlmMention]:
    expected_ids = {item.record_id for item in batch}
    titles_by_id = {item.record_id: item.title for item in batch}
    mentions: list[LlmMention] = []
    seen: set[tuple[str, str, str]] = set()

    for title_result in payload.get("titles") or []:
        record_id = str(title_result.get("record_id") or title_result.get("presentation_id") or "")
        if record_id not in expected_ids:
            continue
        for raw in title_result.get("mentions") or []:
            span_text = title_report.clean_cell(raw.get("span_text"))
            normalized_name = title_report.clean_cell(raw.get("normalized_name")) or span_text
            is_therapeutic_agent = bool(raw.get("is_therapeutic_agent"))
            if not span_text and not normalized_name:
                continue
            if is_therapeutic_agent and (
                is_generic_class_or_modality(normalized_name) or is_generic_class_or_modality(span_text)
            ):
                continue
            if is_therapeutic_agent and is_leading_colon_study_name(
                titles_by_id.get(record_id, ""),
                span_text,
                normalized_name,
            ):
                continue
            key = normalize_drug_key(normalized_name) or normalize_drug_key(span_text)
            if not key:
                continue
            synonyms = clean_synonyms(raw.get("synonyms"), normalized_name)
            chembl_matched = key in chembl_keys
            match_category = "chembl_matched" if chembl_matched else "llm_only"
            dedupe_key = (record_id, key, match_category)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            mentions.append(
                LlmMention(
                    record_id=record_id,
                    span_text=span_text,
                    normalized_name=normalized_name,
                    confidence=str(raw.get("confidence") or "low"),
                    reason=str(raw.get("reason") or ""),
                    is_therapeutic_agent=is_therapeutic_agent,
                    chembl_matched=chembl_matched,
                    match_category=match_category,
                    synonyms=synonyms,
                    drug_type=clean_optional_label(raw.get("drug_type")),
                )
            )
    return mentions


def parse_title_annotations(payload: dict[str, Any], batch: list[TitleInput]) -> dict[str, TitleAnnotation]:
    expected_ids = {item.record_id for item in batch}
    titles_by_id = {item.record_id: item.title for item in batch}
    annotations: dict[str, TitleAnnotation] = {
        item.record_id: TitleAnnotation(item.record_id, target_cancer_from_title(item.title)) for item in batch
    }
    for title_result in payload.get("titles") or []:
        record_id = str(title_result.get("record_id") or title_result.get("presentation_id") or "")
        if record_id not in expected_ids:
            continue
        target_cancer = clean_optional_label(title_result.get("target_cancer"))
        if target_cancer == "NA":
            target_cancer = target_cancer_from_title(titles_by_id.get(record_id, ""))
        annotations[record_id] = TitleAnnotation(
            record_id=record_id,
            target_cancer=target_cancer,
            author_is_commercial=bool(title_result.get("author_is_commercial")),
            drug_use_context=clean_drug_use_context(title_result.get("drug_use_context")),
        )
    return annotations


def target_cancer_from_title(title: str) -> str:
    title = title_report.clean_cell(title)
    if not title:
        return "NA"
    abbreviation_match = TARGET_CANCER_ABBREVIATION_RE.search(title)
    if abbreviation_match:
        return clean_target_cancer_phrase(abbreviation_match.group(0))
    phrase_match = TARGET_CANCER_PHRASE_RE.search(title)
    if phrase_match:
        return clean_target_cancer_phrase(phrase_match.group(0))
    return "NA"


def clean_target_cancer_phrase(value: str) -> str:
    phrase = title_report.clean_cell(value).strip(" .,:;()[]")
    while True:
        updated = TARGET_CANCER_CONTEXT_PREFIX_RE.sub("", phrase).strip()
        updated = TARGET_CANCER_TRAILING_CONTEXT_RE.sub(r"\1", updated).strip()
        updated = TARGET_CANCER_LEADING_PREPOSITION_RE.sub("", updated).strip()
        updated = BIOMARKER_PREFIX_RE.sub("", updated).strip()
        if updated == phrase:
            break
        phrase = updated
    return phrase or "NA"


def is_leading_colon_study_name(title: str, span_text: str, normalized_name: str) -> bool:
    prefix = leading_colon_prefix(title)
    if not prefix:
        return False
    prefix_key = normalize_drug_key(prefix)
    return prefix_key in {normalize_drug_key(span_text), normalize_drug_key(normalized_name)}


def leading_colon_prefix(title: str) -> str:
    stripped = title_report.clean_cell(title)
    if not stripped:
        return ""
    prefix, separator, _rest = stripped.partition(":")
    if not separator:
        return ""
    prefix = title_report.clean_cell(prefix)
    if not prefix or len(prefix) > 80:
        return ""
    return prefix


def create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS llm_runs (
            run_id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            model TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            input_path TEXT NOT NULL,
            drug_db_path TEXT NOT NULL,
            batch_size INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS title_batches (
            cache_key TEXT PRIMARY KEY,
            run_id INTEGER NOT NULL,
            model TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            status TEXT NOT NULL,
            title_count INTEGER NOT NULL,
            cache_path TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS drug_mentions (
            run_id INTEGER NOT NULL,
            record_id TEXT NOT NULL,
            span_text TEXT NOT NULL,
            normalized_name TEXT NOT NULL,
            confidence TEXT NOT NULL,
            reason TEXT,
            is_therapeutic_agent INTEGER NOT NULL,
            chembl_matched INTEGER NOT NULL,
            match_category TEXT NOT NULL,
            drug_type TEXT NOT NULL DEFAULT 'NA',
            synonyms_json TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY (run_id, record_id, normalized_name, span_text, match_category)
        );

        CREATE TABLE IF NOT EXISTS title_annotations (
            run_id INTEGER NOT NULL,
            record_id TEXT NOT NULL,
            target_cancer TEXT NOT NULL DEFAULT 'NA',
            author_is_commercial INTEGER NOT NULL DEFAULT 0,
            drug_use_context TEXT NOT NULL DEFAULT 'ambiguous',
            PRIMARY KEY (run_id, record_id)
        );
        """
    )
    ensure_column(connection, "drug_mentions", "synonyms_json", "TEXT NOT NULL DEFAULT '[]'")
    ensure_column(connection, "drug_mentions", "drug_type", "TEXT NOT NULL DEFAULT 'NA'")
    ensure_column(connection, "title_annotations", "author_is_commercial", "INTEGER NOT NULL DEFAULT 0")
    ensure_column(connection, "title_annotations", "drug_use_context", "TEXT NOT NULL DEFAULT 'ambiguous'")


def table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}


def id_column(connection: sqlite3.Connection, table: str) -> str:
    columns = table_columns(connection, table)
    if "record_id" in columns:
        return "record_id"
    if "presentation_id" in columns:
        return "presentation_id"
    return "record_id"


def id_select_expr(connection: sqlite3.Connection, table: str) -> str:
    columns = table_columns(connection, table)
    if "record_id" in columns and "presentation_id" in columns:
        return "coalesce(nullif(record_id, ''), presentation_id) AS record_id"
    if "record_id" in columns:
        return "record_id"
    if "presentation_id" in columns:
        return "presentation_id AS record_id"
    return "record_id"


def ensure_column(connection: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    columns = table_columns(connection, table)
    if column not in columns:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def start_run(connection: sqlite3.Connection, args: argparse.Namespace) -> int:
    created_at = datetime.now(timezone.utc).isoformat()
    cursor = connection.execute(
        """
        INSERT INTO llm_runs (created_at, model, prompt_version, input_path, drug_db_path, batch_size)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (created_at, args.model, PROMPT_VERSION, str(args.input), str(args.drug_db), args.batch_size),
    )
    return int(cursor.lastrowid)


def write_batch_status(
    connection: sqlite3.Connection,
    run_id: int,
    cache_key: str,
    model: str,
    status: str,
    title_count: int,
    cache_path: Path,
) -> None:
    connection.execute(
        """
        INSERT OR REPLACE INTO title_batches
            (cache_key, run_id, model, prompt_version, status, title_count, cache_path, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            cache_key,
            run_id,
            model,
            PROMPT_VERSION,
            status,
            title_count,
            str(cache_path),
            datetime.now(timezone.utc).isoformat(),
        ),
    )


def write_mentions(connection: sqlite3.Connection, run_id: int, mentions: Iterable[LlmMention]) -> None:
    id_col = id_column(connection, "drug_mentions")
    connection.executemany(
        f"""
        INSERT OR REPLACE INTO drug_mentions
            (run_id, {id_col}, span_text, normalized_name, confidence, reason,
             is_therapeutic_agent, chembl_matched, match_category, drug_type, synonyms_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                run_id,
                mention.record_id,
                mention.span_text,
                mention.normalized_name,
                mention.confidence,
                mention.reason,
                int(mention.is_therapeutic_agent),
                int(mention.chembl_matched),
                mention.match_category,
                mention.drug_type or "NA",
                json.dumps(list(mention.synonyms), ensure_ascii=False),
            )
            for mention in mentions
        ],
    )


def write_title_annotations(
    connection: sqlite3.Connection,
    run_id: int,
    annotations: Iterable[TitleAnnotation],
) -> None:
    id_col = id_column(connection, "title_annotations")
    connection.executemany(
        f"""
        INSERT OR REPLACE INTO title_annotations
            (run_id, {id_col}, target_cancer, author_is_commercial, drug_use_context)
        VALUES (?, ?, ?, ?, ?)
        """,
        [
            (
                run_id,
                item.record_id,
                item.target_cancer or "NA",
                int(item.author_is_commercial),
                clean_drug_use_context(item.drug_use_context),
            )
            for item in annotations
        ],
    )


def load_title_annotations(connection: sqlite3.Connection, run_id: int) -> dict[str, TitleAnnotation]:
    try:
        columns = table_columns(connection, "title_annotations")
        id_expr = id_select_expr(connection, "title_annotations")
        commercial_expr = "author_is_commercial" if "author_is_commercial" in columns else "0 AS author_is_commercial"
        context_expr = "drug_use_context" if "drug_use_context" in columns else "'ambiguous' AS drug_use_context"
        rows = connection.execute(
            f"""
            SELECT {id_expr}, target_cancer, {commercial_expr}, {context_expr}
            FROM title_annotations
            WHERE run_id = ?
            """,
            (run_id,),
        )
    except sqlite3.OperationalError:
        return {}
    return {
        str(row[0] or ""): TitleAnnotation(
            str(row[0] or ""),
            clean_optional_label(row[1]),
            bool(row[2]),
            clean_drug_use_context(row[3]),
        )
        for row in rows
        if str(row[0] or "")
    }


def load_or_fetch_batch(
    batch: list[TitleInput],
    args: argparse.Namespace,
    cache_path: Path,
) -> dict[str, Any]:
    if args.resume and cache_path.exists():
        with cache_path.open("r", encoding="utf-8") as handle:
            return json.load(handle)

    payload = call_openai(batch, args.model)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with cache_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    if args.delay:
        time.sleep(args.delay)
    return payload


def build_rows(
    titles: list[TitleInput],
    mentions: list[LlmMention],
    annotations: dict[str, TitleAnnotation] | None = None,
) -> list[dict[str, Any]]:
    annotations = annotations or {}
    by_record: dict[str, list[LlmMention]] = {}
    for mention in mentions:
        if not mention.is_therapeutic_agent:
            continue
        by_record.setdefault(mention.record_id, []).append(mention)

    rows: list[dict[str, Any]] = []
    for title in titles:
        title_mentions = by_record.get(title.record_id, [])
        llm_only = unique_display_names(item.normalized_name for item in title_mentions if not item.chembl_matched)
        all_llm = unique_display_names(item.normalized_name for item in title_mentions)
        synonym_display = format_synonyms(title_mentions)
        drug_type_display = format_drug_types(title_mentions)
        annotation = annotations.get(title.record_id, TitleAnnotation(title.record_id))
        rows.append(
            {
                "abstract_number": title.abstract_number,
                "title": title.title,
                "target_cancer": annotation.target_cancer,
                "author_is_commercial": annotation.author_is_commercial,
                "drug_use_context": annotation.drug_use_context,
                "first_author": title.first_author,
                "other_authors": title.other_authors,
                "chembl_drugs": "; ".join(title.chembl_drugs),
                "llm_only_drug_candidates": "; ".join(llm_only),
                "llm_drug_synonyms": synonym_display,
                "llm_drug_types": drug_type_display,
                "all_llm_drug_mentions": "; ".join(all_llm),
                "record_id": title.record_id,
                "source_url": title.source_url,
                "journal_citation": title.journal_citation,
            }
        )
    rows.sort(key=title_report.abstract_sort_key)
    return rows


def unique_display_names(names: Iterable[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for name in names:
        cleaned = title_report.clean_cell(name)
        key = normalize_drug_key(cleaned)
        if cleaned and key not in seen:
            seen.add(key)
            found.append(cleaned)
    return found


def format_synonyms(mentions: Iterable[LlmMention]) -> str:
    parts: list[str] = []
    seen: set[str] = set()
    for mention in mentions:
        synonyms = unique_display_names(mention.synonyms)
        if not synonyms:
            continue
        key = normalize_drug_key(mention.normalized_name)
        if key in seen:
            continue
        seen.add(key)
        parts.append(f"{mention.normalized_name}: {'; '.join(synonyms)}")
    return " | ".join(parts)


def format_drug_types(mentions: Iterable[LlmMention]) -> str:
    parts: list[str] = []
    seen: set[str] = set()
    for mention in mentions:
        drug_type = clean_optional_label(mention.drug_type)
        if drug_type == "NA":
            continue
        key = normalize_drug_key(mention.normalized_name)
        if key in seen:
            continue
        seen.add(key)
        parts.append(f"{mention.normalized_name}: {drug_type}")
    return " | ".join(parts)


def write_xlsx(rows: list[dict[str, Any]], path: Path) -> None:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: .venv/bin/pip install -r requirements.txt") from exc

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Meeting title LLM drugs"
    sheet.append(REPORT_COLUMNS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append([row[column] for column in REPORT_COLUMNS])

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    widths = {
        "A": 16,
        "B": 80,
        "C": 26,
        "D": 28,
        "E": 60,
        "F": 35,
        "G": 35,
        "H": 45,
        "I": 45,
        "J": 45,
        "K": 18,
        "L": 45,
        "M": 38,
    }
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            alignment = copy.copy(cell.alignment)
            alignment.wrap_text = True
            alignment.vertical = "top"
            cell.alignment = alignment

    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def run(args: argparse.Namespace) -> tuple[int, int]:
    records = title_report.read_jsonl(args.input)
    drug_entries = title_report.load_drugs_from_sqlite(args.drug_db)
    chembl_keys = chembl_term_keys(drug_entries)
    patterns = title_report.compile_drug_patterns(drug_entries)
    titles = build_title_inputs(records, patterns, args.limit)
    all_mentions: list[LlmMention] = []
    start_time = time.monotonic()

    args.analysis_db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(args.analysis_db) as connection:
        create_schema(connection)
        run_id = start_run(connection, args)
        batches = list(batched(titles, args.batch_size))
        print(
            f"Starting LLM title analysis: {len(titles)} titles, {len(batches)} batches, "
            f"model={args.model}, resume={'on' if args.resume else 'off'}",
            file=sys.stderr,
        )
        for batch_number, batch in enumerate(batches, start=1):
            cache_key = batch_cache_key(batch, args.model)
            cache_path = args.cache_dir / f"{cache_key}.json"
            cache_hit = args.resume and cache_path.exists()
            elapsed = time.monotonic() - start_time
            eta = ""
            if batch_number > 1:
                remaining = (elapsed / (batch_number - 1)) * (len(batches) - batch_number + 1)
                eta = f", eta {format_duration(remaining)}"
            print(
                f"Batch {batch_number}/{len(batches)}: {len(batch)} titles "
                f"({'cache' if cache_hit else 'OpenAI'}), elapsed {format_duration(elapsed)}{eta}",
                file=sys.stderr,
            )
            payload = load_or_fetch_batch(batch, args, cache_path)
            mentions = parse_llm_response(payload, batch, chembl_keys)
            annotations = parse_title_annotations(payload, batch)
            write_batch_status(connection, run_id, cache_key, args.model, "ok", len(batch), cache_path)
            write_mentions(connection, run_id, mentions)
            write_title_annotations(connection, run_id, annotations.values())
            connection.commit()
            all_mentions.extend(mentions)
            print(
                f"  stored {len(mentions)} mentions this batch; {len(all_mentions)} cumulative",
                file=sys.stderr,
            )

    if args.out:
        with sqlite3.connect(args.analysis_db) as connection:
            annotations = load_title_annotations(connection, run_id)
        rows = build_rows(titles, all_mentions, annotations)
        write_xlsx(rows, args.out)
    return len(titles), len(all_mentions)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Meeting JSONL input file")
    parser.add_argument("--drug-db", type=Path, required=True, help="SQLite ChEMBL drug vocabulary")
    parser.add_argument("--analysis-db", type=Path, default=Path("data/title_llm.sqlite"), help="SQLite analysis output path")
    parser.add_argument("--out", type=Path, help="Optional enriched .xlsx output path")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"OpenAI model name (default: {DEFAULT_MODEL})")
    parser.add_argument("--batch-size", type=int, default=20, help="Number of titles per OpenAI request")
    parser.add_argument("--limit", type=int, help="Limit titles for a smoke run")
    parser.add_argument("--resume", action="store_true", help="Reuse cached OpenAI responses when available")
    parser.add_argument("--delay", type=float, default=0.0, help="Courtesy delay between uncached OpenAI calls")
    parser.add_argument("--cache-dir", type=Path, default=Path("data/raw/openai_title_drugs"), help="Raw OpenAI response cache directory")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size must be at least 1")
    try:
        title_count, mention_count = run(args)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Analyzed {title_count} titles and stored {mention_count} LLM mentions in {args.analysis_db}", file=sys.stderr)
    if args.out:
        print(f"Wrote workbook to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
