"""L4-02 / L4-03 — train the cure-in-30-days model on the offline feature store.

Training rows = features.offline_case (each case at ages 0/7/14/30/45/60 days
while still delinquent) joined to features.labels_decision, split = 'train'. Evaluated on split = 'holdout'
(last 3 mature months). The feature list comes from the registry, so a
protected column can never reach the model (the registry refuses it first).

LightGBM + isotonic calibration (fitted on a time-ordered slice of train, not
on the hold-out). Writes the model to artifacts/ (gitignored, rebuilt by
`make train`) and one row per run to ops.model_runs.

Run: python -m decisioning.train
"""

from __future__ import annotations

import json
import pickle
import time
from datetime import datetime
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import brier_score_loss, roc_auc_score

from features.db import REPO_ROOT, connect
from features.registry import load_registry

ARTIFACTS = REPO_ROOT / "artifacts"
MODEL_NAME = "compass_cure_30d"
MODEL_VERSION = "1.1.0"
# Every source must exist for the whole training window, or "feature missing"
# becomes a proxy for "an old case" (card statements keep only the last 24
# cycles; bureau pulls and month-end snapshots start late 2023). From Jan 2025
# all of them, with their 6-12 month look-backs, are populated.
TRAIN_FROM = "2025-01-01"
PARAMS = {
    "objective": "binary",
    "learning_rate": 0.05,
    "num_leaves": 31,
    "min_child_samples": 200,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 1.0,
    "verbose": -1,
    "seed": 7,
}


def feature_spec() -> tuple[list[str], list[str]]:
    feats = [f for g in load_registry() for f in g.features]
    return [f.name for f in feats], [f.name for f in feats if f.dtype == "category"]


def to_matrix(df: pd.DataFrame, cols: list[str], cats: list[str], categories: dict | None = None):
    X = df[cols].copy()
    categories = categories or {}
    for c in cats:
        levels = categories.get(c) or sorted(X[c].dropna().astype(str).unique().tolist())
        categories[c] = levels
        X[c] = pd.Categorical(X[c].astype("string"), categories=levels)
    for c in cols:
        if c not in cats:
            X[c] = pd.to_numeric(X[c], errors="coerce").astype("float64")
    return X, categories


def load_training(con) -> pd.DataFrame:
    """Decision snapshots (case at 0/7/14/30/45/60 days) with their 30-day labels."""
    return con.execute(
        f"""
        SELECT o.*, d.cure_30d, d.split, d.age, d.randomised, d.test_cell, d.hist_action
        FROM features.offline_case o
        JOIN features.labels_decision d USING (case_id, as_of_date)
        WHERE d.split IN ('train', 'holdout') AND d.as_of_date >= DATE '{TRAIN_FROM}'
        ORDER BY o.as_of_date
        """
    ).fetchdf()


def _fit(fit: pd.DataFrame, cal: pd.DataFrame, cols, cats):
    X_fit, categories = to_matrix(fit, cols, cats)
    X_cal, _ = to_matrix(cal, cols, cats, categories)
    booster = lgb.train(
        PARAMS,
        lgb.Dataset(X_fit, fit.cure_30d, categorical_feature=cats),
        num_boost_round=600,
        valid_sets=[lgb.Dataset(X_cal, cal.cure_30d, categorical_feature=cats)],
        callbacks=[lgb.early_stopping(40, verbose=False)],
    )
    raw_cal = booster.predict(X_cal, num_iteration=booster.best_iteration)
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(raw_cal, cal.cure_30d)
    return booster, iso, categories, raw_cal


def _bundle(booster, iso, cols, cats, categories, metrics, kind):
    return {
        "booster": booster,
        "calibrator": iso,
        "features": cols,
        "categorical": cats,
        "categories": categories,
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "kind": kind,
        "trained_at": datetime.now().isoformat(timespec="seconds"),
        "metrics": metrics,
    }


