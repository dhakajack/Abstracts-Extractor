#!/usr/bin/env python3
"""Generate an Excel report of first authors linked to early-development meeting title drugs."""

from __future__ import annotations

import argparse
import copy
import json
import re
import sqlite3
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import title_llm_drug_discovery as llm_report
import title_drug_report as title_report
import meeting_records
import excel_formatting
import pycountry

import build_drug_vocabulary as vocab


OUTREACH_COLUMNS = [
    "last_name",
    "first_author_last_first",
    "paste_into_citeline",
    "first_author_country",
    "first_author_city",
    "first_author_affiliation",
    "first_author_location",
    "author_is_commercial",
    "drug_name",
    "drug_type",
    "drug_use_context",
    "target_cancer",
    "abstract_number",
    "title",
]

DIAGNOSTIC_COLUMNS = [
    "first_author",
    "first_author_country_iso3",
    "first_author_country_source",
    "drug_source",
    "early_development_tier",
    "early_development_reason",
    "chembl_id",
    "chembl_max_phase",
    "llm_synonyms",
    "llm_confidence",
    "llm_reason",
    "record_id",
    "source_url",
    "journal_citation",
    "all_chembl_drugs",
    "all_llm_only_drugs",
]
REPORT_COLUMNS = OUTREACH_COLUMNS + DIAGNOSTIC_COLUMNS


@dataclass(frozen=True)
class DrugMetadata:
    chembl_id: str
    name: str
    max_phase: str


@dataclass(frozen=True)
class LlmOnlyMention:
    record_id: str
    drug_name: str
    synonyms: tuple[str, ...]
    confidence: str
    reason: str
    drug_type: str = "NA"


@dataclass(frozen=True)
class TitleAnnotationContext:
    target_cancer: str = "NA"
    author_is_commercial: bool = False
    drug_use_context: str = "ambiguous"


COUNTRY_ALIASES = {
    "hong kong": ("Hong Kong", "HKG"),
    "south korea": ("South Korea", "KOR"),
    "taiwan, china": ("Taiwan, China", "TWN"),
    "turkiye": ("Türkiye", "TUR"),
    "turkey": ("Türkiye", "TUR"),
    "uk": ("United Kingdom", "GBR"),
    "u.k.": ("United Kingdom", "GBR"),
    "usa": ("United States", "USA"),
    "u.s.": ("United States", "USA"),
    "u.s.a.": ("United States", "USA"),
}

US_SUBDIVISION_SUFFIXES = frozenset(
    subdivision.code.split("-")[-1].upper() for subdivision in pycountry.subdivisions.get(country_code="US")
)
CANADA_SUBDIVISION_SUFFIXES = frozenset(
    subdivision.code.split("-")[-1].upper() for subdivision in pycountry.subdivisions.get(country_code="CA")
)

LATE_PHASE_TITLE_RE = re.compile(
    r"\bphase\s+("
    r"(?:3|iii)[ab]?\b|"
    r"(?:2|ii)\s*(?:/|[-\u2010-\u2015]|\bto\b)\s*(?:3|iii)[ab]?\b"
    r")",
    re.IGNORECASE,
)


def parse_phase(value: str | None) -> float | None:
    value = title_report.clean_cell(value)
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def early_tier_for_phase(value: str | None) -> tuple[str, str] | None:
    cleaned = title_report.clean_cell(value)
    phase = parse_phase(cleaned)
    if phase is None:
        return ("phase_missing_preclinical", "ChEMBL max_phase is missing or non-numeric")
    if phase <= -1:
        return ("phase_unknown_candidate", "ChEMBL max_phase is unknown (-1)")
    if phase <= 1:
        return ("definite_early_phase", f"ChEMBL max_phase {cleaned} is <= 1")
    if phase == 2:
        return ("phase_2_or_mixed", "ChEMBL max_phase is 2, which can include phase 2 and some mixed phase 2/3 cases")
    return None


