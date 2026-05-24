#!/usr/bin/env python3
"""Build a cancer-focused drug vocabulary from ChEMBL.

SQLite is the canonical output. A TSV export can also be written for inspection,
manual experiments, and compatibility with tools/title_drug_report.py's
lightweight CSV/TSV input path.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable


CHEMBL_API_BASE = "https://www.ebi.ac.uk/chembl/api/data"
OLS_API_BASE = "https://www.ebi.ac.uk/ols4/api"
DEFAULT_USER_AGENT = (
    "ASCO abstract research script/0.1 "
    "(courteous academic collection; contact: local user)"
)

OUTPUT_COLUMNS = [
    "name",
    "aliases",
    "chembl_id",
    "max_phase",
    "indication_count",
    "indication_terms",
]

DEFAULT_DRUG_BLOCKLIST = Path("resources/drug_blocklist.tsv")
DEFAULT_BIOLOGY_TARGET_BLOCKLIST = Path("resources/biology_target_blocklist.txt")
DEFAULT_COMMON_WORD_ZIPF_CUTOFF = 3.5

CANCER_ROOT_IDS = {
    "EFO:0000311",
    "EFO_0000311",
    "MONDO:0004992",
    "MONDO_0004992",
}

CANCER_KEYWORD_RE = re.compile(
    r"\b("
    r"cancer|neoplasm|neoplastic|tumou?r|carcinoma|sarcoma|leuka?emia|"
    r"lymphoma|myeloma|melanoma|blastoma|glioma|glioblastoma|mesothelioma|"
    r"malignan(?:t|cy)|metasta(?:sis|tic)|adenocarcinoma"
    r")\b",
    re.IGNORECASE,
)

AMBIGUOUS_SHORT_ALIASES = {
    "ad",
    "ai",
    "ak",
    "aml",
    "apc",
    "bc",
    "cll",
    "cm",
    "cml",
    "crc",
    "dc",
    "dlbcl",
    "er",
    "fl",
    "gc",
    "gej",
    "hcc",
    "hl",
    "hr",
    "it",
    "iv",
    "mm",
    "mrd",
    "ns",
    "nsclc",
    "os",
    "pd",
    "pr",
    "rcc",
    "sclc",
    "tnbc",
}

REGULATORY_SYNONYM_TYPES = {
    "ATC",
    "BAN",
    "FDA",
    "INN",
    "JAN",
    "MERCK_INDEX",
    "USAN",
    "USP",
}

DRUG_LIKE_SUFFIX_RE = re.compile(
    r"(mab|nib|tinib|ciclib|parib|platin|taxel|lukast|lukast|conazole|cycline|"
    r"mycin|rubicin|citabine|mustine|statin|pril|sartan|olol|caine|azole|"
    r"vir|navir|gravir|lukast|ximab|zumab|tuzumab|limab)$",
    re.IGNORECASE,
)

BIOLOGY_PHRASE_RE = re.compile(
    r"\b("
    r"growth factor|"
    r"receptor|"
    r"ligand|"
    r"protein|"
    r"antigen|"
    r"cytokine|"
    r"interleukin|"
    r"hormone|"
    r"enzyme|"
    r"fusion protein|"
    r"glycoprotein"
    r")\b",
    re.IGNORECASE,
)

INTERLEUKIN_ABBREVIATION_RE = re.compile(r"^il[-\s]?\d+[a-z]?$", re.IGNORECASE)


@dataclass(frozen=True)
class AliasRecord:
    alias: str
    syn_type: str = ""
    include_for_matching: bool = True
    exclusion_reason: str = ""
    english_zipf: float | None = None


@dataclass(frozen=True)
class HttpClient:
    cache_dir: Path
    delay: float = 0.25
    jitter: float = 0.0
    refresh_cache: bool = False
    user_agent: str = DEFAULT_USER_AGENT
    retries: int = 3
    retry_backoff: float = 5.0

    def get_json(self, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        full_url = build_url(url, params)
        cache_path = self.cache_dir / f"{stable_hash(full_url)}.json"
        if cache_path.exists() and not self.refresh_cache:
            return json.loads(cache_path.read_text(encoding="utf-8"))

        for attempt in range(self.retries + 1):
            polite_sleep(self.delay if attempt == 0 else self.retry_backoff * attempt, self.jitter)
            request = urllib.request.Request(full_url, headers={"User-Agent": self.user_agent})
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    payload = response.read().decode("utf-8")
                data = json.loads(payload)
                break
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", "replace")
                if exc.code not in {429, 500, 502, 503, 504} or attempt >= self.retries:
                    raise RuntimeError(f"HTTP {exc.code} for {full_url}: {body[:500]}") from exc
                print(f"HTTP {exc.code}; retrying attempt {attempt + 1}/{self.retries}", file=sys.stderr)
            except urllib.error.URLError as exc:
                if attempt >= self.retries:
                    raise RuntimeError(f"Network error for {full_url}: {exc}") from exc
                print(f"Network error; retrying attempt {attempt + 1}/{self.retries}: {exc}", file=sys.stderr)

        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return data


@dataclass
class VocabularyRow:
    chembl_id: str
    name: str
    aliases: list[AliasRecord]
    max_phase: str
    indications: list[dict[str, Any]] = field(default_factory=list)
    include_for_matching: bool = True
    exclusion_reason: str = ""

    @property
    def indication_count(self) -> int:
        return len({indication_key(indication) for indication in self.indications})

    @property
    def indication_terms(self) -> set[str]:
        return {indication_label(indication) for indication in self.indications}

    @property
    def matching_aliases(self) -> list[str]:
        if not self.include_for_matching:
            return []
        return [record.alias for record in self.aliases if record.include_for_matching]


@dataclass(frozen=True)
class BiologyTargetBlocklist:
    prefixes: tuple[str, ...] = ()
    exact: tuple[str, ...] = ()


def build_url(url: str, params: dict[str, Any] | None = None) -> str:
    if not params:
        return url
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{urllib.parse.urlencode(params, doseq=True)}"


def double_urlencode(value: str) -> str:
    return urllib.parse.quote(urllib.parse.quote(value, safe=""), safe="")


def stable_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]


def polite_sleep(delay: float, jitter: float) -> None:
    seconds = max(0.0, delay + random.uniform(0, max(0.0, jitter)))
    if seconds:
        time.sleep(seconds)


def format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h{minutes:02d}m{sec:02d}s"
    if minutes:
        return f"{minutes}m{sec:02d}s"
    return f"{sec}s"


def progress_line(label: str, current: int, total: int | None = None, start_time: float | None = None) -> str:
    pieces = [label]
    if total:
        pieces.append(f"{current}/{total} ({current / total:.1%})")
    else:
        pieces.append(str(current))
    if start_time is not None:
        elapsed = time.monotonic() - start_time
        pieces.append(f"elapsed {format_duration(elapsed)}")
        if total and current:
            remaining = (elapsed / current) * max(0, total - current)
            pieces.append(f"eta {format_duration(remaining)}")
    return "; ".join(pieces)


def clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def normalized_id(value: Any) -> str:
    return clean_text(value).replace("_", ":").upper()


def compact_id(value: Any) -> str:
    return clean_text(value).replace(":", "_").upper()


def is_cancer_indication(indication: dict[str, Any], cancer_ids: set[str]) -> bool:
    ids = {
        normalized_id(indication.get("efo_id")),
        compact_id(indication.get("efo_id")),
        normalized_id(indication.get("mesh_id")),
        compact_id(indication.get("mesh_id")),
    }
    if any(item and item in cancer_ids for item in ids):
        return True

    labels = [
        indication.get("efo_term"),
        indication.get("mesh_heading"),
        indication.get("max_phase_for_ind"),
    ]
    for label in labels:
        if CANCER_KEYWORD_RE.search(clean_text(label)):
            return True
    return False


def indication_label(indication: dict[str, Any]) -> str:
    for key in ("efo_term", "mesh_heading"):
        value = clean_text(indication.get(key))
        if value:
            return value
    for key in ("efo_id", "mesh_id"):
        value = clean_text(indication.get(key))
        if value:
            return value
    return "unknown indication"


def indication_key(indication: dict[str, Any]) -> str:
    parts = [
        clean_text(indication.get("efo_id")).casefold(),
        clean_text(indication.get("mesh_id")).casefold(),
        indication_label(indication).casefold(),
    ]
    return stable_hash("|".join(parts))


def iter_paginated(
    client: HttpClient,
    url: str,
    result_key: str,
    params: dict[str, Any] | None = None,
    limit: int | None = None,
) -> Iterable[dict[str, Any]]:
    seen = 0
    next_url: str | None = url
    next_params = params or {}
    while next_url:
        current_url = next_url
        data = client.get_json(next_url, next_params)
        next_params = {}
        for item in page_items(data, result_key):
            yield item
            seen += 1
            if limit is not None and seen >= limit:
                return
        next_url = next_page_url(data, current_url)


def page_items(data: dict[str, Any], result_key: str) -> list[dict[str, Any]]:
    value = data.get(result_key)
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if result_key == "_embedded" and isinstance(value, dict):
        items: list[dict[str, Any]] = []
        for embedded in value.values():
            if isinstance(embedded, list):
                items.extend(item for item in embedded if isinstance(item, dict))
        return items
    return []


def next_page_url(data: dict[str, Any], current_url: str) -> str | None:
    page_meta_next = (data.get("page_meta") or {}).get("next")
    if page_meta_next:
        return urllib.parse.urljoin(current_url, page_meta_next)
    links_next = (data.get("_links") or {}).get("next") or {}
    if isinstance(links_next, dict):
        href = links_next.get("href")
        if href:
            return urllib.parse.urljoin(current_url, href)
    return None


def fetch_ols_cancer_ids(client: HttpClient) -> set[str]:
    """Best-effort OLS expansion of cancer roots.

    ChEMBL indications are not perfectly homogeneous, so this intentionally
    falls back to roots plus keyword matching when OLS shape changes.
    """

    ids = {normalized_id(value) for value in CANCER_ROOT_IDS} | {compact_id(value) for value in CANCER_ROOT_IDS}
    descendants_url = f"{OLS_API_BASE}/ontologies/efo/terms/{double_urlencode('http://www.ebi.ac.uk/efo/EFO_0000311')}/descendants"
    print("Fetching OLS cancer descendant terms...", file=sys.stderr)
    count = 0
    try:
        for term in iter_paginated(client, descendants_url, "_embedded", params={"size": 500}):
            add_ols_term_ids(term, ids)
            count += 1
    except Exception as exc:  # noqa: BLE001 - OLS is a convenience seed, not a hard dependency.
        print(f"Warning: OLS cancer descendant lookup failed; using keyword fallback only ({exc})", file=sys.stderr)
    print(f"Collected {len(ids)} cancer ontology IDs from {count} OLS descendant terms/root seeds", file=sys.stderr)
    return ids


def add_ols_term_ids(term: dict[str, Any], ids: set[str]) -> None:
    for key in ("obo_id", "short_form", "curie"):
        value = clean_text(term.get(key))
        if value:
            ids.add(normalized_id(value))
            ids.add(compact_id(value))
    iri = clean_text(term.get("iri"))
    match = re.search(r"/(EFO_\d+)$", iri)
    if match:
        ids.add(normalized_id(match.group(1)))
        ids.add(compact_id(match.group(1)))


def collect_cancer_indications(
    client: HttpClient,
    cancer_ids: set[str],
    limit: int | None = None,
    include_all_phases: bool = False,
) -> dict[str, list[dict[str, Any]]]:
    indications_by_molecule: dict[str, list[dict[str, Any]]] = {}
    seen_by_molecule: dict[str, set[str]] = {}
    params = {"format": "json", "limit": 1000}
    records = iter_paginated(client, f"{CHEMBL_API_BASE}/drug_indication.json", "drug_indications", params=params, limit=limit)
    start_time = time.monotonic()
    scanned = 0
    matched = 0
    print("Scanning ChEMBL drug indications for cancer-related records...", file=sys.stderr)
    for indication in records:
        scanned += 1
        if scanned % 1000 == 0:
            print(
                f"  indications scanned {scanned}; matched {matched}; drugs {len(indications_by_molecule)}; "
                f"elapsed {format_duration(time.monotonic() - start_time)}",
                file=sys.stderr,
            )
        chembl_id = clean_text(indication.get("molecule_chembl_id"))
        if not chembl_id:
            continue
        if not include_all_phases and not has_development_metadata(indication):
            continue
        if not is_cancer_indication(indication, cancer_ids):
            continue
        matched += 1
        key = indication_key(indication)
        if key in seen_by_molecule.setdefault(chembl_id, set()):
            continue
        seen_by_molecule[chembl_id].add(key)
        indications_by_molecule.setdefault(chembl_id, []).append(indication)
    print(
        f"Finished indication scan: scanned {scanned}, matched {matched}, selected {len(indications_by_molecule)} drugs "
        f"in {format_duration(time.monotonic() - start_time)}",
        file=sys.stderr,
    )
    return indications_by_molecule


def has_development_metadata(indication: dict[str, Any]) -> bool:
    return bool(clean_text(indication.get("max_phase_for_ind")))


def fetch_molecule(client: HttpClient, chembl_id: str) -> dict[str, Any]:
    return client.get_json(f"{CHEMBL_API_BASE}/molecule/{urllib.parse.quote(chembl_id)}.json", {"format": "json"})


def fetch_mechanisms(client: HttpClient, chembl_id: str) -> list[dict[str, Any]]:
    url = f"{CHEMBL_API_BASE}/mechanism.json"
    params = {"format": "json", "limit": 1000, "molecule_chembl_id": chembl_id}
    return list(iter_paginated(client, url, "mechanisms", params=params))


def fetch_target(client: HttpClient, target_chembl_id: str) -> dict[str, Any]:
    return client.get_json(f"{CHEMBL_API_BASE}/target/{urllib.parse.quote(target_chembl_id)}.json", {"format": "json"})


def build_vocabulary_row(
    chembl_id: str,
    molecule: dict[str, Any],
    indications: Iterable[dict[str, Any]],
    drug_blocklist: dict[str, str] | None = None,
    biology_target_blocklist: BiologyTargetBlocklist | None = None,
    common_word_zipf_cutoff: float = DEFAULT_COMMON_WORD_ZIPF_CUTOFF,
) -> VocabularyRow | None:
    name = clean_text(molecule.get("pref_name")) or chembl_id
    drug_blocklist = drug_blocklist or {}
    drug_exclusion_reason = drug_blocklist.get(chembl_id.casefold()) or drug_blocklist.get(name.casefold()) or ""
    if not drug_exclusion_reason and is_canonical_biology_target(name, biology_target_blocklist):
        drug_exclusion_reason = "canonical biology target"
    synonyms = molecule.get("molecule_synonyms") or []
    aliases = clean_aliases(
        extract_synonyms(synonyms),
        canonical_name=name,
        biology_target_blocklist=biology_target_blocklist,
        common_word_zipf_cutoff=common_word_zipf_cutoff,
    )
    max_phase = clean_text(molecule.get("max_phase"))
    return VocabularyRow(
        chembl_id=chembl_id,
        name=name,
        aliases=aliases,
        max_phase=max_phase,
        indications=list(indications),
        include_for_matching=not drug_exclusion_reason,
        exclusion_reason=drug_exclusion_reason,
    )


def extract_synonyms(synonyms: Iterable[dict[str, Any]]) -> list[AliasRecord]:
    values: list[AliasRecord] = []
    for synonym in synonyms:
        value = clean_text(synonym.get("molecule_synonym") or synonym.get("synonyms") or synonym.get("synonym"))
        if value:
            values.append(AliasRecord(alias=value, syn_type=clean_text(synonym.get("syn_type"))))
    return values


def clean_aliases(
    values: Iterable[str | AliasRecord],
    canonical_name: str,
    biology_target_blocklist: BiologyTargetBlocklist | None = None,
    common_word_zipf_cutoff: float = DEFAULT_COMMON_WORD_ZIPF_CUTOFF,
) -> list[AliasRecord]:
    canonical_key = canonical_name.casefold()
    aliases: list[AliasRecord] = []
    seen: set[str] = set()
    for value in values:
        source = value if isinstance(value, AliasRecord) else AliasRecord(alias=clean_text(value))
        alias = clean_text(source.alias)
        if not alias:
            continue
        key = alias.casefold()
        if key == canonical_key or key in seen:
            continue
        exclusion_reason, english_zipf = alias_exclusion(
            alias,
            source.syn_type,
            biology_target_blocklist,
            common_word_zipf_cutoff,
        )
        seen.add(key)
        aliases.append(
            AliasRecord(
                alias=alias,
                syn_type=source.syn_type,
                include_for_matching=not exclusion_reason,
                exclusion_reason=exclusion_reason,
                english_zipf=english_zipf,
            )
        )
    aliases.sort(key=lambda item: (item.alias.casefold(), item.alias))
    return aliases


def is_ambiguous_alias(alias: str) -> bool:
    reason, _ = alias_exclusion(
        alias,
        syn_type="",
        biology_target_blocklist=None,
        common_word_zipf_cutoff=DEFAULT_COMMON_WORD_ZIPF_CUTOFF,
    )
    return bool(reason)


def alias_exclusion(
    alias: str,
    syn_type: str,
    biology_target_blocklist: BiologyTargetBlocklist | None,
    common_word_zipf_cutoff: float,
) -> tuple[str, float | None]:
    compact = re.sub(r"[^A-Za-z0-9]", "", alias)
    key = compact.casefold()
    if key in AMBIGUOUS_SHORT_ALIASES:
        return "ambiguous short alias", None
    if len(compact) < 4 and not any(char.isdigit() for char in compact):
        return "short alias without digits", None
    if is_biology_target_alias(alias, biology_target_blocklist):
        return "biology target alias", None
    if is_biology_phrase_alias(alias, syn_type):
        return "biology phrase alias", None
    if is_plain_single_word(alias) and not is_drug_like_alias(alias, syn_type):
        english_zipf = common_english_zipf(alias)
        if english_zipf >= common_word_zipf_cutoff:
            return f"common English word, zipf={english_zipf:.2f}", english_zipf
        return "", english_zipf
    return "", None


def is_biology_phrase_alias(alias: str, syn_type: str) -> bool:
    if syn_type.upper() != "OTHER":
        return False
    if is_drug_like_alias(alias, syn_type):
        return False
    return bool(BIOLOGY_PHRASE_RE.search(alias))


def is_canonical_biology_target(
    value: str,
    biology_target_blocklist: BiologyTargetBlocklist | None = None,
) -> bool:
    return is_biology_target_term(value, biology_target_blocklist)


def is_biology_target_alias(
    value: str,
    biology_target_blocklist: BiologyTargetBlocklist | None = None,
) -> bool:
    return is_biology_target_term(value, biology_target_blocklist)


def is_biology_target_term(
    value: str,
    biology_target_blocklist: BiologyTargetBlocklist | None = None,
) -> bool:
    normalized = normalize_biology_target_prefix(value)
    compact = normalize_biology_target_exact(value)
    if not normalized:
        return False
    if INTERLEUKIN_ABBREVIATION_RE.fullmatch(clean_text(value)):
        return True
    blocklist = biology_target_blocklist or load_biology_target_blocklist(DEFAULT_BIOLOGY_TARGET_BLOCKLIST)
    if compact in blocklist.exact:
        return True
    return any(normalized.startswith(prefix) for prefix in blocklist.prefixes)


def normalize_biology_target_prefix(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", clean_text(value).casefold()).strip()


def normalize_biology_target_exact(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", clean_text(value).casefold())


def is_drug_like_alias(alias: str, syn_type: str) -> bool:
    normalized_type = syn_type.upper()
    if normalized_type in REGULATORY_SYNONYM_TYPES or normalized_type.startswith("INN"):
        return True
    if any(char.isdigit() for char in alias):
        return True
    if re.search(r"[-/.:]", alias):
        return True
    compact = re.sub(r"[^A-Za-z]", "", alias)
    if DRUG_LIKE_SUFFIX_RE.search(compact):
        return True
    return False


def is_plain_single_word(alias: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z]+", alias))


def common_english_zipf(alias: str) -> float:
    try:
        from wordfreq import zipf_frequency
    except ImportError as exc:
        raise RuntimeError("wordfreq is required. Install with: .venv/bin/pip install -r requirements.txt") from exc
    return float(zipf_frequency(alias, "en"))


def load_biology_target_blocklist(path: Path | None) -> BiologyTargetBlocklist:
    if path is None or not path.exists():
        return BiologyTargetBlocklist()
    prefixes: list[str] = []
    exact: list[str] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            value = line.split("#", 1)[0].strip()
            if not value:
                continue
            if ":" not in value:
                raise ValueError(f"{path}:{line_number} must use 'prefix:' or 'exact:'")
            mode, term = (part.strip() for part in value.split(":", 1))
            if not term:
                raise ValueError(f"{path}:{line_number} has an empty biology target term")
            if mode.casefold() == "prefix":
                prefixes.append(normalize_biology_target_prefix(term))
            elif mode.casefold() == "exact":
                exact.append(normalize_biology_target_exact(term))
            else:
                raise ValueError(f"{path}:{line_number} uses unsupported mode '{mode}'")
    return BiologyTargetBlocklist(tuple(prefixes), tuple(exact))


def load_drug_blocklist(path: Path | None) -> dict[str, str]:
    if path is None or not path.exists():
        return {}
    values: dict[str, str] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        required = {"chembl_id", "name", "category", "reason"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError(f"{path} must contain columns: {', '.join(sorted(required))}")
        for row in reader:
            chembl_id = clean_text(row.get("chembl_id"))
            name = clean_text(row.get("name"))
            category = clean_text(row.get("category"))
            reason = clean_text(row.get("reason"))
            exclusion_reason = "; ".join(part for part in (category, reason) if part)
            if chembl_id:
                values[chembl_id.casefold()] = exclusion_reason
            if name:
                values[name.casefold()] = exclusion_reason
    return values


def build_vocabulary(
    client: HttpClient,
    limit: int | None = None,
    include_all_phases: bool = False,
    use_ols: bool = True,
    drug_blocklist: dict[str, str] | None = None,
    biology_target_blocklist: BiologyTargetBlocklist | None = None,
    common_word_zipf_cutoff: float = DEFAULT_COMMON_WORD_ZIPF_CUTOFF,
) -> list[VocabularyRow]:
    start_time = time.monotonic()
    biology_target_blocklist = biology_target_blocklist or load_biology_target_blocklist(DEFAULT_BIOLOGY_TARGET_BLOCKLIST)
    cancer_ids = fetch_ols_cancer_ids(client) if use_ols else {
        normalized_id(value) for value in CANCER_ROOT_IDS
    } | {compact_id(value) for value in CANCER_ROOT_IDS}
    if not use_ols:
        print(f"Using {len(cancer_ids)} root cancer ontology IDs plus keyword fallback", file=sys.stderr)
    indications = collect_cancer_indications(client, cancer_ids, limit=limit, include_all_phases=include_all_phases)

    rows: list[VocabularyRow] = []
    chembl_ids = sorted(indications)
    print(f"Fetching ChEMBL molecule records for {len(chembl_ids)} selected drugs...", file=sys.stderr)
    for index, chembl_id in enumerate(chembl_ids, start=1):
        molecule = fetch_molecule(client, chembl_id)
        row = build_vocabulary_row(
            chembl_id,
            molecule,
            indications[chembl_id],
            drug_blocklist=drug_blocklist,
            biology_target_blocklist=biology_target_blocklist,
            common_word_zipf_cutoff=common_word_zipf_cutoff,
        )
        if row:
            rows.append(row)
        if index == 1 or index % 100 == 0 or index == len(chembl_ids):
            print(progress_line("  molecules", index, len(chembl_ids), start_time), file=sys.stderr)
    rows.sort(key=lambda row: (row.name.casefold(), row.chembl_id))
    print(f"Built {len(rows)} vocabulary rows in {format_duration(time.monotonic() - start_time)}", file=sys.stderr)
    return rows


def fetch_mechanisms_and_targets(
    client: HttpClient,
    rows: Iterable[VocabularyRow],
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, dict[str, Any]]]:
    mechanisms_by_drug: dict[str, list[dict[str, Any]]] = {}
    targets_by_id: dict[str, dict[str, Any]] = {}
    row_list = list(rows)
    start_time = time.monotonic()
    print(f"Fetching ChEMBL mechanism/target records for {len(row_list)} drugs...", file=sys.stderr)
    for index, row in enumerate(row_list, start=1):
        mechanisms = fetch_mechanisms(client, row.chembl_id)
        mechanisms_by_drug[row.chembl_id] = mechanisms
        for mechanism in mechanisms:
            target_chembl_id = target_id_from_mechanism(mechanism)
            if not target_chembl_id or target_chembl_id in targets_by_id:
                continue
            try:
                targets_by_id[target_chembl_id] = fetch_target(client, target_chembl_id)
            except RuntimeError as exc:
                print(f"Warning: could not fetch target {target_chembl_id}: {exc}", file=sys.stderr)
        if index == 1 or index % 100 == 0 or index == len(row_list):
            mechanism_count = sum(len(items) for items in mechanisms_by_drug.values())
            print(
                f"{progress_line('  mechanisms', index, len(row_list), start_time)}; "
                f"mechanism records {mechanism_count}; targets {len(targets_by_id)}",
                file=sys.stderr,
            )
    return mechanisms_by_drug, targets_by_id


def create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        PRAGMA foreign_keys = ON;

        CREATE TABLE IF NOT EXISTS drugs (
            chembl_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            max_phase TEXT,
            include_for_matching INTEGER NOT NULL DEFAULT 1,
            exclusion_reason TEXT
        );

        CREATE TABLE IF NOT EXISTS drug_aliases (
            chembl_id TEXT NOT NULL,
            alias TEXT NOT NULL,
            alias_key TEXT NOT NULL,
            syn_type TEXT,
            include_for_matching INTEGER NOT NULL DEFAULT 1,
            exclusion_reason TEXT,
            english_zipf REAL,
            PRIMARY KEY (chembl_id, alias_key),
            FOREIGN KEY (chembl_id) REFERENCES drugs(chembl_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS indications (
            indication_key TEXT PRIMARY KEY,
            efo_id TEXT,
            efo_term TEXT,
            mesh_id TEXT,
            mesh_heading TEXT,
            label TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS drug_indications (
            chembl_id TEXT NOT NULL,
            indication_key TEXT NOT NULL,
            max_phase_for_ind TEXT,
            PRIMARY KEY (chembl_id, indication_key),
            FOREIGN KEY (chembl_id) REFERENCES drugs(chembl_id) ON DELETE CASCADE,
            FOREIGN KEY (indication_key) REFERENCES indications(indication_key) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS mechanisms (
            mechanism_key TEXT PRIMARY KEY,
            chembl_id TEXT NOT NULL,
            mechanism_of_action TEXT,
            action_type TEXT,
            target_chembl_id TEXT,
            raw_json TEXT NOT NULL,
            FOREIGN KEY (chembl_id) REFERENCES drugs(chembl_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS targets (
            target_chembl_id TEXT PRIMARY KEY,
            pref_name TEXT,
            target_type TEXT,
            organism TEXT,
            raw_json TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS drug_targets (
            chembl_id TEXT NOT NULL,
            mechanism_key TEXT NOT NULL,
            target_chembl_id TEXT NOT NULL,
            PRIMARY KEY (chembl_id, mechanism_key, target_chembl_id),
            FOREIGN KEY (chembl_id) REFERENCES drugs(chembl_id) ON DELETE CASCADE,
            FOREIGN KEY (mechanism_key) REFERENCES mechanisms(mechanism_key) ON DELETE CASCADE,
            FOREIGN KEY (target_chembl_id) REFERENCES targets(target_chembl_id) ON DELETE CASCADE
        );
        """
    )


