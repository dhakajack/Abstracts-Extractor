#!/usr/bin/env python3
"""Refine placeholder drug types in an outreach workbook using sourced web research."""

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
from typing import Any, Callable, Iterable
from urllib.parse import urlsplit, urlunsplit


DEFAULT_MODEL = "gpt-6-luna"
PROMPT_VERSION = "drug-type-enrichment-v1"
PLACEHOLDER_DRUG_TYPE = "an investigational agent"

RELEVANT_COLUMNS = (
    "drug_name", "title", "target_cancer", "drug_source", "drug_use_context",
    "early_development_tier", "early_development_reason", "chembl_id",
    "chembl_max_phase", "llm_synonyms", "llm_confidence", "llm_reason",
    "abstract_number", "record_id", "source_url", "journal_citation",
    "all_chembl_drugs", "all_llm_only_drugs",
)

AUDIT_COLUMNS = (
    "drug_type_original", "drug_type_enrichment_status",
    "drug_type_enrichment_confidence", "drug_type_enrichment_reason",
    "drug_type_enrichment_sources", "drug_type_enrichment_web_used",
    "drug_type_enrichment_model", "drug_type_enrichment_at",
)

AUTHORITATIVE_SOURCE_TYPES = {
    "sponsor", "regulatory", "clinical_trial_registry", "peer_reviewed",
    "authoritative_database",
}


@dataclass(frozen=True)
class DrugResearchInput:
    drug_key: str
    drug_name: str
    contexts: tuple[dict[str, str], ...]


@dataclass(frozen=True)
class SourceEvidence:
    url: str
    title: str
    source_type: str


@dataclass(frozen=True)
class EnrichmentResult:
    proposed_drug_type: str
    confidence: str
    identity_is_unambiguous: bool
    evidence_supports_description: bool
    reason: str
    sources: tuple[SourceEvidence, ...]
    web_search_used: bool
    status: str
    model: str
    created_at: str
    raw_response: dict[str, Any] | None = None

    @property
    def should_update(self) -> bool:
        return self.status == "updated_high_confidence"


def clean_text(value: Any | None) -> str:
    return re.sub(r"[\x00-\x08\x0B-\x0C\x0E-\x1F]", "", str(value or "")).strip()


def normalize_drug_key(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "", clean_text(value).casefold())


def normalize_url(value: str | None) -> str:
    cleaned = clean_text(value)
    if not cleaned:
        return ""
    parts = urlsplit(cleaned)
    if parts.scheme.casefold() not in {"http", "https"} or not parts.netloc:
        return ""
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.casefold(), parts.netloc.casefold(), path, parts.query, ""))


def is_placeholder(value: Any | None) -> bool:
    return clean_text(value).casefold() == PLACEHOLDER_DRUG_TYPE


def system_prompt() -> str:
    return (
        "You research the modality, class, mechanism, and molecular or cellular target of a specifically named "
        "therapeutic agent. Use web search and current real-world sources; do not rely only on name suffixes or "
        "general class knowledge. Resolve the exact drug identity before describing it. Prefer sponsor pipeline or "
        "product documentation, regulators, trial registries, peer-reviewed publications, and authoritative drug "
        "databases. Report high confidence only when an authoritative source explicitly supports the exact identity "
        "and description and there is no material conflict. If the name is ambiguous, the evidence is indirect, or "
        "the target is inferred rather than supported, do not claim high confidence. The proposed drug_type must be "
        "a concise noun phrase without an article. Include class or modality, mechanism, and target when supported, "
        "for example 'Bispecific antibody: CD3 x MAGEA-4', 'ADC targeting HER2 with conjugated topoisomerase 1 "
        "inhibitor', or 'Adenovirus Ad5 expressing GM-CSF'. Omit unsupported details rather than guessing."
    )


def research_instructions() -> str:
    return (
        "Research the supplied drug using web search. Consider the meeting-row context only for identity resolution; "
        "do not treat it as independent evidence of mechanism. Return every source actually used, classify its source "
        "type, and explain briefly why the evidence does or does not justify replacing the placeholder drug type. "
        "Set web_search_used to true only after using web search."
    )


def response_schema() -> dict[str, Any]:
    return {
        "type": "object", "additionalProperties": False,
        "properties": {
            "drug_name": {"type": "string"},
            "proposed_drug_type": {"type": "string"},
            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
            "identity_is_unambiguous": {"type": "boolean"},
            "evidence_supports_description": {"type": "boolean"},
            "web_search_used": {"type": "boolean"},
            "reason": {"type": "string"},
            "sources": {
                "type": "array",
                "items": {
                    "type": "object", "additionalProperties": False,
                    "properties": {
                        "url": {"type": "string"}, "title": {"type": "string"},
                        "source_type": {
                            "type": "string",
                            "enum": ["sponsor", "regulatory", "clinical_trial_registry",
                                     "peer_reviewed", "authoritative_database", "other"],
                        },
                    },
                    "required": ["url", "title", "source_type"],
                },
            },
        },
        "required": ["drug_name", "proposed_drug_type", "confidence",
                     "identity_is_unambiguous", "evidence_supports_description",
                     "web_search_used", "reason", "sources"],
    }


