"""L4-03 — the two supporting models the optimiser needs.

promise_break   P(an open promise to pay is broken). Features are what the bank
                knew when the promise was made (promises_to_pay creation-time
                columns). Trained on promises created before 2026-06-01, judged
                on later ones. Scores every open promise → features.ptp_break_scores.
                Used by A5: a reminder is worth sending when the break risk is high.

rpc_slot        P(right-party contact) for an outbound call, by local time band
                (08-12 / 12-17 / 17-21). Features: band, weekday, attempt number,
                the customer's answer rate and RPCs in the prior 30 days (point-in-
                time columns of contact_history). For every open case we score all
                three bands and keep the best → features.best_call_slot.

Run: python -m decisioning.aux_models
"""

from __future__ import annotations

import json
import pickle
import time

import lightgbm as lgb
import pandas as pd
from sklearn.metrics import roc_auc_score

from decisioning.context import build_case_context
from decisioning.train import ARTIFACTS
from features.db import _table_exists, connect

SPLIT_DATE = "2026-06-01"
PARAMS = {"objective": "binary", "learning_rate": 0.05, "num_leaves": 31, "min_child_samples": 200,
          "feature_fraction": 0.9, "verbose": -1, "seed": 7}

PTP_NUM = ["ptp_amount", "ptp_to_overdue_ratio", "dpd_at_creation", "days_to_due_at_creation",
           "prior_broken_ptp_count", "ptp_sequence_in_case", "overdue_at_creation", "grace_days", "self_serve"]
PTP_CAT = ["ptp_channel", "payment_method_promised", "ptp_type", "product", "reminder_scheduled_flag"]

RPC_NUM = ["answer_rate_prior_30d", "rpc_count_prior_30d", "attempt_number_case", "dpd_at_contact"]
RPC_CAT = ["time_band", "day_of_week"]
BANDS = ["08-12", "12-17", "17-21"]


