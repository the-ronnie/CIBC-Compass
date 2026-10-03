"""L3-09 — feature drift: population stability index (PSI), training vs today.

For every registered feature: expected = training rows (features.offline_case,
split = 'train'), actual = today's scoring rows (features.online_case).
Numeric features use the training deciles as bins (missing values are their
own bin); categorical features use their categories.

    PSI < 0.10 stable · 0.10–0.25 watch · > 0.25 shifted (review the model)

Writes features.drift_psi; shown on the Trust page and in the model card.
Run: python -m features.drift
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from features.db import connect
from features.registry import load_registry

EPS = 1e-4


def _psi(expected: np.ndarray, actual: np.ndarray) -> float:
    e = np.clip(expected, EPS, None)
    a = np.clip(actual, EPS, None)
    return float(np.sum((a - e) * np.log(a / e)))


def psi_numeric(train: pd.Series, live: pd.Series) -> float:
    t, l_ = pd.to_numeric(train, errors="coerce"), pd.to_numeric(live, errors="coerce")
    edges = np.unique(np.nanquantile(t.dropna(), np.linspace(0, 1, 11))) if t.notna().any() else np.array([])
    def dist(x: pd.Series) -> np.ndarray:
        miss = x.isna().mean()
        if len(edges) < 2:
            return np.array([miss, 1 - miss])
        idx = np.clip(np.searchsorted(edges, x.dropna(), side="right") - 1, 0, len(edges) - 2)
        counts = np.bincount(idx, minlength=len(edges) - 1) / max(len(x), 1)
        return np.append(counts, miss)
    return _psi(dist(t), dist(l_))


def psi_categorical(train: pd.Series, live: pd.Series) -> float:
    cats = sorted(set(train.dropna().astype(str)) | set(live.dropna().astype(str)) | {"__missing__"})
    def dist(x: pd.Series) -> np.ndarray:
        v = x.astype("string").fillna("__missing__")
        return v.value_counts(normalize=True).reindex(cats, fill_value=0).to_numpy()
    return _psi(dist(train), dist(live))


def compute(con) -> pd.DataFrame:
    feats = [f for g in load_registry() for f in g.features]
    cols = ", ".join(f"o.{f.name}" for f in feats)
    train = con.execute(
        f"SELECT {cols} FROM features.offline_case o JOIN features.labels_decision d USING (case_id, as_of_date) "
        "WHERE d.split = 'train'"
    ).fetchdf()
    live = con.execute(f"SELECT {cols} FROM features.online_case o").fetchdf()
    rows = []
    for f in feats:
        psi = psi_categorical(train[f.name], live[f.name]) if f.dtype == "category" else psi_numeric(train[f.name], live[f.name])
        rows.append({
            "feature": f.name,
            "feature_group": f.group,
            "psi": round(psi, 4),
            "status": "stable" if psi < 0.10 else "watch" if psi < 0.25 else "shifted",
            "train_mean": None if f.dtype == "category" else float(pd.to_numeric(train[f.name], errors="coerce").mean()),
            "live_mean": None if f.dtype == "category" else float(pd.to_numeric(live[f.name], errors="coerce").mean()),
        })
    out = pd.DataFrame(rows).sort_values("psi", ascending=False)
    con.register("psi_df", out)
    con.execute("CREATE OR REPLACE TABLE features.drift_psi AS SELECT *, now() AS computed_at FROM psi_df")
    con.unregister("psi_df")
    return out


def main() -> None:
    con = connect()
    out = compute(con)
    print(out.status.value_counts().to_string())
    print(out.head(12).to_string(index=False))


if __name__ == "__main__":
    main()