def request_payload(item: DrugResearchInput) -> dict[str, Any]:
    return {"drug_name": item.drug_name, "meeting_row_contexts": list(item.contexts)}


def request_key(item: DrugResearchInput, model: str) -> str:
    value = {"prompt_version": PROMPT_VERSION, "model": model,
             "drug": request_payload(item), "web_search": "required"}
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def load_dotenv_if_available() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv()


def response_to_dict(response: Any) -> dict[str, Any]:
    if hasattr(response, "model_dump"):
        return response.model_dump(mode="json")
    if isinstance(response, dict):
        return response
    raise TypeError("OpenAI response cannot be serialized")


def extract_web_evidence(raw_response: dict[str, Any]) -> tuple[bool, dict[str, str]]:
    used = False
    urls: dict[str, str] = {}

    def visit(value: Any, in_web_call: bool = False) -> None:
        nonlocal used
        if isinstance(value, dict):
            value_type = clean_text(value.get("type")).casefold()
            current_web_call = in_web_call or value_type == "web_search_call"
            if value_type == "web_search_call":
                used = True
            if current_web_call or value_type == "url_citation":
                url = normalize_url(value.get("url"))
                if url:
                    urls.setdefault(url, clean_text(value.get("title")))
            for child in value.values():
                visit(child, current_web_call)
        elif isinstance(value, list):
            for child in value:
                visit(child, in_web_call)

    visit(raw_response)
    return used, urls


def parse_sources(value: Any) -> tuple[SourceEvidence, ...]:
    if not isinstance(value, list):
        return ()
    sources: list[SourceEvidence] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, dict):
            continue
        url = normalize_url(raw.get("url"))
        if not url or url in seen:
            continue
        seen.add(url)
        sources.append(SourceEvidence(url, clean_text(raw.get("title")),
                                      clean_text(raw.get("source_type")).casefold()))
    return tuple(sources)


def classify_result(payload: dict[str, Any], raw_response: dict[str, Any], model: str,
                    created_at: str | None = None) -> EnrichmentResult:
    proposed = clean_text(payload.get("proposed_drug_type"))
    confidence = clean_text(payload.get("confidence")).casefold() or "low"
    reason = clean_text(payload.get("reason"))
    identity_is_unambiguous = bool(payload.get("identity_is_unambiguous"))
    evidence_supports_description = bool(payload.get("evidence_supports_description"))
    claimed_web_search = bool(payload.get("web_search_used"))
    web_search_used, searched_urls = extract_web_evidence(raw_response)
    sources = parse_sources(payload.get("sources"))
    supported_sources = tuple(source for source in sources
                              if source.source_type in AUTHORITATIVE_SOURCE_TYPES
                              and source.url in searched_urls)

    if not web_search_used or not claimed_web_search:
        status = "unchanged_insufficient_evidence"
        reason = reason or "The required web search was not completed."
    elif not identity_is_unambiguous:
        status = "unchanged_ambiguous_identity"
    elif not evidence_supports_description or not supported_sources:
        status = "unchanged_insufficient_evidence"
    elif confidence != "high":
        status = "unchanged_insufficient_evidence"
    elif not proposed or proposed.casefold() in {"na", PLACEHOLDER_DRUG_TYPE, "investigational agent"}:
        status = "unchanged_insufficient_evidence"
    elif len(proposed) > 200:
        status = "unchanged_insufficient_evidence"
        reason = f"Proposed description exceeded the 200-character limit. {reason}".strip()
    else:
        status = "updated_high_confidence"

    return EnrichmentResult(proposed, confidence, identity_is_unambiguous,
                            evidence_supports_description, reason, sources,
                            web_search_used, status, model,
                            created_at or datetime.now(timezone.utc).isoformat(), raw_response)


def call_openai(item: DrugResearchInput, model: str) -> EnrichmentResult:
    load_dotenv_if_available()
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("openai is required. Install with: .venv/bin/pip install -r requirements.txt") from exc
    client = OpenAI()
    response = client.responses.create(
        model=model,
        reasoning={"effort": "medium"},
        input=[
            {"role": "system", "content": [{"type": "input_text", "text": system_prompt()}]},
            {"role": "developer", "content": [{"type": "input_text", "text": research_instructions(),
                                                   "prompt_cache_breakpoint": {"mode": "explicit"}}]},
            {"role": "user", "content": [{"type": "input_text",
                                              "text": json.dumps(request_payload(item), ensure_ascii=False)}]},
        ],
        tools=[{"type": "web_search", "search_context_size": "low"}],
        tool_choice="required",
        include=["web_search_call.action.sources"],
        prompt_cache_key=f"{PROMPT_VERSION}:{model}",
        prompt_cache_options={"mode": "explicit", "ttl": "30m"},
        text={"format": {"type": "json_schema", "name": "drug_type_enrichment",
                         "schema": response_schema(), "strict": True}},
    )
    raw_response = response_to_dict(response)
    try:
        payload = json.loads(response.output_text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("OpenAI response did not contain valid structured JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("OpenAI structured output was not an object")
    return classify_result(payload, raw_response, model)
