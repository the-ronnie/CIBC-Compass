"""Score transcript signals against the 500 public human labels (L3-05).

Run: python -m features.text.evaluate_transcripts
Reads features.text_signals_calls (written by features/text/transcripts.py)
and labels/call_transcripts_labels_public_500.csv; writes
ops.text_feature_eval (one row per signal per extractor) for the Trust page.
"""

from __future__ import annotations

import json

import pandas as pd
from sklearn.metrics import accuracy_score, f1_score, recall_score

from features.db import DATA_DIR, connect


def load_labels() -> pd.DataFrame:
    return pd.read_csv(
        DATA_DIR / "labels" / "call_transcripts_labels_public_500.csv",
        dtype=str, keep_default_na=False, na_values=[""],
    )


def evaluate(pred: pd.DataFrame, labels: pd.DataFrame) -> dict:
    df = labels.merge(pred, on="transcript_id", how="inner", suffixes=("_gold", ""))
    out = {"n": int(len(df))}
    gold_h = df["label_hardship"].fillna("none")
    out["hardship_macro_f1"] = f1_score(gold_h, df["hardship_level"], average="macro")
    out["hardship_accuracy"] = accuracy_score(gold_h, df["hardship_level"])
    out["hardship_recall_any"] = recall_score(gold_h != "none", df["hardship_level"] != "none")
    clear = df[gold_h == "clear"]
    out["hardship_reason_accuracy_on_clear"] = accuracy_score(
        clear["label_hardship_reason"].fillna(""), clear["hardship_reason"].fillna("")
    )
    gd = df["label_dispute"].str.lower() == "true"
    out["dispute_f1"] = f1_score(gd, df["dispute_flag"].astype(bool))
    gp = df["label_ptp_amount"].astype(float)
    has = gp.notna()
    out["ptp_amount_exact_on_labelled"] = float(
        ((df.loc[has, "ptp_amount"].astype(float) - gp[has]).abs() < 0.01).mean()
    )
    out["sentiment_accuracy"] = accuracy_score(df["label_sentiment"].fillna("neutral"), df["sentiment"])
    out["complaint_f1"] = f1_score(df["label_complaint"].str.lower() == "true", df["complaint_flag"].astype(bool))
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in out.items()}


def confusion(pred: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    df = labels.merge(pred, on="transcript_id")
    return pd.crosstab(df["label_hardship"].fillna("none"), df["hardship_level"], rownames=["gold"], colnames=["pred"])


def main() -> None:
    con = connect()
    pred = con.execute("SELECT * FROM features.text_signals_calls").fetchdf()
    labels = load_labels()
    for extractor in sorted(pred["extractor"].unique()):
        res = evaluate(pred[pred.extractor == extractor], labels)
        print(extractor, json.dumps(res, indent=1))
        print(confusion(pred[pred.extractor == extractor], labels))
    final = evaluate(pred[pred.is_final], labels)
    print("final (rules + LLM where needed)", json.dumps(final, indent=1))
    con.execute(
        "CREATE TABLE IF NOT EXISTS ops.text_feature_eval (source VARCHAR, extractor VARCHAR, metrics_json VARCHAR,"
        " evaluated_at TIMESTAMP DEFAULT current_timestamp)"
    )
    con.execute("INSERT INTO ops.text_feature_eval (source, extractor, metrics_json) VALUES ('transcripts', 'final', ?)",
                [json.dumps(final)])


if __name__ == "__main__":
    main()