def train(con) -> dict:
    """1) evaluation model: fit on train, judged on the hold-out months;
    2) production model: same recipe refit on every mature case, calibrated on
       the most recent 15% (so probabilities reflect the current regime — the
       2026 hardship wave). Scoring uses (2); every reported metric is from (1)."""
    cols, cats = feature_spec()
    df = load_training(con)
    tr = df[df.split == "train"].reset_index(drop=True)
    ho = df[df.split == "holdout"].reset_index(drop=True)

    cut = int(len(tr) * 0.85)
    booster, iso, categories, raw_cal = _fit(tr.iloc[:cut], tr.iloc[cut:], cols, cats)
    X_ho, _ = to_matrix(ho, cols, cats, categories)
    p_ho = iso.predict(booster.predict(X_ho, num_iteration=booster.best_iteration))
    metrics = {
        "train_rows": int(cut),
        "calibration_rows": int(len(tr) - cut),
        "holdout_rows": int(len(ho)),
        "best_iteration": int(booster.best_iteration),
        "auc_calibration_slice": float(roc_auc_score(tr.iloc[cut:].cure_30d, raw_cal)),
        "auc_holdout": float(roc_auc_score(ho.cure_30d, p_ho)),
        "brier_holdout": float(brier_score_loss(ho.cure_30d, p_ho)),
        "base_rate_train": float(tr.cure_30d.mean()),
        "base_rate_holdout": float(ho.cure_30d.mean()),
        "mean_pred_holdout": float(np.mean(p_ho)),
    }
    gain = dict(zip(booster.feature_name(), booster.feature_importance("gain").tolist()))
    metrics["top_features_gain"] = dict(sorted(gain.items(), key=lambda kv: -kv[1])[:10])

    ARTIFACTS.mkdir(exist_ok=True)
    with open(ARTIFACTS / f"{MODEL_NAME}_eval.pkl", "wb") as f:
        pickle.dump(_bundle(booster, iso, cols, cats, categories, metrics, "evaluation"), f)
    ho_pred = ho[["case_id", "as_of_date", "age", "cure_30d"]].assign(p_cure_30d=p_ho)
    con.register("ho_df", ho_pred)
    con.execute("CREATE OR REPLACE TABLE features.holdout_predictions AS SELECT * FROM ho_df")
    con.unregister("ho_df")

    mature = df.sort_values("as_of_date").reset_index(drop=True)
    cut_all = int(len(mature) * 0.85)
    p_booster, p_iso, p_categories, p_raw = _fit(mature.iloc[:cut_all], mature.iloc[cut_all:], cols, cats)
    metrics["production_rows"] = int(len(mature))
    metrics["production_calibration_from"] = str(mature.iloc[cut_all].as_of_date)[:10]
    metrics["production_auc_calibration_slice"] = float(roc_auc_score(mature.iloc[cut_all:].cure_30d, p_raw))
    bundle = _bundle(p_booster, p_iso, cols, cats, p_categories, metrics, "production")
    with open(ARTIFACTS / f"{MODEL_NAME}.pkl", "wb") as f:
        pickle.dump(bundle, f)

    con.execute(
        """
        CREATE TABLE IF NOT EXISTS ops.model_runs (
            model_name VARCHAR, model_version VARCHAR, trained_at TIMESTAMP,
            metrics_json VARCHAR, features_json VARCHAR
        )
        """
    )
    con.execute(
        "INSERT INTO ops.model_runs VALUES (?, ?, ?, ?, ?)",
        [MODEL_NAME, MODEL_VERSION, bundle["trained_at"], json.dumps(metrics), json.dumps(cols)],
    )
    return metrics


def load_model(name: str = MODEL_NAME, kind: str = "production") -> dict:
    path = ARTIFACTS / (f"{name}.pkl" if kind == "production" else f"{name}_eval.pkl")
    if not path.exists():
        raise FileNotFoundError(f"{path} not found — run `python -m decisioning.train` first")
    with open(path, "rb") as f:
        return pickle.load(f)


def main() -> None:
    t0 = time.time()
    con = connect()
    m = train(con)
    print(json.dumps(m, indent=2))
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
