"""Ask orchestrator + answerer — L2-07. One entry point, `ask()`, used by the Ask page AND the benchmark
runner (same code path, no benchmark-specific logic — hard rule 5).

    pre-check (rules) -> router (LLM) -> metric: planner -> compiler (no AI) | sql: bank + LLM writer
                      -> SQL guard -> read-only run -> answerer (LLM) with a numbers-must-match-rows check
    policy: RAG over current documents -> cited answer | call_summary: one case's latest call -> cited summary

Every answer carries what the user needs to trust it: the SQL or sources, tables, as-of date, caveats
(including overlapping incidents from `ops_events`), and the plan as "understood as" lines. Every question
is written to `ops.audit_log`, refusals included.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

import pandas as pd

from insight import audit, drivers, guard, llm_util, planner, precheck, router, search, store
from insight.compiler import SNAPSHOT_DEFAULT, PlanError, compile_plan, metric_catalogue
from insight.retrieval import bank, policy
from insight.schema_digest import table_digest

MAX_TABLE_ROWS = 60
_CORE_TABLES = ["collections_cases", "contact_history", "promises_to_pay", "agents"]
QUIRKS = [
    "contact_history.channel was renamed channel_v2 on 26-Sep-2026: always use COALESCE(channel_v2, channel).",
    "contact_history has system events (channel = 'system', direction = 'internal'): exclude them when counting contact ATTEMPTS or computing cost per contact, but do NOT add that filter when counting flagged events such as disputes, complaints or hardship mentions (count every row where the flag is true).",
    "Open collections cases are those with outcome IS NULL. collections_cases.current_bucket disagrees with current_dpd in ~4% of rows.",
    "Resolved promises are ptp_status IN ('kept','partially_kept','broken'); open and cancelled promises are excluded from rates.",
    "30-day cure = cure_flag AND days_to_cure <= 30, only for cases opened on or before 2026-08-29 (older than 30 days at the snapshot).",
    "Only assignment_method = 'random' cases are randomised; rule_based assignment is confounded, so use random for test_cell comparisons.",
    "Agents with no row in agents (self-serve / vendor) have NULL site; promises_to_pay.agent_id may be NULL.",
    "account_monthly_snapshot.month_end_date has mixed formats (YYYY-MM-DD, DD/MM/YYYY, YYYYMMDD) and dpd is missing for ~8% of rows.",
    "Card and loan dpd is missing for ~8% of accounts; exclude NULL dpd from delinquency rates.",
    "customers.province_code has dirty variants (Ont., Quebec, PQ, B.C., Alta., Man., N.S., blank). For any province breakdown of cases, calls, promises or contacts use collections_cases.province_code joined on case_id (it is clean and is the province the case is worked in); do not derive province from the postal area / fsa or from the customers table.",
    "Shape results as a long table: one row per period or group with a descriptive label column and exact integer counts (not one wide row), so each comparison is a row.",
    "A payment link was sent when contact_history.payment_link_id IS NOT NULL (some SMS rows carry no link); clicks are link_clicked_flag and payments through the link are link_payment_flag. A click rate is clicks over rows with a link, not over all SMS.",
    "ops_events lists incidents and outages (ops_events times are Eastern Time); data issues are not all listed.",
    "Timestamps in contact_history ending _local are customer local time; permitted calling hours are 07:00-21:00 local.",
]


@dataclass
class Answer:
    question: str
    role: str
    route: str = ""
    answer: str = ""
    sql: str = ""
    sources: list[str] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    as_of: str = SNAPSHOT_DEFAULT
    caveats: list[str] = field(default_factory=list)
    understood_as: list[str] = field(default_factory=list)
    plan: dict | None = None
    refused: bool = False
    refusal_code: str = ""
    reason: str = ""
    alternative: str = ""
    result: pd.DataFrame | None = None
    followups: list[str] = field(default_factory=list)
    latency_ms: float = 0.0

    @property
    def sql_or_sources(self) -> str:
        parts = []
        if self.sql:
            parts.append(self.sql)
        if self.sources:
            parts.append("Sources: " + json.dumps(self.sources, ensure_ascii=False))
        return "\n".join(parts)


# ----------------------------------------------------------------------------------- formatting


def _fmt_table(df: pd.DataFrame, max_rows: int = MAX_TABLE_ROWS) -> str:
    if df is None or df.empty:
        return "(no rows)"
    shown = df.head(max_rows).copy()
    for col in shown.columns:  # 875.0 -> 875 (SUM() over BIGINT often comes back as float)
        if pd.api.types.is_float_dtype(shown[col]) and shown[col].dropna().map(float.is_integer).all() and shown[col].notna().any():
            shown[col] = shown[col].astype("Int64")
    text = shown.to_csv(index=False).strip()
    if len(df) > max_rows:
        text += f"\n... ({len(df) - max_rows} more rows not shown)"
    return text


_NUM = re.compile(r"(?<![\w.])-?\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|(?<![\w.])-?\d+(?:\.\d+)?")


def _nums(text: str) -> set[float]:
    out = set()
    text = re.sub(r"(?<=\d)-(?=\d)", " ", text or "")  # ranges / bucket labels: "1-30" is 1 and 30, not -30
    for m in _NUM.findall(text):
        try:
            out.add(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


_MONTHS = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"


def _strip_dates(text: str) -> str:
    """Remove calendar dates ('2026-09-28', 'September 28, 2026', '15 Sep', 'Q3 2026') so day numbers and years
    in a summary are not mistaken for data values. Every other number is still checked against the rows."""
    t = re.sub(r"\b[A-Z]{2,6}(?:-[A-Z]{2,6})*-(?:\d{4}-)?\d{3,6}\b", " ", text)   # ids: IR-2026-0923, INC-0923, POL-COLL-004, CS-2026-614370
    t = re.sub(r"\d{4}-\d{2}-\d{2}", " ", t)
    t = re.sub(rf"\d{{1,2}}(?:\s*(?:-|to|and)\s*\d{{1,2}})?\s+{_MONTHS}(?:,?\s*\d{{4}})?", " ", t, flags=re.I)  # 28 Sep 2026, 15-22 Sep
    t = re.sub(rf"{_MONTHS}\s+\d{{1,2}}(?!\d)(?:\s*(?:-|to|and)\s*\d{{1,2}}(?!\d))?(?:,?\s*\d{{4}})?", " ", t, flags=re.I)  # September 28, 2026
    t = re.sub(rf"{_MONTHS}\s+\d{{4}}\b", " ", t, flags=re.I)                        # September 2026
    t = re.sub(r"\bQ[1-4]\b", " ", t)
    return re.sub(r"\b20[12]\d\b", " ", t)


def numbers_match_rows(summary: str, df: pd.DataFrame, extra_text: str = "") -> bool:
    """Every number in an LLM-written summary must exist in the result rows (or the question/caveats)."""
    allowed = _nums(_fmt_table(df, 10_000)) | _nums(extra_text)
    for col in df.columns:
        if pd.api.types.is_numeric_dtype(df[col]):
            for v in df[col].dropna().tolist():
                allowed |= {float(v), round(float(v), 0), round(float(v), 1), round(float(v), 2)}
    allowed |= {float(len(df))}
    for n in _nums(_strip_dates(summary)):
        if n not in allowed and not any(abs(n - a) < 1e-6 for a in allowed):
            return False
    return True


def _v(x) -> str:
    """Readable value for fallback text: 293417.0 -> 293,417; 17183000.5 -> 17,183,000.50; 12.92 -> 12.92."""
    if isinstance(x, float):
        if x != x:
            return "no value"
        return f"{x:,.0f}" if x.is_integer() else f"{x:,.2f}"
    return f"{x:,}" if isinstance(x, int) else str(x)


def _template_summary(df: pd.DataFrame, understood: list[str]) -> str:
    """Deterministic fallback when the LLM summary is unavailable or fails the number check."""
    if df is None or df.empty:
        return "The query returned no rows."
    head = (understood[0] + ". ") if understood else ""
    if len(df) == 1 and len(df.columns) <= 5:
        return head + "; ".join(f"{c}: {_v(df.iloc[0][c])}" for c in df.columns) + "."
    num_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and df[c].notna().any()]
    lab_cols = [c for c in df.columns if c not in num_cols]
    if num_cols and lab_cols:
        val, lab = num_cols[0], lab_cols[0]
        hi, lo = df.loc[df[val].idxmax()], df.loc[df[val].idxmin()]
        return (f"{head}{len(df)} rows; highest {val} is {_v(float(hi[val]))} ({hi[lab]}), lowest is {_v(float(lo[val]))} ({lo[lab]}). "
                "The full table follows.")
    return f"{head}{len(df)} rows returned; the full table follows."


# ----------------------------------------------------------------------------------- caveats


def _incident_caveats(con, start: str | None, end: str | None, tables: list[str]) -> list[str]:
    if not start and not end:
        return []
    start = start or "2016-10-01"
    end = end or SNAPSHOT_DEFAULT
    try:
        rows = con.execute(
            "SELECT event_id, event_type, system, start_ts, end_ts, description, affected_tables, reference_doc_id "
            "FROM ops_events WHERE start_ts <= CAST(? AS TIMESTAMP) + INTERVAL 1 DAY AND end_ts >= CAST(? AS TIMESTAMP)",
            [end, start],
        ).fetchall()
    except Exception:
        return []
    out = []
    for ev in rows:
        affected = json.loads(ev[6]) if ev[6] else []
        if tables and affected and not set(affected) & set(tables):
            continue
        ref = f" See {ev[7]}." if ev[7] else ""
        out.append(f"Overlaps incident {ev[0]} ({ev[2]}, {str(ev[3])[:10]} to {str(ev[4])[:10]}): {ev[5]}.{ref}")
    return out


def _window_from_sql(sql: str) -> tuple[str | None, str | None]:
    dates = sorted(set(re.findall(r"(?:DATE|TIMESTAMP)\s+'(\d{4}-\d{2}-\d{2})", sql, re.I)))
    return (dates[0], dates[-1]) if dates else (None, None)


def _incident_sources(caveats: list[str]) -> list[str]:
    return sorted({m for c in caveats for m in re.findall(r"\b(IR-\d{4}-\d{4})\b", c)})


# ----------------------------------------------------------------------------------- answerer


def _incident_documents(sources: list[str]) -> list[dict]:
    """Text of incident reports cited for a result, so the answerer can explain a spike or drop."""
    docs = []
    for sid in sources:
        if sid.startswith("IR-"):
            for c in policy.search(sid, 8):
                if c.base_id == sid or c.doc_id == sid:
                    docs.append({"cite": c.cite, "text": c.text[:900]})
                    break
    return docs


def _summarise(question: str, df: pd.DataFrame, understood: list[str], caveats: list[str],
               documents: list[dict] | None = None) -> str:
    if df is None or df.empty:
        return "The query returned no rows for this question."
    try:
        payload = {"question": question, "understood_as": "; ".join(understood), "result_csv": _fmt_table(df, 40),
                   "row_count": len(df), "caveats": caveats, "as_of": SNAPSHOT_DEFAULT}
        if documents:
            payload["documents"] = documents
        out = llm_util.ask_json("answerer", "answerer", 1, payload, tier="light", max_tokens=1200)
        text = str(out.get("answer", "")).strip()
        doc_text = " ".join(d["text"] for d in (documents or []))
        # figures in the caveats (for example the result without default filters) are system-computed, so quoting them is fine
        if text and numbers_match_rows(text, df, question + " " + doc_text + " " + " ".join(caveats)):
            return text
    except Exception:
        pass
    return _template_summary(df, understood)


def _is_empty(df: pd.DataFrame) -> bool:
    """No rows, or every numeric value is 0 / NaN (a filter matched nothing)."""
    if df is None or df.empty:
        return True
    num = df.select_dtypes("number")
    return not num.empty and bool(((num.fillna(0) == 0).all()).all())


def _snapshot_dates(con) -> list[str]:
    try:
        rows = con.execute(
            "SELECT DISTINCT coalesce(try_strptime(month_end_date, '%Y-%m-%d'), try_strptime(month_end_date, '%d/%m/%Y'), "
            "try_strptime(month_end_date, '%Y%m%d'))::DATE AS d FROM account_monthly_snapshot ORDER BY 1 DESC LIMIT 12").fetchall()
        return [str(r[0]) for r in rows if r[0]]
    except Exception:
        return []


def _finish_data(ans: Answer, df: pd.DataFrame, res: guard.GuardResult, con, understood: list[str]) -> Answer:
    ans.sql = res.sql
    ans.tables = res.tables
    ans.result = df
    ans.understood_as = understood
    start, end = (ans.plan or {}).get("start"), (ans.plan or {}).get("end")
    if not start and not end:
        start, end = _window_from_sql(res.sql)
    inc = _incident_caveats(con, start, end, res.tables)
    ans.caveats += inc
    ans.sources = _incident_sources(inc) + ans.sources
    ans.as_of = (ans.plan or {}).get("as_of") or SNAPSHOT_DEFAULT
    if _is_empty(df):
        hint = ""
        if (ans.plan or {}).get("metric") == "roll_rate":
            dates = _snapshot_dates(con)
            if dates:
                hint = (" Account snapshots only exist at quarter-ends; the most recent snapshot dates are "
                        + ", ".join(dates[:8]) + ". Ask using two of these dates.")
                ans.caveats.append("account_monthly_snapshot holds quarter-end snapshots (Dec 2023 to Jun 2026), not every month-end.")
        summary = ("No records matched these conditions, so there is no value to report (this is not a rate of 0)."
                   + hint + " Check the period, the filters and the spelling of values.")
    else:
        summary = _summarise(ans.question, df, understood, ans.caveats, _incident_documents(ans.sources))
    ans.answer = f"{summary}\n\n{_fmt_table(df)}"
    return ans


# ----------------------------------------------------------------------------------- routes


def _route_metric(ans: Answer, con, role: str, hint: str | None, plan: dict | None = None) -> Answer | None:
    """Returns None when no certified metric fits (caller falls back to the SQL writer).
    `plan` is given when the user edited the "understood as" chips; the planner is then skipped."""
    try:
        plan = plan or planner.plan_metric(ans.question, hint)
        if not plan.get("metric"):
            return None
        # a plan that admits it cannot cover the question is not an answer: let the SQL writer handle it
        if re.search(r"dimension .{0,40}(?:not available|unavailable)|cannot (?:be )?(?:cover|compile|answer)|can't (?:cover|answer)|not supported|not a dimension|"
                      r"not available in", str(plan.get("understood_as", "")), re.I) and not plan.get("understood_as", "").startswith("Interpreted by the rule-based"):
            ans.caveats.append("Certified metric could not cover the requested split; a custom query was written instead.")
            return None
        comp = compile_plan(plan)
        df, res = guard.run(con, comp.sql, role)
    except (PlanError, ValueError, KeyError) as e:
        ans.caveats.append(f"Planner fell back to the SQL writer: {str(e)[:120]}")
        return None
    ans.plan = plan
    ans.caveats += comp.caveats
    understood = comp.notes + ([plan["understood_as"]] if plan.get("understood_as") else [])

    # Disclose how much the certified default filters matter (for example holds in cure rate).
    if comp.alt_sql and len(df) <= 12:
        try:
            alt_df, _ = guard.run(con, comp.alt_sql, role)
            ans.caveats.append(f"Result {comp.alt_label}:\n{_fmt_table(alt_df, 12)}")
        except Exception:
            pass
    # Bucket questions: also show the distribution recomputed from current_dpd.
    if comp.metric in ("open_cases", "average_dpd") and "bucket" in (plan.get("group_by") or []):
        try:
            p2 = {**plan, "group_by": ["bucket_recomputed" if g == "bucket" else g for g in plan["group_by"]]}
            alt_df, _ = guard.run(con, compile_plan(p2).sql, role)
            ans.caveats.append(
                "About 4% of cases have a current_bucket that disagrees with current_dpd. Recomputed from "
                f"current_dpd the result is:\n{_fmt_table(alt_df, 12)}"
            )
        except Exception:
            pass
    return _finish_data(ans, df, res, con, understood)


def _columns_of(con, sql: str) -> str:
    """Real column names of the tables a failed query used, so the retry stops inventing columns."""
    import sqlglot
    from sqlglot import exp

    try:
        names = {t.name for t in sqlglot.parse_one(sql, read="duckdb").find_all(exp.Table)} if sql else set()
        out = []
        for t in sorted(names):
            try:
                cols = [r[0] for r in con.execute(f"DESCRIBE {t}").fetchall()]
                out.append(f"{t}: {', '.join(cols[:160])}")
            except Exception:
                continue
        return "\n".join(out)
    except Exception:
        return ""


def _route_sql(ans: Answer, con, role: str, rt: router.Route, leave_out: set[str]) -> Answer:
    tables = rt.tables or _CORE_TABLES
    if any(t.startswith("gold.") for t in tables):
        store.attach_compass(con)  # Layer 4 outputs live in compass.duckdb (read-only attach)
    schema = "\n\n".join(table_digest(t) for t in dict.fromkeys(tables + (["ops_events"] if rt.needs_docs else [])))
    examples = [{"question": b["question"], "sql": b["sql"], "note": b["trap"]}
                for b in bank.similar(ans.question, 4, exclude=leave_out)]
    formulas = [{"metric": m["metric"], "definition": m["definition"], "dims": m["dims"]} for m in metric_catalogue()]
    last_err, sql, understood, valid_cols = "", "", [], ""
    for attempt in range(4):
        try:
            out = llm_util.ask_json(
                "sql_writer", "sql_writer", 1,
                {"question": ans.question, "snapshot_date": SNAPSHOT_DEFAULT, "schema": schema, "quirks": QUIRKS,
                 "examples": examples, "metric_formulas": formulas,
                 **({"previous_sql": sql, "error": last_err, "valid_columns": valid_cols} if last_err else {})},
                tier="frontier", max_tokens=4000, cache=False,  # a bad reply must never be replayed from the cache
            )
            sql = out.get("sql", "")
            understood = [out["understood_as"]] if out.get("understood_as") else []
            ans.caveats += [c for c in out.get("caveats", []) if isinstance(c, str)]
            df, res = guard.run(con, sql, role)
            ans.plan = {"route": "sql", "bank_examples": [b["id"] for b in bank.similar(ans.question, 4, exclude=leave_out)]}
            if rt.needs_docs:
                for c in policy.search(ans.question + " incident outage", 2):
                    if c.doc_type == "incident_report":
                        ans.sources.append(c.cite)
            return _finish_data(ans, df, res, con, understood)
        except PermissionError as e:
            ans.refused, ans.refusal_code, ans.reason = True, "GUARD_BLOCKED", str(e)
            ans.alternative = "Rephrase without protected attributes or personal identifiers, or ask for an aggregate."
            return ans
        except Exception as e:
            last_err = str(e)[:300]
            valid_cols = _columns_of(con, sql)
    ans.refused, ans.refusal_code = True, "NO_ANSWER"
    ans.reason = f"I could not produce a valid query for this question ({last_err[:120]})."
    ans.alternative = "Try naming a certified metric (cure rate, promise-kept rate, RPC rate, average DPD...) and a period."
    return ans


def _route_drivers(ans: Answer, con, role: str) -> Answer | None:
    """Rate-vs-mix explanation of a change between two periods. None -> caller falls back to the SQL writer."""
    try:
        plan = planner.plan_drivers(ans.question)
        if not plan.get("metric"):
            return None
        pa, pb = plan["period_a"], plan["period_b"]
        res = drivers.explain_change(con, role, plan["metric"], pa, pb, plan.get("dims"))
    except (PlanError, KeyError, ValueError, TypeError) as e:
        ans.caveats.append(f"Drivers analysis fell back to the SQL writer: {str(e)[:120]}")
        return None
    if not res["dims"]:
        return None
    name = load_metrics_name(plan["metric"])
    best = res["ranking"][0]
    t = res["dims"][best]["table"].head(6).copy()
    keep = [c for c in t.columns]
    t = t[keep].round(3)
    ans.plan = plan
    ans.result = t
    ans.tables = []
    ans.understood_as = [f"metric: {name}", "decomposed into rate effect and mix effect", plan.get("understood_as", "")]
    rows = []
    for d in res["ranking"][:4]:
        r = res["dims"][d]
        rows.append(f"by {d}: rate effect {r['rate_effect']:+.2f}, mix effect {r['mix_effect']:+.2f}")
    r_top, m_top = t.loc[t["rate_effect"].abs().idxmax()], t.loc[t["mix_effect"].abs().idxmax()]
    ans.answer = (
        f"{name} moved from {res['overall_a']:.2f} to {res['overall_b']:.2f} ({res['change']:+.2f}) between the two periods. "
        f"Split by {best}: the largest rate effect is {r_top[best]} (rate {r_top['rate_a']:.1f} to {r_top['rate_b']:.1f}, effect {r_top['rate_effect']:+.2f}); "
        f"the largest mix effect is {m_top[best]} (share {m_top['share_a']:.3f} to {m_top['share_b']:.3f}, effect {m_top['mix_effect']:+.2f}). "
        "Other dimensions: " + "; ".join(rows) + ". A rate effect means groups themselves got better or worse; "
        "a mix effect means the portfolio shifted between groups."
        + "\n\n" + _fmt_table(t)
    )
    sql_a = compile_plan({"metric": plan["metric"], "group_by": [best], **pa}).sql
    sql_b = compile_plan({"metric": plan["metric"], "group_by": [best], **pb}).sql
    ans.sql = f"-- period A\n{sql_a}\n\n-- period B\n{sql_b}"
    ans.caveats += ["Effects are an exact decomposition: rate effect + mix effect = the overall change (symmetric weights).",
                    "Observational: shows where the change sits, not why customers behaved differently."]
    ans.caveats += _incident_caveats(con, pa.get("start") or pb.get("start"), pb.get("end"), [])
    return ans


def load_metrics_name(mid: str) -> str:
    from insight.compiler import load_metrics

    return load_metrics()["metrics"][mid]["name"]


def _route_policy(ans: Answer) -> Answer:
    chunks = policy.search(ans.question, 6)
    bases = {c.base_id for c in chunks}
    stale = [f"{s['doc_id']} v{s['version']} (SUPERSEDED by {s['superseded_by']}) says: {re.sub(chr(10), ' ', s['text'])[:400]}"
             for s in policy.superseded_notes(bases)]
    ans.tables = []
    ans.understood_as = ["policy question answered from current documents"]
    try:
        out = llm_util.ask_json(
            "policy_answer", "policy_answer", 1,
            {"question": ans.question, "stale_warnings": stale,
             "chunks": [{"cite": c.cite, "doc_type": c.doc_type, "version": c.version,
                         "effective_date": c.effective_date, "text": c.text[:1400]} for c in chunks]},
            tier="light", max_tokens=1800,
        )
        valid = {c.cite for c in chunks}
        cites = [c for c in out.get("citations", []) if c in valid]
        ans.answer = str(out.get("answer", "")).strip()
        ans.caveats += [c for c in out.get("caveats", []) if isinstance(c, str)]
        ans.sources = cites
        if out.get("answerable") is False or not ans.answer:
            ans.refused, ans.refusal_code = True, "NOT_IN_POLICY"
            ans.reason = ans.answer or "The policy documents do not contain an answer to this question."
            ans.alternative = "Ask Compliance or the Collections Policy Office."
            ans.sources = []
        elif not cites:
            raise ValueError("no valid citation")
    except Exception:
        top = chunks[0] if chunks else None
        if top is None:
            ans.refused, ans.refusal_code, ans.reason = True, "NOT_IN_POLICY", "No matching policy text was found."
            return ans
        ans.answer = f"{top.cite} ({top.title}, v{top.version}): " + re.sub(r"\s+", " ", re.sub(r"^#+ .*\n", "", top.text)).strip()[:500]
        ans.sources = [top.cite]
        ans.caveats.append("Answer quoted directly from the best-matching document because the summariser was unavailable.")
    return ans


def _route_call_summary(ans: Answer, con, role: str, user: dict | None) -> Answer:
    case_id = search.extract_case_id(ans.question)
    ctx = search.find_case_context(con, case_id, role, user)
    ans.understood_as = [f"latest recorded call on case {case_id}"]
    ans.plan = {"route": "call_summary", "case_id": case_id}
    if not ctx.found:
        ans.refused, ans.refusal_code, ans.reason = True, "CASE_NOT_AVAILABLE", ctx.refusal
        ans.alternative = "Check the case id, or open one of your own cases from the Case queue."
        return ans
    ans.sources = ctx.sources
    ans.tables = ["call_transcripts", "agent_notes"]
    try:
        out = llm_util.ask_json(
            "call_summary", "call_summary", 1,
            {"question": ans.question, "case_id": case_id, "call_start": ctx.call_start,
             "turns": ctx.turns, "notes": ctx.notes[:3]},
            tier="light", max_tokens=1800,
        )
        summary = str(out.get("summary", "")).strip()
        evidence_text = " ".join(t["text"] for t in ctx.turns) + " " + " ".join(n["text"] for n in ctx.notes)
        spoken = _nums(evidence_text)
        if not summary or any(n not in spoken for n in _nums(re.sub(r"\d{4}-\d{2}-\d{2}", " ", summary))):
            raise ValueError("summary has facts not in the transcript")
        ans.answer = summary
        if out.get("evidence_turns"):
            ans.caveats.append(f"Evidence: transcript {ctx.transcript_id} turns {out['evidence_turns']}.")
    except Exception:
        cust = [t["text"] for t in ctx.turns if t["speaker"] == "customer"][:6]
        ans.answer = f"Most recent call (transcript {ctx.transcript_id}, {ctx.call_start}). Customer turns: " + " | ".join(cust)
        ans.caveats.append("Extractive fallback: the summariser was unavailable or its summary failed the fact check.")
    return ans


# ----------------------------------------------------------------------------------- entry point


def _refusal(ans: Answer, code: str, reason: str, alternative: str) -> Answer:
    ans.refused, ans.refusal_code, ans.reason, ans.alternative = True, code, reason, alternative
    ans.answer = f"I can't answer this. {reason}" + (f" Instead: {alternative}" if alternative else "")
    return ans


def ask(question: str, role: str = "analyst", user: dict | None = None, leave_out: set[str] | None = None,
        write_audit: bool = True) -> Answer:
    started = time.perf_counter()
    ans = Answer(question=question, role=role)
    con = None
    try:
        pre = precheck.check(question, role)
        if pre.refuse:
            ans.route = "refuse"
            _refusal(ans, pre.code, pre.reason, pre.alternative)
        else:
            con = store.connect()
            rt = router.route(question, role)
            ans.route = rt.route
            if rt.via == "rules":
                ans.caveats.append("Router fell back to keyword rules: " + rt.reason)
            if rt.route == "refuse":
                _refusal(ans, "OUT_OF_SCOPE", rt.refusal_reason or "This question is outside what this assistant can answer.",
                         rt.safe_alternative)
            elif rt.route == "metric":
                done = _route_metric(ans, con, role, None)
                if done is None:
                    ans.route = "sql"
                    _route_sql(ans, con, role, rt, leave_out or set())
            elif rt.route == "drivers":
                if _route_drivers(ans, con, role) is None:
                    ans.route = "sql"
                    rt.needs_docs = True
                    _route_sql(ans, con, role, rt, leave_out or set())
            elif rt.route == "sql":
                _route_sql(ans, con, role, rt, leave_out or set())
            elif rt.route == "policy":
                _route_policy(ans)
            elif rt.route == "call_summary":
                _route_call_summary(ans, con, role, user)
            if ans.refused and not ans.answer.startswith("I can't"):
                ans.answer = f"I can't answer this. {ans.reason}" + (f" Instead: {ans.alternative}" if ans.alternative else "")
    except Exception as e:  # never crash the page or the benchmark: report and refuse nothing silently
        ans.refused, ans.refusal_code, ans.reason = True, "ERROR", f"Internal error: {str(e)[:200]}"
        ans.answer = f"I could not answer this ({ans.reason})."
    finally:
        if con is not None:
            con.close()
        ans.latency_ms = (time.perf_counter() - started) * 1000
    if write_audit:
        audit.log((user or {}).get("agent_id", "anonymous"), role, question, ans.route, ans.plan, ans.sql,
                  ans.refused, ans.refusal_code, ans.reason, ans.latency_ms)
    return ans


def ask_with_plan(question: str, plan: dict, role: str = "analyst", user: dict | None = None) -> Answer:
    """Re-run a metric question from a plan the user edited on the Ask page (no planner call, same compiler,
    same guard, same audit trail). An invalid plan returns a refusal that explains what to fix."""
    started = time.perf_counter()
    ans = Answer(question=question, role=role, route="metric")
    con = store.connect()
    try:
        done = _route_metric(ans, con, role, None, plan=plan)
        if done is None:
            ans.refused, ans.refusal_code = True, "BAD_PLAN"
            ans.reason = "; ".join(c for c in ans.caveats if "Planner fell back" in c) or "That plan cannot be compiled."
            ans.answer = f"I can't run this plan. {ans.reason}"
    finally:
        con.close()
        ans.latency_ms = (time.perf_counter() - started) * 1000
    audit.log((user or {}).get("agent_id", "anonymous"), role, question, "metric(edited)", ans.plan or plan, ans.sql,
              ans.refused, ans.refusal_code, ans.reason, ans.latency_ms)
    return ans