def _matrix(df: pd.DataFrame, num: list[str], cat: list[str], cats: dict | None = None):
    X = pd.DataFrame(index=df.index)
    cats = cats or {}
    for c in num:
        X[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    for c in cat:
        levels = cats.get(c) or sorted(df[c].dropna().astype(str).unique().tolist())
        cats[c] = levels
        X[c] = pd.Categorical(df[c].astype("string"), categories=levels)
    return X, cats


def _train(df: pd.DataFrame, label: str, num, cat, name: str) -> dict:
    tr, ho = df[df.split == "train"], df[df.split == "holdout"]
    X_tr, cats = _matrix(tr, num, cat)
    X_ho, _ = _matrix(ho, num, cat, cats)
    booster = lgb.train(PARAMS, lgb.Dataset(X_tr, tr[label], categorical_feature=cat), num_boost_round=300)
    auc = float(roc_auc_score(ho[label], booster.predict(X_ho)))
    bundle = {"booster": booster, "num": num, "cat": cat, "cats": cats, "auc_holdout": auc,
              "train_rows": int(len(tr)), "holdout_rows": int(len(ho)), "base_rate": float(df[label].mean())}
    ARTIFACTS.mkdir(exist_ok=True)
    with open(ARTIFACTS / f"{name}.pkl", "wb") as f:
        pickle.dump(bundle, f)
    return bundle


def ptp_frame(con, where: str) -> pd.DataFrame:
    return con.execute(
        f"""
        SELECT ptp_id, case_id, crm_customer_id, ptp_status,
               TRY_CAST(ptp_amount AS DOUBLE) AS ptp_amount,
               TRY_CAST(ptp_to_overdue_ratio AS DOUBLE) AS ptp_to_overdue_ratio,
               TRY_CAST(dpd_at_creation AS INTEGER) AS dpd_at_creation,
               TRY_CAST(days_to_due_at_creation AS INTEGER) AS days_to_due_at_creation,
               TRY_CAST(prior_broken_ptp_count AS INTEGER) AS prior_broken_ptp_count,
               TRY_CAST(ptp_sequence_in_case AS INTEGER) AS ptp_sequence_in_case,
               TRY_CAST(overdue_at_creation AS DOUBLE) AS overdue_at_creation,
               TRY_CAST(grace_days AS INTEGER) AS grace_days,
               (agent_id IS NULL)::INTEGER AS self_serve,
               ptp_channel, payment_method_promised, ptp_type, product, reminder_scheduled_flag,
               TRY_CAST(ptp_due_date AS DATE) AS ptp_due_date,
               CASE WHEN TRY_CAST(ptp_created_ts AS TIMESTAMP) < DATE '{SPLIT_DATE}' THEN 'train' ELSE 'holdout' END AS split,
               (ptp_status IN ('broken', 'partially_kept'))::INTEGER AS promise_broken
        FROM src.promises_to_pay WHERE {where}
        """
    ).fetchdf()


def train_ptp(con) -> dict:
    df = ptp_frame(con, "ptp_status IN ('kept', 'broken', 'partially_kept')")
    b = _train(df, "promise_broken", PTP_NUM, PTP_CAT, "promise_break")
    open_ = ptp_frame(con, "ptp_status = 'open'")
    X, _ = _matrix(open_, b["num"], b["cat"], b["cats"])
    open_["p_break"] = b["booster"].predict(X)
    out = open_[["ptp_id", "case_id", "crm_customer_id", "ptp_amount", "ptp_due_date", "p_break"]]
    con.register("pb", out)
    con.execute("CREATE OR REPLACE TABLE features.ptp_break_scores AS SELECT * FROM pb")
    con.unregister("pb")
    return {"auc_holdout": b["auc_holdout"], "train_rows": b["train_rows"], "holdout_rows": b["holdout_rows"],
            "broken_rate": b["base_rate"], "open_promises_scored": int(len(out))}


def train_rpc(con) -> dict:
    df = con.execute(
        f"""
        SELECT TRY_CAST(answer_rate_prior_30d AS DOUBLE) AS answer_rate_prior_30d,
               TRY_CAST(rpc_count_prior_30d AS INTEGER) AS rpc_count_prior_30d,
               TRY_CAST(attempt_number_case AS INTEGER) AS attempt_number_case,
               TRY_CAST(dpd_at_contact AS INTEGER) AS dpd_at_contact,
               CASE WHEN TRY_CAST(contact_hour_local AS INTEGER) < 12 THEN '08-12'
                    WHEN TRY_CAST(contact_hour_local AS INTEGER) < 17 THEN '12-17' ELSE '17-21' END AS time_band,
               day_of_week,
               CASE WHEN TRY_CAST(contact_ts_local AS TIMESTAMP) < DATE '{SPLIT_DATE}' THEN 'train' ELSE 'holdout' END AS split,
               coalesce(TRY_CAST(rpc_flag AS BOOLEAN), false)::INTEGER AS rpc
        FROM src.contact_history
        WHERE coalesce(channel_v2, channel) = 'call' AND direction = 'outbound'
        """
    ).fetchdf()
    b = _train(df, "rpc", RPC_NUM, RPC_CAT, "rpc_slot")

    # Best band per open case on the next business day (Tue 29 Sep 2026).
    # On a fresh build `make train` runs before `make score`, which is what normally builds the context.
    if not _table_exists(con, "features", "case_context"):
        build_case_context(con)
    latest = con.execute(
        """
        WITH last AS (
            SELECT h.case_id,
                   arg_max(TRY_CAST(h.answer_rate_prior_30d AS DOUBLE), TRY_CAST(h.contact_ts_local AS TIMESTAMP)) AS answer_rate_prior_30d,
                   arg_max(TRY_CAST(h.rpc_count_prior_30d AS INTEGER), TRY_CAST(h.contact_ts_local AS TIMESTAMP)) AS rpc_count_prior_30d,
                   max(TRY_CAST(h.attempt_number_case AS INTEGER)) + 1 AS attempt_number_case
            FROM src.contact_history h
            WHERE h.case_id IN (SELECT case_id FROM features.case_context)
            GROUP BY h.case_id
        )
        SELECT c.case_id, l.answer_rate_prior_30d, l.rpc_count_prior_30d,
               coalesce(l.attempt_number_case, 1) AS attempt_number_case, c.current_dpd AS dpd_at_contact
        FROM features.case_context c LEFT JOIN last l USING (case_id)
        """
    ).fetchdf()
    frames = []
    for band in BANDS:
        f = latest.assign(time_band=band, day_of_week="Tue")
        X, _ = _matrix(f, b["num"], b["cat"], b["cats"])
        frames.append(f.assign(p_rpc=b["booster"].predict(X))[["case_id", "time_band", "p_rpc"]])
    allb = pd.concat(frames)
    wide = allb.pivot(index="case_id", columns="time_band", values="p_rpc").reset_index()
    wide.columns = ["case_id"] + [f"p_rpc_{c.replace('-', '_')}" for c in wide.columns[1:]]
    best = allb.sort_values("p_rpc", ascending=False).drop_duplicates("case_id")
    out = wide.merge(best.rename(columns={"time_band": "best_call_band", "p_rpc": "best_p_rpc"}), on="case_id")
    con.register("bs", out)
    con.execute("CREATE OR REPLACE TABLE features.best_call_slot AS SELECT * FROM bs")
    con.unregister("bs")
    return {"auc_holdout": b["auc_holdout"], "train_rows": b["train_rows"], "holdout_rows": b["holdout_rows"],
            "rpc_rate": b["base_rate"], "cases_scored": int(len(out)),
            "best_band_mix": out.best_call_band.value_counts().to_dict()}


def main() -> None:
    t0 = time.time()
    con = connect()
    res = {"promise_break": train_ptp(con)}
    print("promise_break", json.dumps(res["promise_break"]), f"({time.time() - t0:.0f}s)")
    res["rpc_slot"] = train_rpc(con)
    print("rpc_slot", json.dumps(res["rpc_slot"]), f"({time.time() - t0:.0f}s)")
    con.execute("CREATE TABLE IF NOT EXISTS ops.model_runs (model_name VARCHAR, model_version VARCHAR, "
                "trained_at TIMESTAMP, metrics_json VARCHAR, features_json VARCHAR)")
    for name, m in res.items():
        con.execute("INSERT INTO ops.model_runs VALUES (?, '1.0.0', now(), ?, NULL)", [name, json.dumps(m)])


if __name__ == "__main__":
    main()
