"""Compact table/column digest for prompts, built from the release's schema.json.

The router picks tables from `TABLE_BLURBS`; the SQL writer then sees only those tables'
columns (name:type — description), with protected-attribute columns left out entirely so the
model never even sees them as options.
"""

from __future__ import annotations

import json
from functools import lru_cache

import yaml

from insight.store import REPO_ROOT, RELEASE_DIR

_SCHEMA = RELEASE_DIR / "schema" / "schema.json"


@lru_cache(maxsize=1)
def _schema() -> dict:
    return json.loads(_SCHEMA.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _protected() -> set[str]:
    cfg = yaml.safe_load((REPO_ROOT / "config" / "protected_columns.yaml").read_text())
    return {e["column"] for e in cfg.get("protected_attributes", [])}


def table_blurbs() -> dict[str, str]:
    return {t: v["description"] for t, v in _schema().items()}


def table_digest(table: str, max_cols: int = 150) -> str:
    spec = _schema().get(table)
    if not spec:
        return ""
    prot = _protected()
    lines = []
    for c in spec["columns"]:
        if c["name"] in prot or c["name"] in {"batch_id", "extract_ts", "record_hash", "src_system", "cdc_operation"}:
            continue
        desc = (c.get("description") or "").replace("\n", " ")[:90]
        lines.append(f"  {c['name']} {c['physical_type'].lower()} -- {desc}")
        if len(lines) >= max_cols:
            break
    return f"TABLE {table} ({spec['description']})\n" + "\n".join(lines)
