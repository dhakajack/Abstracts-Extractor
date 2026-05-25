"""Curated Citeline investigator name aliases."""

from __future__ import annotations

import csv
from pathlib import Path

import investigator_matcher as matcher


DEFAULT_ALIAS_FILE = Path(__file__).resolve().parents[1] / "resources" / "citeline_name_aliases.tsv"


def alias_key(value: str) -> str:
    return matcher.compact_key(value)


def load_aliases(path: Path | None = None, use_aliases: bool = True) -> dict[str, tuple[str, ...]]:
    if not use_aliases:
        return {}
    source = path or DEFAULT_ALIAS_FILE
    if not source.exists():
        return {}

    aliases: dict[str, list[str]] = {}
    with source.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        for row in reader:
            meeting_name = matcher.clean_cell(row.get("meeting_name"))
            citeline_name = matcher.clean_cell(row.get("citeline_name"))
            if not meeting_name or not citeline_name:
                continue
            key = alias_key(meeting_name)
            if not key:
                continue
            aliases.setdefault(key, [])
            if citeline_name not in aliases[key]:
                aliases[key].append(citeline_name)
    return {key: tuple(values) for key, values in aliases.items()}


def canonical_names_for(value: str, aliases: dict[str, tuple[str, ...]]) -> tuple[str, ...]:
    key = alias_key(value)
    return aliases.get(key, ())