def is_late_phase_title(title: str | None) -> bool:
    return bool(LATE_PHASE_TITLE_RE.search(title_report.clean_cell(title)))


def author_last_first(name: str) -> str:
    cleaned = title_report.clean_cell(name)
    if not cleaned:
        return ""
    if "," in cleaned:
        return cleaned
    parts = cleaned.split()
    if len(parts) < 2:
        return cleaned
    suffix = ""
    suffixes = {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv", "v"}
    if parts[-1].casefold().strip(".") in {item.strip(".") for item in suffixes}:
        suffix = parts.pop()
    if len(parts) < 2:
        return cleaned
    last = parts[-1]
    first = " ".join(parts[:-1])
    value = f"{last}, {first}"
    if suffix:
        value = f"{value}, {suffix}"
    return value


def last_name_from_last_first(value: str) -> str:
    cleaned = title_report.clean_cell(value)
    if not cleaned:
        return ""
    if "," in cleaned:
        return cleaned.split(",", 1)[0].strip()
    return cleaned


UMLAUT_PLACEHOLDERS = {
    "ä": "\0AE_LOWER\0",
    "Ä": "\0AE_UPPER\0",
    "ö": "\0OE_LOWER\0",
    "Ö": "\0OE_UPPER\0",
    "ü": "\0UE_LOWER\0",
    "Ü": "\0UE_UPPER\0",
}


def normalize_citeline_paste_text(value: str) -> str:
    cleaned = title_report.clean_cell(value)
    for character, placeholder in UMLAUT_PLACEHOLDERS.items():
        cleaned = cleaned.replace(character, placeholder)
    cleaned = unicodedata.normalize("NFKD", cleaned)
    cleaned = "".join(character for character in cleaned if not unicodedata.combining(character))
    for character, placeholder in UMLAUT_PLACEHOLDERS.items():
        cleaned = cleaned.replace(placeholder, character)
    return cleaned


def citeline_given_names(value: str) -> str:
    tokens = [token for token in normalize_citeline_paste_text(value).split() if token]
    if not tokens:
        return ""
    first = strip_initial_period(tokens[0])
    middle = [initial_from_name_token(token) for token in tokens[1:]]
    return " ".join(part for part in (first, *middle) if part)


def strip_initial_period(value: str) -> str:
    cleaned = title_report.clean_cell(value)
    if re.fullmatch(r"[A-Za-z]\.", cleaned):
        return cleaned[:1]
    return cleaned


def initial_from_name_token(value: str) -> str:
    cleaned = strip_initial_period(value)
    match = re.search(r"[A-Za-z0-9]", cleaned)
    return match.group(0).upper() if match else ""


def paste_into_citeline_name(name: str) -> str:
    last_first = author_last_first(name)
    if "," not in last_first:
        return normalize_citeline_paste_text(strip_initial_period(last_first))
    parts = [part.strip() for part in last_first.split(",")]
    last = normalize_citeline_paste_text(parts[0])
    given = citeline_given_names(parts[1] if len(parts) > 1 else "")
    suffix = ", ".join(normalize_citeline_paste_text(part) for part in parts[2:] if part)
    value = f"{last}, {given}" if given else last
    if suffix:
        value = f"{value}, {suffix}"
    return value


def first_author(record: dict[str, Any]) -> dict[str, str]:
    author = meeting_records.from_json_record(record).first_author
    return {
        "name": author.name,
        "affiliation": author.affiliation,
        "location": author.location,
        "city": author.city,
        "country": author.country,
    }


def infer_country(affiliation: str | None) -> tuple[str, str, str]:
    cleaned = title_report.clean_cell(affiliation)
    if not cleaned:
        return ("", "", "unresolved")

    parts = [part.strip(" .") for part in cleaned.split(",") if part.strip(" .")]
    if not parts:
        return ("", "", "unresolved")

    tail_lower = ", ".join(part.casefold() for part in parts[-2:])
    if tail_lower in COUNTRY_ALIASES:
        country, iso3 = COUNTRY_ALIASES[tail_lower]
        return (country, iso3, "manual_alias")

    last = parts[-1]
    last_lower = last.casefold()
    if last_lower in COUNTRY_ALIASES:
        country, iso3 = COUNTRY_ALIASES[last_lower]
        return (country, iso3, "manual_alias")

    if last.upper() in US_SUBDIVISION_SUFFIXES:
        return ("United States", "USA", "us_subdivision_suffix")

    if last.upper() in CANADA_SUBDIVISION_SUFFIXES:
        return ("Canada", "CAN", "canada_subdivision_suffix")

    country = lookup_country(last)
    if country:
        return (country.name, country.alpha_3, "explicit_country_suffix")

    return ("", "", "unresolved")


def infer_author_country(author: dict[str, str]) -> tuple[str, str, str]:
    explicit_country = title_report.clean_cell(author.get("country"))
    if explicit_country:
        country, iso3, source = infer_country(explicit_country)
        if country:
            return (country, iso3, f"author_country_{source}")

    location = title_report.clean_cell(author.get("location"))
    if location:
        country, iso3, source = infer_country(location)
        if country:
            return (country, iso3, f"author_location_{source}")

    return infer_country(author.get("affiliation"))


def lookup_country(value: str):
    try:
        return pycountry.countries.lookup(value)
    except LookupError:
        return None


def load_drug_metadata(path: Path) -> dict[str, DrugMetadata]:
    with sqlite3.connect(path) as connection:
        connection.row_factory = sqlite3.Row
        metadata: dict[str, DrugMetadata] = {}
        for row in connection.execute(
            """
            SELECT chembl_id, name, max_phase
            FROM drugs
            WHERE include_for_matching = 1
            ORDER BY lower(name), chembl_id
            """
        ):
            name = title_report.clean_cell(row["name"])
            if not name:
                continue
            metadata[name.casefold()] = DrugMetadata(
                chembl_id=row["chembl_id"] or "",
                name=name,
                max_phase=row["max_phase"] or "",
            )
        return metadata


def latest_run_id(path: Path) -> int:
    with sqlite3.connect(path) as connection:
        row = connection.execute("SELECT max(run_id) FROM llm_runs").fetchone()
        if not row or row[0] is None:
            raise ValueError(f"No LLM runs found in {path}")
        return int(row[0])


def load_blocked_drug_keys(drug_db: Path, drug_blocklist: Path | None = None) -> set[str]:
    keys: set[str] = set()
    with sqlite3.connect(drug_db) as connection:
        connection.row_factory = sqlite3.Row
        for row in connection.execute(
            """
            SELECT name
            FROM drugs
            WHERE include_for_matching = 0
            """
        ):
            add_blocked_key(keys, row["name"])
        for row in connection.execute(
            """
            SELECT a.alias
            FROM drug_aliases a
            JOIN drugs d ON d.chembl_id = a.chembl_id
            WHERE d.include_for_matching = 0
               OR a.include_for_matching = 0
            """
        ):
            add_blocked_key(keys, row["alias"])

    if drug_blocklist is not None:
        for key in vocab.load_drug_blocklist(drug_blocklist):
            add_blocked_key(keys, key)
    return keys


def add_blocked_key(keys: set[str], value: str | None) -> None:
    cleaned = title_report.clean_cell(value)
    if cleaned:
        keys.add(llm_report.normalize_drug_key(cleaned))


def table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    try:
        return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
    except sqlite3.OperationalError:
        return set()


def id_select_expr(connection: sqlite3.Connection, table: str) -> str:
    columns = table_columns(connection, table)
    if "record_id" in columns:
        return "record_id"
    return "record_id"


def load_llm_only_mentions(
    path: Path,
    run_id: int | None = None,
    blocked_drug_keys: set[str] | None = None,
) -> dict[str, list[LlmOnlyMention]]:
    if run_id is None:
        run_id = latest_run_id(path)
    blocked_drug_keys = blocked_drug_keys or set()
    with sqlite3.connect(path) as connection:
        connection.row_factory = sqlite3.Row
        mention_columns = table_columns(connection, "drug_mentions")
        drug_type_expr = "drug_type" if "drug_type" in mention_columns else "'NA' AS drug_type"
        id_expr = id_select_expr(connection, "drug_mentions")
        mentions: dict[str, list[LlmOnlyMention]] = {}
        for row in connection.execute(
            f"""
            SELECT {id_expr}, normalized_name, confidence, reason, synonyms_json, {drug_type_expr}
            FROM drug_mentions
            WHERE run_id = ?
              AND is_therapeutic_agent = 1
              AND match_category = 'llm_only'
            ORDER BY lower(normalized_name), normalized_name
            """,
            (run_id,),
        ):
            name = title_report.clean_cell(row["normalized_name"])
            if not is_reportable_llm_only_drug(name, blocked_drug_keys):
                continue
            record_id = title_report.clean_cell(row["record_id"])
            mentions.setdefault(record_id, []).append(
                LlmOnlyMention(
                    record_id=record_id,
                    drug_name=name,
                    synonyms=parse_synonyms_json(row["synonyms_json"]),
                    confidence=title_report.clean_cell(row["confidence"]),
                    reason=title_report.clean_cell(row["reason"]),
                    drug_type=llm_report.clean_optional_label(row["drug_type"]),
                )
            )
        return mentions


def load_llm_drug_types(path: Path, run_id: int | None = None) -> dict[str, dict[str, str]]:
    if run_id is None:
        run_id = latest_run_id(path)
    with sqlite3.connect(path) as connection:
        connection.row_factory = sqlite3.Row
        mention_columns = table_columns(connection, "drug_mentions")
        if "drug_type" not in mention_columns:
            return {}
        id_expr = id_select_expr(connection, "drug_mentions")
        drug_types: dict[str, dict[str, str]] = {}
        for row in connection.execute(
            f"""
            SELECT {id_expr}, normalized_name, drug_type
            FROM drug_mentions
            WHERE run_id = ?
              AND is_therapeutic_agent = 1
            ORDER BY lower(normalized_name), normalized_name
            """,
            (run_id,),
        ):
            record_id = str(row["record_id"] or "")
            key = llm_report.normalize_drug_key(row["normalized_name"])
            drug_type = llm_report.clean_optional_label(row["drug_type"])
            if not record_id or not key or drug_type == "NA":
                continue
            drug_types.setdefault(record_id, {}).setdefault(key, drug_type)
        return drug_types


def load_target_cancers(path: Path, run_id: int | None = None) -> dict[str, str]:
    return {
        record_id: annotation.target_cancer
        for record_id, annotation in load_title_annotation_contexts(path, run_id).items()
    }


def load_title_annotation_contexts(path: Path, run_id: int | None = None) -> dict[str, TitleAnnotationContext]:
    if run_id is None:
        run_id = latest_run_id(path)
    with sqlite3.connect(path) as connection:
        connection.row_factory = sqlite3.Row
        annotation_columns = table_columns(connection, "title_annotations")
        if not annotation_columns:
            return {}
        commercial_expr = (
            "author_is_commercial" if "author_is_commercial" in annotation_columns else "0 AS author_is_commercial"
        )
        context_expr = "drug_use_context" if "drug_use_context" in annotation_columns else "'ambiguous' AS drug_use_context"
        id_expr = id_select_expr(connection, "title_annotations")
        return {
            str(row["record_id"] or ""): TitleAnnotationContext(
                target_cancer=llm_report.clean_optional_label(row["target_cancer"]),
                author_is_commercial=bool(row["author_is_commercial"]),
                drug_use_context=llm_report.clean_drug_use_context(row["drug_use_context"]),
            )
            for row in connection.execute(
                f"""
                SELECT {id_expr}, target_cancer, {commercial_expr}, {context_expr}
                FROM title_annotations
                WHERE run_id = ?
                """,
                (run_id,),
            )
            if str(row["record_id"] or "")
        }


def parse_synonyms_json(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return ()
    if not isinstance(parsed, list):
        return ()
    return tuple(title_report.clean_cell(str(item)) for item in parsed if title_report.clean_cell(str(item)))


def drug_equivalence_groups(drug_entries: Iterable[title_report.DrugEntry]) -> dict[str, str]:
    parent: dict[str, str] = {}

    def find(key: str) -> str:
        parent.setdefault(key, key)
        if parent[key] != key:
            parent[key] = find(parent[key])
        return parent[key]

    def union(left: str, right: str) -> None:
        left_root = find(left)
        right_root = find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    for entry in drug_entries:
        keys = [llm_report.normalize_drug_key(term) for term in entry.terms]
        keys = [key for key in keys if key]
        if not keys:
            continue
        anchor = keys[0]
        find(anchor)
        for key in keys[1:]:
            union(anchor, key)

    return {key: find(key) for key in parent}


def collapse_equivalent_chembl_drugs(drug_names: Iterable[str], equivalence_groups: dict[str, str]) -> list[str]:
    found: list[str] = []
    seen_groups: set[str] = set()
    for drug_name in drug_names:
        key = llm_report.normalize_drug_key(drug_name)
        group = equivalence_groups.get(key, key)
        if not group or group in seen_groups:
            continue
        seen_groups.add(group)
        found.append(drug_name)
    return found


def dedupe_llm_only_mentions(mentions: Iterable[LlmOnlyMention]) -> list[LlmOnlyMention]:
    found: list[LlmOnlyMention] = []
    seen_keys: set[str] = set()
    for mention in mentions:
        keys = {
            llm_report.normalize_drug_key(mention.drug_name),
            *(llm_report.normalize_drug_key(synonym) for synonym in mention.synonyms),
        }
        keys.discard("")
        if keys & seen_keys:
            continue
        seen_keys.update(keys)
        found.append(mention)
    return found


def build_rows(
    records: list[dict[str, Any]],
    drug_entries: list[title_report.DrugEntry],
    drug_metadata: dict[str, DrugMetadata],
    llm_mentions: dict[str, list[LlmOnlyMention]],
    blocked_drug_keys: set[str] | None = None,
    llm_drug_types: dict[str, dict[str, str]] | None = None,
    target_cancers: dict[str, str] | None = None,
    title_annotations: dict[str, TitleAnnotationContext] | None = None,
) -> list[dict[str, Any]]:
    blocked_drug_keys = blocked_drug_keys or set()
    llm_drug_types = llm_drug_types or {}
    target_cancers = target_cancers or {}
    title_annotations = title_annotations or {}
    patterns = title_report.compile_drug_patterns(drug_entries)
    equivalence_groups = drug_equivalence_groups(drug_entries)
    rows: list[dict[str, Any]] = []
    for record in records:
        meeting_record = meeting_records.from_json_record(record)
        title = meeting_record.title
        if is_late_phase_title(title):
            continue
        record_id = meeting_record.record_id
        author = first_author(record)
        chembl_drugs = collapse_equivalent_chembl_drugs(title_report.find_drugs(title, patterns), equivalence_groups)
        llm_only = dedupe_llm_only_mentions(
            mention
            for mention in llm_mentions.get(record_id, [])
            if is_reportable_llm_only_drug(mention.drug_name, blocked_drug_keys)
        )
        all_llm_only_drugs = "; ".join(unique_names(mention.drug_name for mention in llm_only))
        annotation = title_annotations.get(
            record_id,
            TitleAnnotationContext(target_cancer=target_cancers.get(record_id, "NA")),
        )

        for drug_name in chembl_drugs:
            metadata = drug_metadata.get(drug_name.casefold())
            if not metadata:
                continue
            tier = early_tier_for_phase(metadata.max_phase)
            if not tier:
                continue
            rows.append(
                make_row(
                    record=record,
                    author=author,
                    drug_name=metadata.name,
                    drug_source="chembl",
                    tier=tier[0],
                    reason=tier[1],
                    chembl_id=metadata.chembl_id,
                    chembl_max_phase=metadata.max_phase,
                    drug_type=drug_type_for_name(record_id, metadata.name, llm_drug_types),
                    target_cancer=annotation.target_cancer,
                    author_is_commercial=annotation.author_is_commercial,
                    drug_use_context=annotation.drug_use_context,
                    llm_synonyms="",
                    llm_confidence="",
                    llm_reason="",
                    all_chembl_drugs="; ".join(chembl_drugs),
                    all_llm_only_drugs=all_llm_only_drugs,
                )
            )

        for mention in llm_only:
            rows.append(
                make_row(
                    record=record,
                    author=author,
                    drug_name=mention.drug_name,
                    drug_source="llm_only",
                    tier="not_in_chembl_llm_only",
                    reason="Therapeutic title drug mention identified by LLM but not matched to ChEMBL vocabulary",
                    chembl_id="",
                    chembl_max_phase="",
                    drug_type=mention.drug_type,
                    target_cancer=annotation.target_cancer,
                    author_is_commercial=annotation.author_is_commercial,
                    drug_use_context=annotation.drug_use_context,
                    llm_synonyms="; ".join(mention.synonyms),
                    llm_confidence=mention.confidence,
                    llm_reason=mention.reason,
                    all_chembl_drugs="; ".join(chembl_drugs),
                    all_llm_only_drugs=all_llm_only_drugs,
                )
            )

    rows.sort(key=lambda row: (title_report.abstract_sort_key(row), row["drug_name"].casefold()))
    return rows


def drug_type_for_name(
    record_id: str,
    drug_name: str,
    llm_drug_types: dict[str, dict[str, str]],
) -> str:
    return llm_drug_types.get(record_id, {}).get(llm_report.normalize_drug_key(drug_name), "NA")


def is_reportable_llm_only_drug(name: str, blocked_drug_keys: set[str] | None = None) -> bool:
    cleaned = title_report.clean_cell(name)
    if not cleaned:
        return False
    biology_target_blocklist = vocab.load_biology_target_blocklist(vocab.DEFAULT_BIOLOGY_TARGET_BLOCKLIST)
    if vocab.is_canonical_biology_target(cleaned, biology_target_blocklist):
        return False
    blocked_drug_keys = blocked_drug_keys or set()
    return llm_report.normalize_drug_key(cleaned) not in blocked_drug_keys


def unique_names(names: Iterable[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for name in names:
        cleaned = title_report.clean_cell(name)
        key = llm_report.normalize_drug_key(cleaned)
        if cleaned and key not in seen:
            seen.add(key)
            found.append(cleaned)
    return found


GREEK_LETTER_NAMES = (
    "alpha",
    "beta",
    "gamma",
    "delta",
    "epsilon",
    "zeta",
    "eta",
    "theta",
    "iota",
    "kappa",
    "lambda",
    "mu",
    "nu",
    "xi",
    "omicron",
    "pi",
    "rho",
    "sigma",
    "tau",
    "upsilon",
    "phi",
    "chi",
    "psi",
    "omega",
)
GREEK_UNICODE_NAMES = {
    "α": "alpha",
    "β": "beta",
    "γ": "gamma",
    "δ": "delta",
    "ε": "epsilon",
    "ζ": "zeta",
    "η": "eta",
    "θ": "theta",
    "ι": "iota",
    "κ": "kappa",
    "λ": "lambda",
    "μ": "mu",
    "ν": "nu",
    "ξ": "xi",
    "ο": "omicron",
    "π": "pi",
    "ρ": "rho",
    "σ": "sigma",
    "ς": "sigma",
    "τ": "tau",
    "υ": "upsilon",
    "φ": "phi",
    "χ": "chi",
    "ψ": "psi",
    "ω": "omega",
}


def indefinite_article_for_drug_type(value: str) -> str:
    cleaned = title_report.clean_cell(value)
    first_index = next((index for index, character in enumerate(cleaned) if character.isalnum()), None)
    if first_index is None:
        return "a"

    meaningful = cleaned[first_index:].casefold()
    first_character = meaningful[0]
    if first_character.isdigit():
        return "an" if first_character in {"1", "8"} else "a"

    basis = GREEK_UNICODE_NAMES.get(first_character)
    if basis is None:
        basis = next((name for name in GREEK_LETTER_NAMES if meaningful.startswith(name)), first_character)
    return "an" if basis[0] in {"a", "e", "i", "o", "u"} else "a"


def display_drug_type(value: str | None) -> str:
    cleaned = title_report.clean_cell(value)
    if not cleaned or cleaned.casefold() == "na":
        cleaned = "investigational agent"
    return f"{indefinite_article_for_drug_type(cleaned)} {cleaned}"


def display_target_cancer(value: str | None) -> str:
    cleaned = title_report.clean_cell(value)
    if not cleaned or cleaned.casefold() == "na":
        return "cancer"
    if cleaned.casefold() == "solid tumor":
        return "solid tumors"
    return cleaned


def make_row(
    *,
    record: dict[str, Any],
    author: dict[str, str],
    drug_name: str,
    drug_source: str,
    tier: str,
    reason: str,
    chembl_id: str,
    chembl_max_phase: str,
    drug_type: str,
    target_cancer: str,
    author_is_commercial: bool,
    drug_use_context: str,
    llm_synonyms: str,
    llm_confidence: str,
    llm_reason: str,
    all_chembl_drugs: str,
    all_llm_only_drugs: str,
) -> dict[str, Any]:
    meeting_record = meeting_records.from_json_record(record)
    country, country_iso3, country_source = infer_author_country(author)
    first_author_last_first = author_last_first(author["name"])
    return {
        "last_name": last_name_from_last_first(first_author_last_first),
        "first_author_last_first": first_author_last_first,
        "paste_into_citeline": paste_into_citeline_name(author["name"]),
        "first_author": author["name"],
        "first_author_city": author["city"],
        "first_author_affiliation": author["affiliation"],
        "first_author_location": author["location"],
        "first_author_country": country,
        "first_author_country_iso3": country_iso3,
        "first_author_country_source": country_source,
        "drug_name": drug_name,
        "drug_source": drug_source,
        "early_development_tier": tier,
        "early_development_reason": reason,
        "chembl_id": chembl_id,
        "chembl_max_phase": chembl_max_phase,
        "drug_type": display_drug_type(drug_type),
        "target_cancer": display_target_cancer(target_cancer),
        "author_is_commercial": bool(author_is_commercial),
        "drug_use_context": llm_report.clean_drug_use_context(drug_use_context),
        "llm_synonyms": llm_synonyms,
        "llm_confidence": llm_confidence,
        "llm_reason": llm_reason,
        "abstract_number": meeting_record.abstract_number,
        "title": meeting_record.title,
        "record_id": meeting_record.record_id,
        "source_url": meeting_record.url,
        "journal_citation": meeting_record.journal_citation,
        "all_chembl_drugs": all_chembl_drugs,
        "all_llm_only_drugs": all_llm_only_drugs,
    }


def write_xlsx(rows: list[dict[str, Any]], path: Path) -> None:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        raise RuntimeError("openpyxl is required. Install with: .venv/bin/pip install -r requirements.txt") from exc

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Early drug authors"
    sheet.append(REPORT_COLUMNS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append([excel_safe_value(row[column]) for column in REPORT_COLUMNS])

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    widths_by_column = {
        "last_name": 20,
        "first_author_last_first": 26,
        "paste_into_citeline": 26,
        "first_author_country": 22,
        "first_author_city": 22,
        "first_author_affiliation": 45,
        "first_author_location": 30,
        "author_is_commercial": 18,
        "drug_name": 28,
        "drug_type": 28,
        "drug_use_context": 20,
        "target_cancer": 26,
        "abstract_number": 16,
        "title": 80,
        "first_author": 26,
        "first_author_country_iso3": 15,
        "first_author_country_source": 25,
        "drug_source": 15,
        "early_development_tier": 26,
        "early_development_reason": 55,
        "chembl_id": 18,
        "chembl_max_phase": 14,
        "llm_synonyms": 30,
        "llm_confidence": 16,
        "llm_reason": 55,
        "record_id": 18,
        "source_url": 45,
        "journal_citation": 38,
        "all_chembl_drugs": 45,
        "all_llm_only_drugs": 45,
    }
    for index, column_name in enumerate(REPORT_COLUMNS, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = widths_by_column[column_name]

    diagnostic_start = len(OUTREACH_COLUMNS) + 1
    diagnostic_end = len(REPORT_COLUMNS)
    if diagnostic_start <= diagnostic_end:
        start_letter = get_column_letter(diagnostic_start)
        end_letter = get_column_letter(diagnostic_end)
        collapsed_letter = get_column_letter(diagnostic_end + 1)
        sheet.column_dimensions.group(start_letter, end_letter, outline_level=1, hidden=True)
        sheet.column_dimensions[collapsed_letter].collapsed = True
        sheet.sheet_properties.outlinePr.summaryRight = True

    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            alignment = copy.copy(cell.alignment)
            alignment.wrap_text = True
            alignment.vertical = "top"
            cell.alignment = alignment
    excel_formatting.set_standard_row_heights(sheet)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def excel_safe_value(value: Any | None) -> Any:
    if value is None:
        return ""
    if isinstance(value, (bool, int, float)):
        return value
    return title_report.clean_cell(value)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Meeting JSONL input file")
    parser.add_argument("--drug-db", type=Path, required=True, help="Expanded ChEMBL SQLite drug vocabulary")
    parser.add_argument("--llm-db", type=Path, required=True, help="LLM analysis SQLite database")
    parser.add_argument("--run-id", type=int, help="LLM run_id to use; defaults to latest run")
    parser.add_argument(
        "--drug-blocklist",
        type=Path,
        default=vocab.DEFAULT_DRUG_BLOCKLIST,
        help="TSV of whole compounds/names to suppress from ChEMBL and LLM-only matching",
    )
    parser.add_argument("--out", type=Path, required=True, help="Output .xlsx workbook path")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        records = title_report.read_jsonl(args.input)
        drug_entries = title_report.load_drugs_from_sqlite(args.drug_db)
        drug_metadata = load_drug_metadata(args.drug_db)
        blocked_drug_keys = load_blocked_drug_keys(args.drug_db, args.drug_blocklist)
        run_id = args.run_id or latest_run_id(args.llm_db)
        llm_mentions = load_llm_only_mentions(args.llm_db, run_id, blocked_drug_keys)
        llm_drug_types = load_llm_drug_types(args.llm_db, run_id)
        title_annotations = load_title_annotation_contexts(args.llm_db, run_id)
        rows = build_rows(
            records=records,
            drug_entries=drug_entries,
            drug_metadata=drug_metadata,
            llm_mentions=llm_mentions,
            blocked_drug_keys=blocked_drug_keys,
            llm_drug_types=llm_drug_types,
            title_annotations=title_annotations,
        )
        write_xlsx(rows, args.out)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {len(rows)} early-development author rows to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
