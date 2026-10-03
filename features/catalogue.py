"""L3-10 — feature catalogue content for the Trust page.

features.feature_catalogue_trust: one row per registered feature — group, type
(structured / text), source tables, SQL file, logic version, freshness, owner,
drift (PSI + status from features.drift_psi) and, for text features, the
extractor / prompt version and measured accuracy against the human labels
(ops.text_feature_eval). Also `catalogue_rows()` for the app to read directly.

Run: python -m features.catalogue
"""

from __future__ import annotations

import json

import pandas as pd

from features.db import _table_exists, connect
from features.registry import load_registry

TEXT_EXTRACTORS = {
    "call_signals": "transcript_rules_v1 + llm/prompts/transcript_signals_v1.md (LLM only where the rules are unsure)",
}


def build(con) -> pd.DataFrame:
    psi = {}
    if _table_exists(con, "features", "drift_psi"):
        psi = {r[0]: (r[1], r[2]) for r in con.execute("SELECT feature, psi, status FROM features.drift_psi").fetchall()}
    text_eval = None
    if _table_exists(con, "ops", "text_feature_eval"):
        row = con.execute(
            "SELECT metrics_json FROM ops.text_feature_eval WHERE source = 'transcripts' ORDER BY evaluated_at DESC LIMIT 1"
        ).fetchone()
        text_eval = json.loads(row[0]) if row else None
    rows = []
    for g in load_registry():
        for f in g.features:
            p = psi.get(f.name)
            acc = None
            if g.type == "text" and text_eval:
                acc = (f"hardship macro-F1 {text_eval['hardship_macro_f1']:.3f}, hardship recall "
                       f"{text_eval['hardship_recall_any']:.3f}, dispute F1 {text_eval['dispute_f1']:.3f}, "
                       f"PTP amount {text_eval['ptp_amount_exact_on_labelled']:.3f}, sentiment "
                       f"{text_eval['sentiment_accuracy']:.3f} on {text_eval['n']} human-labelled calls")
            rows.append({
                "feature": f.name,
                "feature_group": g.name,
                "type": g.type,
                "description": f.description,
                "source_tables": ", ".join(sorted({s.split(".")[0] for s in g.sources})),
                "sql_file": g.sql,
                "logic_version": g.logic_version,
                "freshness": g.freshness,
                "owner": g.owner,
                "psi": None if not p else float(p[0]),
                "drift_status": None if not p else p[1],
                "extractor_or_prompt": TEXT_EXTRACTORS.get(g.name),
                "accuracy_vs_human_labels": acc,
            })
    out = pd.DataFrame(rows)
    con.register("cat_df", out)
    con.execute("CREATE OR REPLACE TABLE features.feature_catalogue_trust AS SELECT * FROM cat_df")
    con.unregister("cat_df")
    return out


def main() -> None:
    con = connect()
    out = build(con)
    print(f"features.feature_catalogue_trust: {len(out)} features "
          f"({(out.type == 'text').sum()} text, {(out.type == 'structured').sum()} structured)")


if __name__ == "__main__":
    main()
