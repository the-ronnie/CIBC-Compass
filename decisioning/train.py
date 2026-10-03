"""L4-02 / L4-03 — train the cure-in-30-days model on the offline feature store.

Training rows = features.offline_case (each case at its open date) joined to
features.labels_case, split = 'train'. Evaluated on split = 'holdout'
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
MODEL_VERSION = "1.0.0"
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
    return con.execute(
        """
        SELECT o.*, l.cure_30d, l.split, l.open_month, l.randomised, l.test_cell, l.hist_action
        FROM features.offline_case o
        JOIN features.labels_case l USING (case_id)
        WHERE l.split IN ('train', 'holdout')
        ORDER BY o.as_of_date
        """
    ).fetchdf()


def train(con) -> dict:
    cols, cats = feature_spec()
    df = load_training(con)
    tr = df[df.split == "train"].reset_index(drop=True)
    ho = df[df.split == "holdout"].reset_index(drop=True)

    # Last 15% of train (by open date) is the early-stopping + calibration slice.
    cut = int(len(tr) * 0.85)
    fit, cal = tr.iloc[:cut], tr.iloc[cut:]
    X_fit, categories = to_matrix(fit, cols, cats)
    X_cal, _ = to_matrix(cal, cols, cats, categories)
    X_ho, _ = to_matrix(ho, cols, cats, categories)

    booster = lgb.train(
        PARAMS,
        lgb.Dataset(X_fit, fit.cure_30d, categorical_feature=cats),
        num_boost_round=600,
        valid_sets=[lgb.Dataset(X_cal, cal.cure_30d, categorical_feature=cats)],
        callbacks=[lgb.early_stopping(40, verbose=False)],
    )
    raw_cal = booster.predict(X_cal, num_iteration=booster.best_iteration)
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(raw_cal, cal.cure_30d)

    p_ho = iso.predict(booster.predict(X_ho, num_iteration=booster.best_iteration))
    metrics = {
        "train_rows": int(len(fit)),
        "calibration_rows": int(len(cal)),
        "holdout_rows": int(len(ho)),
        "best_iteration": int(booster.best_iteration),
        "auc_calibration_slice": float(roc_auc_score(cal.cure_30d, raw_cal)),
        "auc_holdout": float(roc_auc_score(ho.cure_30d, p_ho)),
        "brier_holdout": float(brier_score_loss(ho.cure_30d, p_ho)),
        "base_rate_train": float(tr.cure_30d.mean()),
        "base_rate_holdout": float(ho.cure_30d.mean()),
        "mean_pred_holdout": float(np.mean(p_ho)),
    }
    gain = dict(zip(booster.feature_name(), booster.feature_importance("gain").tolist()))
    metrics["top_features_gain"] = dict(sorted(gain.items(), key=lambda kv: -kv[1])[:10])

    ARTIFACTS.mkdir(exist_ok=True)
    bundle = {
        "booster": booster,
        "calibrator": iso,
        "features": cols,
        "categorical": cats,
        "categories": categories,
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "trained_at": datetime.now().isoformat(timespec="seconds"),
        "metrics": metrics,
    }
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


def load_model(name: str = MODEL_NAME) -> dict:
    path = ARTIFACTS / f"{name}.pkl"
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
