"""Reusable high-precision investigator matching helpers."""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterable

try:
    import pycountry
except ImportError:  # pragma: no cover - requirements include pycountry.
    pycountry = None


COUNTRY_ALIASES = {
    "hong kong": "HKG",
    "south korea": "KOR",
    "taiwan, china": "TWN",
    "uk": "GBR",
    "u.k.": "GBR",
    "united kingdom": "GBR",
    "usa": "USA",
    "u.s.": "USA",
    "u.s.a.": "USA",
    "united states": "USA",
    "united states of america": "USA",
    "canada": "CAN",
}

INSTITUTION_STOPWORDS = {
    "and",
    "at",
    "center",
    "centre",
    "clinic",
    "clinical",
    "comprehensive",
    "department",
    "division",
    "faculty",
    "for",
    "foundation",
    "health",
    "hospital",
    "institute",
    "medical",
    "medicine",
    "memorial",
    "of",
    "oncology",
    "research",
    "school",
    "service",
    "the",
    "university",
}

SUBDIVISION_ALIASES = {
    "USA": {
        "texas": "TX",
        "california": "CA",
        "new york": "NY",
        "pennsylvania": "PA",
        "massachusetts": "MA",
        "florida": "FL",
        "illinois": "IL",
        "north carolina": "NC",
        "ohio": "OH",
        "washington": "WA",
        "georgia": "GA",
        "maryland": "MD",
        "michigan": "MI",
        "new jersey": "NJ",
        "tennessee": "TN",
    },
    "CAN": {
        "alberta": "AB",
        "british columbia": "BC",
        "manitoba": "MB",
        "new brunswick": "NB",
        "newfoundland and labrador": "NL",
        "nova scotia": "NS",
        "ontario": "ON",
        "prince edward island": "PE",
        "quebec": "QC",
        "saskatchewan": "SK",
        "northwest territories": "NT",
        "nunavut": "NU",
        "yukon": "YT",
    },
}

CREDENTIAL_TOKENS = {
    "bpharm",
    "do",
    "facp",
    "fasco",
    "mbbs",
    "md",
    "mph",
    "ms",
    "pharmd",
    "phd",
    "rn",
}


@dataclass(frozen=True)
class QueryInvestigator:
    name: str
    country: str = ""
    affiliation: str = ""
    location: str = ""
    subdivision: str = ""


@dataclass(frozen=True)
class SourceInvestigator:
    source_name: str
    email: str = ""
    country: str = ""
    subdivision: str = ""
    city: str = ""
    organizations: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MatchDecision:
    status: str
    selected: SourceInvestigator | None
    candidates: tuple[SourceInvestigator, ...]
    reason: str
    warnings: tuple[str, ...] = ()


def clean_cell(value: Any) -> str:
    return str(value or "").strip()


def normalize_person_name(value: str) -> str:
    value = clean_cell(value)
    if "," in value:
        parts = [part.strip() for part in value.split(",") if part.strip()]
        if len(parts) >= 2 and all(is_credential_text(part) for part in parts[1:]):
            value = parts[0]
        else:
            left, right = value.split(",", 1)
            value = f"{right.strip()} {left.strip()}"
    value = strip_accents(value)
    value = re.sub(r"[^A-Za-z0-9]+", " ", value)
    tokens = [token for token in value.casefold().split() if token not in CREDENTIAL_TOKENS]
    return " ".join(tokens)


def is_credential_text(value: str) -> bool:
    tokens = re.findall(r"[A-Za-z0-9]+", strip_accents(value).casefold())
    return bool(tokens) and all(token in CREDENTIAL_TOKENS for token in tokens)


def compact_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", normalize_person_name(value))


def citeline_name_variant(value: str) -> str:
    normalized = normalize_person_name(value)
    tokens = normalized.split()
    if len(tokens) < 3:
        return display_name_from_tokens(tokens)
    if contains_compound_surname_particle(tokens):
        return display_name_from_tokens(tokens)
    return display_name_from_tokens([tokens[0], tokens[1][0], tokens[-1]])


