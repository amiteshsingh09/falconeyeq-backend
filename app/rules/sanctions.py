import json
import os
from functools import lru_cache
from typing import NamedTuple

from app.config import settings


class SanctionsEntry(NamedTuple):
    name: str
    ref: str
    list_name: str


@lru_cache(maxsize=1)
def _load_lists() -> list[SanctionsEntry]:
    entries: list[SanctionsEntry] = []

    for path, list_name in [
        (settings.UN_SANCTIONS_PATH, "UN"),
        (settings.UAE_TFS_PATH, "UAE_TFS"),
    ]:
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for item in data:
            entries.append(SanctionsEntry(
                name=item.get("name", "").upper(),
                ref=item.get("ref", ""),
                list_name=list_name,
            ))
    return entries


def _normalize(name: str) -> str:
    return " ".join(name.upper().split())


def check_sanctions_name(full_name: str) -> list[dict]:
    """Return list of matches for a given full name against UN + UAE TFS lists."""
    normalized = _normalize(full_name)
    hits = []
    for entry in _load_lists():
        # Simple exact/partial match — replace with fuzzy matching in production
        if normalized in entry.name or entry.name in normalized:
            hits.append({
                "list_name": entry.list_name,
                "matched_name": entry.name,
                "sanctions_ref": entry.ref,
                "match_score": 100.0,
                "match_type": "EXACT",
            })
    return hits