def reset_sqlite(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        PRAGMA foreign_keys = OFF;
        DROP TABLE IF EXISTS drug_targets;
        DROP TABLE IF EXISTS targets;
        DROP TABLE IF EXISTS mechanisms;
        DROP TABLE IF EXISTS drug_indications;
        DROP TABLE IF EXISTS indications;
        DROP TABLE IF EXISTS drug_aliases;
        DROP TABLE IF EXISTS drugs;
        PRAGMA foreign_keys = ON;
        """
    )
    create_schema(connection)


def mechanism_key(mechanism: dict[str, Any]) -> str:
    for key in ("mec_id", "mechanism_id"):
        value = clean_text(mechanism.get(key))
        if value:
            return value
    encoded = json.dumps(mechanism, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return stable_hash(encoded)


def target_id_from_mechanism(mechanism: dict[str, Any]) -> str:
    return clean_text(mechanism.get("target_chembl_id"))


def write_sqlite(
    rows: Iterable[VocabularyRow],
    path: Path,
    mechanisms_by_drug: dict[str, list[dict[str, Any]]] | None = None,
    targets_by_id: dict[str, dict[str, Any]] | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mechanisms_by_drug = mechanisms_by_drug or {}
    targets_by_id = targets_by_id or {}
    with sqlite3.connect(path) as connection:
        reset_sqlite(connection)
        for row in rows:
            upsert_drug(connection, row)
            for mechanism in mechanisms_by_drug.get(row.chembl_id, []):
                upsert_mechanism(connection, row.chembl_id, mechanism)
                target_chembl_id = target_id_from_mechanism(mechanism)
                if target_chembl_id and target_chembl_id in targets_by_id:
                    upsert_target(connection, target_chembl_id, targets_by_id[target_chembl_id])
                    connection.execute(
                        """
                        INSERT OR IGNORE INTO drug_targets (chembl_id, mechanism_key, target_chembl_id)
                        VALUES (?, ?, ?)
                        """,
                        (row.chembl_id, mechanism_key(mechanism), target_chembl_id),
                    )


def upsert_drug(connection: sqlite3.Connection, row: VocabularyRow) -> None:
    connection.execute(
        """
        INSERT INTO drugs (chembl_id, name, max_phase, include_for_matching, exclusion_reason)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(chembl_id) DO UPDATE SET
            name = excluded.name,
            max_phase = excluded.max_phase,
            include_for_matching = excluded.include_for_matching,
            exclusion_reason = excluded.exclusion_reason
        """,
        (
            row.chembl_id,
            row.name,
            row.max_phase,
            1 if row.include_for_matching else 0,
            row.exclusion_reason,
        ),
    )
    for alias in row.aliases:
        connection.execute(
            """
            INSERT INTO drug_aliases (
                chembl_id,
                alias,
                alias_key,
                syn_type,
                include_for_matching,
                exclusion_reason,
                english_zipf
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(chembl_id, alias_key) DO UPDATE SET
                alias = excluded.alias,
                syn_type = excluded.syn_type,
                include_for_matching = excluded.include_for_matching,
                exclusion_reason = excluded.exclusion_reason,
                english_zipf = excluded.english_zipf
            """,
            (
                row.chembl_id,
                alias.alias,
                alias.alias.casefold(),
                alias.syn_type,
                1 if alias.include_for_matching else 0,
                alias.exclusion_reason,
                alias.english_zipf,
            ),
        )
    for indication in row.indications:
        key = indication_key(indication)
        connection.execute(
            """
            INSERT INTO indications (indication_key, efo_id, efo_term, mesh_id, mesh_heading, label)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(indication_key) DO UPDATE SET
                efo_id = excluded.efo_id,
                efo_term = excluded.efo_term,
                mesh_id = excluded.mesh_id,
                mesh_heading = excluded.mesh_heading,
                label = excluded.label
            """,
            (
                key,
                clean_text(indication.get("efo_id")),
                clean_text(indication.get("efo_term")),
                clean_text(indication.get("mesh_id")),
                clean_text(indication.get("mesh_heading")),
                indication_label(indication),
            ),
        )
        connection.execute(
            """
            INSERT OR IGNORE INTO drug_indications (chembl_id, indication_key, max_phase_for_ind)
            VALUES (?, ?, ?)
            """,
            (row.chembl_id, key, clean_text(indication.get("max_phase_for_ind"))),
        )


def upsert_mechanism(connection: sqlite3.Connection, chembl_id: str, mechanism: dict[str, Any]) -> None:
    connection.execute(
        """
        INSERT INTO mechanisms (
            mechanism_key,
            chembl_id,
            mechanism_of_action,
            action_type,
            target_chembl_id,
            raw_json
        )
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(mechanism_key) DO UPDATE SET
            chembl_id = excluded.chembl_id,
            mechanism_of_action = excluded.mechanism_of_action,
            action_type = excluded.action_type,
            target_chembl_id = excluded.target_chembl_id,
            raw_json = excluded.raw_json
        """,
        (
            mechanism_key(mechanism),
            chembl_id,
            clean_text(mechanism.get("mechanism_of_action")),
            clean_text(mechanism.get("action_type")),
            target_id_from_mechanism(mechanism),
            json.dumps(mechanism, sort_keys=True, ensure_ascii=False),
        ),
    )


def upsert_target(connection: sqlite3.Connection, target_chembl_id: str, target: dict[str, Any]) -> None:
    connection.execute(
        """
        INSERT INTO targets (target_chembl_id, pref_name, target_type, organism, raw_json)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(target_chembl_id) DO UPDATE SET
            pref_name = excluded.pref_name,
            target_type = excluded.target_type,
            organism = excluded.organism,
            raw_json = excluded.raw_json
        """,
        (
            target_chembl_id,
            clean_text(target.get("pref_name")),
            clean_text(target.get("target_type")),
            clean_text(target.get("organism")),
            json.dumps(target, sort_keys=True, ensure_ascii=False),
        ),
    )


def load_rows_from_sqlite(path: Path) -> list[VocabularyRow]:
    with sqlite3.connect(path) as connection:
        connection.row_factory = sqlite3.Row
        rows: list[VocabularyRow] = []
        for drug in connection.execute(
            """
            SELECT chembl_id, name, max_phase, include_for_matching, exclusion_reason
            FROM drugs
            ORDER BY lower(name), chembl_id
            """
        ):
            aliases = [
                AliasRecord(
                    alias=record["alias"],
                    syn_type=record["syn_type"] or "",
                    include_for_matching=bool(record["include_for_matching"]),
                    exclusion_reason=record["exclusion_reason"] or "",
                    english_zipf=record["english_zipf"],
                )
                for record in connection.execute(
                    """
                    SELECT alias, syn_type, include_for_matching, exclusion_reason, english_zipf
                    FROM drug_aliases
                    WHERE chembl_id = ?
                    ORDER BY lower(alias), alias
                    """,
                    (drug["chembl_id"],),
                )
            ]
            indications = [
                dict(record)
                for record in connection.execute(
                    """
                    SELECT i.efo_id, i.efo_term, i.mesh_id, i.mesh_heading, i.label, di.max_phase_for_ind
                    FROM indications i
                    JOIN drug_indications di ON di.indication_key = i.indication_key
                    WHERE di.chembl_id = ?
                    ORDER BY lower(i.label), i.indication_key
                    """,
                    (drug["chembl_id"],),
                )
            ]
            rows.append(
                VocabularyRow(
                    chembl_id=drug["chembl_id"],
                    name=drug["name"],
                    aliases=aliases,
                    max_phase=drug["max_phase"] or "",
                    indications=indications,
                    include_for_matching=bool(drug["include_for_matching"]),
                    exclusion_reason=drug["exclusion_reason"] or "",
                )
            )
    return rows


def write_tsv(rows: Iterable[VocabularyRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_COLUMNS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            if not row.include_for_matching:
                continue
            writer.writerow(
                {
                    "name": row.name,
                    "aliases": "; ".join(row.matching_aliases),
                    "chembl_id": row.chembl_id,
                    "max_phase": row.max_phase,
                    "indication_count": row.indication_count,
                    "indication_terms": "; ".join(sorted(row.indication_terms, key=str.casefold)),
                }
            )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite-out", type=Path, default=Path("data/chembl_cancer.sqlite"), help="SQLite vocabulary output path")
    parser.add_argument("--tsv-out", type=Path, help="Optional TSV vocabulary export path")
    parser.add_argument("--out", type=Path, help="Backward-compatible alias for --tsv-out")
    parser.add_argument("--limit", type=int, help="Maximum drug_indication records to scan, useful for smoke tests")
    parser.add_argument("--delay", type=float, default=0.25, help="Delay before uncached API requests")
    parser.add_argument("--jitter", type=float, default=0.25, help="Random additional delay before uncached API requests")
    parser.add_argument("--cache-dir", type=Path, default=Path("data/raw/chembl"))
    parser.add_argument("--refresh-cache", action="store_true", help="Ignore cached API responses")
    parser.add_argument("--include-all-phases", action="store_true", help="Do not filter out records lacking development metadata")
    parser.add_argument("--skip-ols", action="store_true", help="Skip OLS descendant seeding and use keyword matching plus root IDs")
    parser.add_argument("--skip-mechanisms", action="store_true", help="Skip ChEMBL mechanism and target lookups")
    parser.add_argument(
        "--common-word-zipf-cutoff",
        type=float,
        default=DEFAULT_COMMON_WORD_ZIPF_CUTOFF,
        help="Exclude plain non-drug-like English aliases at or above this wordfreq Zipf score",
    )
    parser.add_argument(
        "--drug-blocklist",
        type=Path,
        default=DEFAULT_DRUG_BLOCKLIST,
        help="TSV of ChEMBL compounds to keep in SQLite but exclude from matching",
    )
    parser.add_argument(
        "--biology-target-blocklist",
        type=Path,
        default=DEFAULT_BIOLOGY_TARGET_BLOCKLIST,
        help="Line-oriented biology target blocklist with prefix:/exact: modes",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    client = HttpClient(
        cache_dir=args.cache_dir,
        delay=args.delay,
        jitter=args.jitter,
        refresh_cache=args.refresh_cache,
    )
    rows = build_vocabulary(
        client,
        limit=args.limit,
        include_all_phases=args.include_all_phases,
        use_ols=not args.skip_ols,
        drug_blocklist=load_drug_blocklist(args.drug_blocklist),
        biology_target_blocklist=load_biology_target_blocklist(args.biology_target_blocklist),
        common_word_zipf_cutoff=args.common_word_zipf_cutoff,
    )
    mechanisms_by_drug: dict[str, list[dict[str, Any]]] = {}
    targets_by_id: dict[str, dict[str, Any]] = {}
    if not args.skip_mechanisms:
        mechanisms_by_drug, targets_by_id = fetch_mechanisms_and_targets(client, rows)

    write_sqlite(rows, args.sqlite_out, mechanisms_by_drug=mechanisms_by_drug, targets_by_id=targets_by_id)
    print(f"Wrote {len(rows)} drug vocabulary rows to {args.sqlite_out}")

    tsv_out = args.tsv_out or args.out
    if tsv_out:
        write_tsv(load_rows_from_sqlite(args.sqlite_out), tsv_out)
        print(f"Wrote TSV export to {tsv_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
