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
    "note_signals": "features/text/notes.py — TF-IDF + logistic regression, no LLM (L3-06)",
}
TEXT_SOURCE = {"call_signals": "transcripts", "note_signals": "notes"}


def build(con) -> pd.DataFrame:
    psi = {}
    if _table_exists(con, "features", "drift_psi"):
        psi = {r[0]: (r[1], r[2]) for r in con.execute("SELECT feature, psi, status FROM features.drift_psi").fetchall()}
    text_eval: dict = {}
    if _table_exists(con, "ops", "text_feature_eval"):
        for src in ("transcripts", "notes"):
            row = con.execute(
                "SELECT metrics_json FROM ops.text_feature_eval WHERE source = ? ORDER BY evaluated_at DESC LIMIT 1", [src]
            ).fetchone()
            if row:
                text_eval[src] = json.loads(row[0])
    rows = []
    for g in load_registry():
        for f in g.features:
            p = psi.get(f.name)
            acc = None
            ev = text_eval.get(TEXT_SOURCE.get(g.name, ""))
            if g.type == "text" and ev and g.name == "call_signals":
                acc = (f"hardship macro-F1 {ev['hardship_macro_f1']:.3f}, hardship recall "
                       f"{ev['hardship_recall_any']:.3f}, dispute F1 {ev['dispute_f1']:.3f}, "
                       f"PTP amount {ev['ptp_amount_exact_on_labelled']:.3f}, sentiment "
                       f"{ev['sentiment_accuracy']:.3f} on {ev['n']} human-labelled calls")
            elif g.type == "text" and ev:
                keys = {k: v for k, v in ev.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
                f1 = next((v for k, v in keys.items() if "macro" in k and "f1" in k), None)
                rec = next((v for k, v in keys.items() if "recall" in k and "ci" not in k), None)
                acc = "; ".join(x for x in [
                    f"macro-F1 {f1:.3f}" if f1 is not None else "",
                    f"hardship recall {rec:.3f}" if rec is not None else "",
                    "nested grouped CV on the 500 human-labelled notes (docs/note_classifier_eval.md)",
                ] if x)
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
