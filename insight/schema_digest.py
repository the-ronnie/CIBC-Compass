"""Compact table/column digest for prompts, built from the release's schema.json.

The router picks tables from `TABLE_BLURBS`; the SQL writer then sees only those tables'
columns (name:type — description), with protected-attribute columns left out entirely so the
model never even sees them as options.
"""

from __future__ import annotations

import json
import os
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


ENUM_TABLES = ["collections_cases", "promises_to_pay", "agents", "contact_history", "hardship_programs", "ops_events",
               "gold.nba_recommendations", "gold.compass_model_scores"]
_ENUM_CACHE = REPO_ROOT / "data" / "enum_values.json"


def _scan_enums(table: str) -> dict[str, list[str]]:
    """Distinct values of every text column with <= 15 of them (so the SQL writer sees real codes, not guesses)."""
    from insight import store

    if table.startswith("gold."):
        if not COMPASS_PATH.exists():
            return {}
        con = duckdb.connect(str(COMPASS_PATH), read_only=True)
    else:
        if not store.STORE_PATH.exists():
            return {}
        con = duckdb.connect(str(store.STORE_PATH), read_only=True)
    try:
        cols = [r[0] for r in con.execute(f"DESCRIBE {table}").fetchall() if r[1] == "VARCHAR"]
        if not cols:
            return {}
        counts = con.execute(f"SELECT {', '.join(f'approx_count_distinct({c})' for c in cols)} FROM {table}").fetchone()
        small = [c for c, n in zip(cols, counts) if 0 < n <= 15 and not c.endswith(("_id", "_json", "_ids")) and "text" not in c]
        out = {}
        for c in small:
            vals = [r[0] for r in con.execute(f"SELECT DISTINCT {c} FROM {table} WHERE {c} IS NOT NULL ORDER BY 1 LIMIT 16").fetchall()]
            if 0 < len(vals) <= 15:
                out[c] = [str(v)[:40] for v in vals]
        return out
    finally:
        con.close()


@lru_cache(maxsize=None)
def enum_values(table: str) -> dict[str, list[str]]:
    """Cached on disk keyed by the source file's mtime so a rebuilt store / re-import refreshes it."""
    from insight import store

    src = COMPASS_PATH if table.startswith("gold.") else store.STORE_PATH
    key = f"{table}@{int(src.stat().st_mtime) if src.exists() else 0}"
    try:
        disk = json.loads(_ENUM_CACHE.read_text()) if _ENUM_CACHE.exists() else {}
    except Exception:
        disk = {}
    if key in disk:
        return disk[key]
    try:
        vals = _scan_enums(table)
    except Exception:
        return {}
    disk = {k: v for k, v in disk.items() if not k.startswith(table + "@")} | {key: vals}
    try:
        _ENUM_CACHE.parent.mkdir(parents=True, exist_ok=True)
        _ENUM_CACHE.write_text(json.dumps(disk))
    except Exception:
        pass
    return vals


def _with_values(table: str, col: str, desc: str) -> str:
    vals = enum_values(table).get(col) if table in ENUM_TABLES else None
    return f"{desc} [values: {', '.join(vals)}]" if vals else desc


def table_blurbs() -> dict[str, str]:
    base = {t: v["description"] for t, v in _schema().items()}
    base.update({t: GOLD_BLURBS[t] for t in _compass_columns()})
    return base


def table_digest(table: str, max_cols: int = 150) -> str:
    if table in GOLD_BLURBS:
        cols = _compass_columns().get(table, [])
        body = "\n".join(f"  {n} {t.lower()}{_with_values(table, n, '')}" for n, t in cols[:max_cols])
        return f"TABLE compass.{table} ({GOLD_BLURBS[table]})\n{body}" if cols else ""
    spec = _schema().get(table)
    if not spec:
        return ""
    prot = _protected()
    lines = []
    for c in spec["columns"]:
        if c["name"] in prot or c["name"] in {"batch_id", "extract_ts", "record_hash", "src_system", "cdc_operation"}:
            continue
        desc = _with_values(table, c["name"], (c.get("description") or "").replace("\n", " ")[:90])
        note = COLUMN_NOTES.get((table, c["name"]))
        if note:
            desc = f"{desc} [{note}]"
        lines.append(f"  {c['name']} {c['physical_type'].lower()} -- {desc}")
        if len(lines) >= max_cols:
            break
    return f"TABLE {table} ({spec['description']})\n" + "\n".join(lines)
