"""L4-03 — causal uplift of contact, from the randomised test cells.

TBC #5: 146,573 cases have assignment_method = 'random', including a
no_contact_holdout cell. On those, "contacted vs not contacted" is a real
experiment, so the difference in 30-day cure within a segment is an unbiased
estimate of what contact adds (no propensity model needed on this subset).

Segments = quintiles of the model's predicted self-cure probability, so the
optimiser can ask "for a case like this, does contacting change anything?".
Writes features.uplift_by_segment (estimate, 95% CI, n per arm).

Run: python -m decisioning.uplift
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from decisioning.train import load_model, to_matrix
from features.db import connect

N_SEGMENTS = 5


def predict_p(bundle: dict, df: pd.DataFrame) -> np.ndarray:
    X, _ = to_matrix(df, bundle["features"], bundle["categorical"], bundle["categories"])
    b = bundle["booster"]
    return bundle["calibrator"].predict(b.predict(X, num_iteration=b.best_iteration))


def estimate(con, bundle: dict | None = None) -> pd.DataFrame:
    bundle = bundle or load_model()
    df = con.execute(
        """
        SELECT o.*, d.cure_30d, d.test_cell
        FROM features.offline_case o JOIN features.labels_decision d USING (case_id, as_of_date)
        WHERE d.randomised AND d.label_mature AND d.age = 0   -- cells are assigned at case open
        """
    ).fetchdf()
    df["p_cure"] = predict_p(bundle, df)
    df["treated"] = (df.test_cell != "no_contact_holdout").astype(int)
    edges = np.quantile(df.p_cure, np.linspace(0, 1, N_SEGMENTS + 1))
    edges[0], edges[-1] = 0.0, 1.0
    df["segment"] = np.clip(np.searchsorted(edges, df.p_cure, side="right") - 1, 0, N_SEGMENTS - 1)
    rows = []
    for seg, g in df.groupby("segment"):
        t, c = g[g.treated == 1].cure_30d, g[g.treated == 0].cure_30d
        diff = t.mean() - c.mean()
        se = math.sqrt(t.var(ddof=1) / len(t) + c.var(ddof=1) / len(c))
        rows.append(
            {
                "segment": int(seg),
                "p_cure_from": float(edges[seg]),
                "p_cure_to": float(edges[seg + 1]),
                "n_contacted": int(len(t)),
                "n_holdout": int(len(c)),
                "cure_contacted": float(t.mean()),
                "cure_holdout": float(c.mean()),
                "uplift": float(diff),
                "ci_low": float(diff - 1.96 * se),
                "ci_high": float(diff + 1.96 * se),
                "std_error": float(se),
            }
        )
    out = pd.DataFrame(rows)
    # Empirical-Bayes shrinkage toward the POOLED effect (all randomised cases),
    # not toward 0: a noisy segment estimate says little on its own, but the
    # pooled experiment says contact does help a little on average.
    t_all, c_all = df[df.treated == 1].cure_30d, df[df.treated == 0].cure_30d
    pooled = float(t_all.mean() - c_all.mean())
    pooled_se = math.sqrt(t_all.var(ddof=1) / len(t_all) + c_all.var(ddof=1) / len(c_all))
    tau2 = max(0.0, float(out.uplift.var(ddof=1)) - float((out.std_error ** 2).mean()))
    w = tau2 / (tau2 + out.std_error ** 2)
    out["pooled_uplift"] = pooled
    out["pooled_std_error"] = pooled_se
    out["shrink_weight"] = w
    out["uplift_used"] = (pooled + w * (out.uplift - pooled)).clip(lower=0.0)
    con.register("u_df", out)
    con.execute("CREATE OR REPLACE TABLE features.uplift_by_segment AS SELECT * FROM u_df")
    con.unregister("u_df")
    return out


def load_uplift(con) -> list[dict]:
    try:
        cur = con.execute("SELECT * FROM features.uplift_by_segment ORDER BY segment")
    except Exception:
        return []
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def uplift_for(p_cure: float | None, table: list[dict]) -> dict | None:
    if p_cure is None or not table:
        return None
    for row in table:
        if row["p_cure_from"] <= p_cure <= row["p_cure_to"]:
            return row
    return table[-1]


def main() -> None:
    con = connect()
    out = estimate(con)
    pd.set_option("display.width", 200)
    print(out[["segment", "p_cure_from", "p_cure_to", "n_contacted", "n_holdout", "cure_contacted",
               "cure_holdout", "uplift", "ci_low", "ci_high", "uplift_used"]].round(4).to_string(index=False))
    print(f"pooled uplift {out.pooled_uplift.iloc[0]:+.4f} (s.e. {out.pooled_std_error.iloc[0]:.4f}); "
          f"between-segment variance beyond noise: {'none' if out.shrink_weight.max() == 0 else 'some'}")


if __name__ == "__main__":
    main()