def citeline_compact_key(value: str) -> str:
    return compact_key(citeline_name_variant(value))


def display_name_from_tokens(tokens: Iterable[str]) -> str:
    return " ".join(token.upper() if len(token) == 1 else token.capitalize() for token in tokens)


def contains_compound_surname_particle(tokens: list[str]) -> bool:
    return any(token in {"da", "de", "del", "der", "di", "la", "le", "van", "von"} for token in tokens[1:-1])


def requires_context_name_match(record: SourceInvestigator) -> bool:
    return bool(record.metadata.get("name_key_requires_context"))


def match_investigator(
    query: QueryInvestigator,
    records_by_name: dict[str, list[SourceInvestigator]],
    source_warnings: Iterable[str] = (),
) -> MatchDecision:
    warning_values = unique_strings(source_warnings)
    if "missing_source_name_fields" in warning_values:
        return MatchDecision(
            "source_missing_name_fields", None, (), "missing_source_name_fields", tuple(warning_values)
        )

    candidates = tuple(records_by_name.get(compact_key(query.name), []))
    if not candidates:
        return MatchDecision("no_match", None, (), "no_name_match", tuple(warning_values))
    if len(candidates) == 1 and not requires_context_name_match(candidates[0]):
        return decision_for_selected(candidates[0], candidates, "unique_name", tuple(warning_values))

    remaining = list(candidates)
    country_key = normalize_country(query.country)
    if country_key and "missing_source_country" not in warning_values:
        if not any(clean_cell(record.country) for record in remaining):
            warning_values.append("missing_source_country")
        else:
            country_matches = [record for record in remaining if countries_match(query.country, record.country)]
            if len(country_matches) == 1:
                return decision_for_selected(country_matches[0], candidates, "country_unique", tuple(warning_values))
            if len(country_matches) > 1:
                remaining = country_matches
            else:
                return MatchDecision("multiple_matches", None, candidates, "country_mismatch", tuple(warning_values))

    query_subdivision = query.subdivision or infer_subdivision(query.location, query.country) or infer_subdivision(
        query.affiliation, query.country
    )
    if query_subdivision and "missing_source_subdivision" not in warning_values:
        if not any(clean_cell(record.subdivision) for record in remaining):
            warning_values.append("missing_source_subdivision")
        else:
            subdivision_matches = [
                record
                for record in remaining
                if subdivisions_match(query_subdivision, record.subdivision, query.country or record.country)
            ]
            if len(subdivision_matches) == 1:
                return decision_for_selected(
                    subdivision_matches[0], candidates, "country_state_unique", tuple(warning_values)
                )
            if len(subdivision_matches) > 1:
                remaining = subdivision_matches
            elif country_key:
                return MatchDecision(
                    "multiple_matches", None, candidates, "subdivision_mismatch", tuple(warning_values)
                )

    if query.affiliation and "missing_source_organization" not in warning_values:
        if not any(record.organizations for record in remaining):
            warning_values.append("missing_source_organization")
        else:
            scored = sorted(
                ((institution_score(query.affiliation, record.organizations), record) for record in remaining),
                key=lambda item: item[0],
                reverse=True,
            )
            if scored and scored[0][0] >= 0.76:
                next_score = scored[1][0] if len(scored) > 1 else 0.0
                if scored[0][0] - next_score >= 0.12:
                    return decision_for_selected(scored[0][1], candidates, "institution_unique", tuple(warning_values))

    return MatchDecision("multiple_matches", None, candidates, "ambiguous_after_location", tuple(warning_values))


def decision_for_selected(
    selected: SourceInvestigator,
    candidates: Iterable[SourceInvestigator],
    reason: str,
    warnings: tuple[str, ...],
) -> MatchDecision:
    status = "matched_email" if selected.email else "matched_no_email"
    return MatchDecision(status, selected, tuple(candidates), reason, warnings)


