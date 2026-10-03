"""Compact table/column digest for prompts, built from the release's schema.json.

The router picks tables from `TABLE_BLURBS`; the SQL writer then sees only those tables'
columns (name:type — description), with protected-attribute columns left out entirely so the
model never even sees them as options.
"""

from __future__ import annotations

import json
import time
from functools import lru_cache

import duckdb
import yaml

from insight.store import COMPASS_PATH, REPO_ROOT, RELEASE_DIR

_SCHEMA = RELEASE_DIR / "schema" / "schema.json"


@lru_cache(maxsize=1)
def _schema() -> dict:
    return json.loads(_SCHEMA.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _protected() -> set[str]:
    cfg = yaml.safe_load((REPO_ROOT / "config" / "protected_columns.yaml").read_text())
    return {e["column"] for e in cfg.get("protected_attributes", [])}


# Notes appended to specific columns in the prompt digest (data-quality traps the model must not fall into).
COLUMN_NOTES = {
    ("customers", "province_code"): "DIRTY: variants like Ont., Quebec, PQ, B.C., Alta., blank; use collections_cases.province_code for province breakdowns",
    ("customers", "city"): "DIRTY: free-text spellings; do not group by it",
}


GOLD_BLURBS = {
    "gold.nba_recommendations": "Layer 4 next-best-action recommendation per open case: action, channel, slot, value, reasons, "
                                "guardrails fired, hardship level, model version (referenced as compass.gold.nba_recommendations)",
    "gold.compass_model_scores": "Layer 4 model scores per case: calibrated 30-day cure probability and top reasons "
                                 "(referenced as compass.gold.compass_model_scores)",
}


@lru_cache(maxsize=1)
def _compass_columns() -> dict[str, list[tuple[str, str]]]:
    """Layer 4 tables that exist in compass.duckdb right now, with their columns (empty if none/locked)."""
    if not COMPASS_PATH.exists():
        return {}
    for attempt in range(8):
        try:
            con = duckdb.connect(str(COMPASS_PATH), read_only=True)
        except duckdb.IOException:
            time.sleep(0.25)
            continue
        try:
            out = {}
            for t in GOLD_BLURBS:
                schema, name = t.split(".")
                rows = con.execute(
                    "SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = ? AND table_name = ? "
                    "ORDER BY ordinal_position", [schema, name]).fetchall()
                if rows:
                    out[t] = rows
            return out
        finally:
            con.close()
    return {}


def table_blurbs() -> dict[str, str]:
    base = {t: v["description"] for t, v in _schema().items()}
    base.update({t: GOLD_BLURBS[t] for t in _compass_columns()})
    return base


def table_digest(table: str, max_cols: int = 150) -> str:
    if table in GOLD_BLURBS:
        cols = _compass_columns().get(table, [])
        body = "\n".join(f"  {n} {t.lower()}" for n, t in cols[:max_cols])
        return f"TABLE compass.{table} ({GOLD_BLURBS[table]})\n{body}" if cols else ""
    spec = _schema().get(table)
    if not spec:
        return ""
    prot = _protected()
    lines = []
    for c in spec["columns"]:
        if c["name"] in prot or c["name"] in {"batch_id", "extract_ts", "record_hash", "src_system", "cdc_operation"}:
            continue
        desc = (c.get("description") or "").replace("\n", " ")[:90]
        note = COLUMN_NOTES.get((table, c["name"]))
        if note:
            desc = f"{desc} [{note}]"
        lines.append(f"  {c['name']} {c['physical_type'].lower()} -- {desc}")
        if len(lines) >= max_cols:
            break
    return f"TABLE {table} ({spec['description']})\n" + "\n".join(lines)