def countries_match(left: str, right: str) -> bool:
    left_key = normalize_country(left)
    right_key = normalize_country(right)
    return bool(left_key and right_key and left_key == right_key)


def normalize_country(value: str) -> str:
    cleaned = clean_cell(value)
    if not cleaned:
        return ""
    key = cleaned.casefold().strip(".")
    if key in COUNTRY_ALIASES:
        return COUNTRY_ALIASES[key]
    if pycountry is None:
        return key
    try:
        return pycountry.countries.lookup(cleaned).alpha_3
    except LookupError:
        return key


def infer_subdivision(affiliation: str, country: str) -> str:
    country_key = normalize_country(country)
    if country_key not in {"USA", "CAN"}:
        return ""
    normalized = normalize_text(affiliation)
    aliases = subdivision_aliases(country_key)
    code_values = set(aliases.values())
    for name, code in sorted(aliases.items(), key=lambda item: len(item[0]), reverse=True):
        if name.upper() in code_values:
            continue
        if re.search(rf"\b{re.escape(name)}\b", normalized):
            return code
    parts = [normalize_text(part) for part in clean_cell(affiliation).split(",")]
    for code in code_values:
        if code.casefold() in parts:
            return code
    return ""


def subdivisions_match(left: str, right: str, country: str) -> bool:
    country_key = normalize_country(country)
    return bool(normalize_subdivision(left, country_key) and normalize_subdivision(left, country_key) == normalize_subdivision(right, country_key))


def normalize_subdivision(value: str, country_key: str) -> str:
    cleaned = clean_cell(value)
    if not cleaned:
        return ""
    normalized = normalize_text(cleaned)
    aliases = subdivision_aliases(country_key)
    if normalized in aliases:
        return aliases[normalized]
    upper = re.sub(r"[^A-Za-z]", "", cleaned).upper()
    if upper in set(aliases.values()):
        return upper
    return normalized.upper()


def subdivision_aliases(country_key: str) -> dict[str, str]:
    aliases = dict(SUBDIVISION_ALIASES.get(country_key, {}))
    if pycountry is not None and country_key in {"USA", "CAN"}:
        country_code = "US" if country_key == "USA" else "CA"
        for subdivision in pycountry.subdivisions.get(country_code=country_code):
            code = subdivision.code.split("-")[-1].upper()
            aliases[normalize_text(subdivision.name)] = code
            aliases[code.casefold()] = code
    return aliases


def institution_score(query_affiliation: str, organizations: Iterable[str]) -> float:
    query_text = normalize_institution(query_affiliation)
    if not query_text:
        return 0.0
    best = 0.0
    for organization in organizations:
        for part in split_organization_values(organization):
            candidate = normalize_institution(part)
            if not candidate:
                continue
            score = difflib.SequenceMatcher(None, query_text, candidate).ratio()
            query_tokens = set(query_text.split())
            candidate_tokens = set(candidate.split())
            if query_tokens and candidate_tokens:
                overlap = len(query_tokens & candidate_tokens) / len(query_tokens | candidate_tokens)
                score = max(score, overlap)
            best = max(best, score)
    return best


def split_organization_values(value: str) -> list[str]:
    return [part.strip() for part in re.split(r";|\|", clean_cell(value)) if part.strip()]


def normalize_institution(value: str) -> str:
    normalized = normalize_text(value)
    normalized = re.sub(r"\([^)]*\)", " ", normalized)
    tokens = [token for token in normalized.split() if token not in INSTITUTION_STOPWORDS]
    return " ".join(tokens)


def normalize_text(value: str) -> str:
    value = strip_accents(clean_cell(value))
    value = value.casefold().replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def strip_accents(value: str) -> str:
    value = unicodedata.normalize("NFKD", value)
    return "".join(character for character in value if not unicodedata.combining(character))


def unique_strings(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    found: list[str] = []
    for value in values:
        cleaned = clean_cell(value)
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        found.append(cleaned)
    return found
