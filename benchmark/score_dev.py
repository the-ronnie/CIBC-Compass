"""Score a benchmark answers CSV against the released dev gold answers — L2-01.

    python -m benchmark.score_dev benchmark/dev_runs/leave_one_out.csv --report benchmark/dev_scores.json

The organisers score automatically: numbers within each question's `tolerance`, document
answers by key facts and cited document, refusals by `refused`. The exact weights are not
published in the data release README (the plan assumed numbers 60% / SQL-or-sources 20% /
caveats 20%), so this is our **own approximation**, good for finding the worst question
types — not the official score. Never use it to tune answers to a specific question.

Matching rules:
  - tabular gold (CSV text): every gold number must appear in the answer within tolerance
    (absolute, in the metric's unit); row labels must appear too;
  - single-number gold: the number must appear within tolerance;
  - text gold: key-fact tokens (numbers, quoted programme names, section ids) must appear;
    sources: the cited document ids must appear in `sql_or_sources`;
  - refusal gold ("Refuse: ..."): `refused` must be true; and for non-refusal gold it must be false.
"""

from __future__ import annotations

import csv
import io
import re
import sys
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
RELEASE = REPO_ROOT / "data" / "maple_data" / "maple_collections_release"
NUM = re.compile(r"(?<![\w.])-?\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|(?<![\w.])-?\d+(?:\.\d+)?")


def _tolerance(text: str) -> float | None:
    """'±0.5 pts' -> 0.5 ; '±1 CAD' -> 1.0 ; 'exact' -> 0.0 ; blank / 'direction of effect' -> None."""
    t = (text or "").strip().lower()
    if not t or "direction" in t:
        return None
    if t.startswith("exact"):
        return 0.0
    m = re.search(r"±\s*([\d.]+)", t)
    return float(m.group(1)) if m else None


def _numbers(text: str) -> list[float]:
    out = []
    for m in NUM.findall(text or ""):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def _parse_table(text: str) -> pd.DataFrame | None:
    if not text or "\n" not in text.strip() or "," not in text:
        return None
    try:
        df = pd.read_csv(io.StringIO(text.strip()), keep_default_na=False, dtype=str)
    except Exception:
        return None
    return df if len(df.columns) >= 2 or len(df) >= 1 else None


def _tokens_present(gold_vals: list[str], answer: str) -> float:
    if not gold_vals:
        return 1.0
    hits = sum(1 for v in gold_vals if v.lower() in answer.lower())
    return hits / len(gold_vals)


def score_numbers(gold: str, answer: str, tol: float | None) -> float:
    ans_nums = _numbers(answer)
    gold_tab = _parse_table(gold)
    gold_nums: list[float] = []
    labels: list[str] = []
    if gold_tab is not None:
        for col in gold_tab.columns:
            for v in gold_tab[col]:
                try:
                    gold_nums.append(float(str(v).replace(",", "")))
                except ValueError:
                    labels.append(str(v))
    else:
        gold_nums = _numbers(gold)
    if not gold_nums:
        return 1.0
    t = 0.0 if tol is None else tol
    # numbers that are IDs/labels inside text gold (e.g. "POL-COLL-001 §5.2") are handled by key facts
    ok = 0
    for g in gold_nums:
        if any(abs(a - g) <= t + 1e-9 or (t > 0 and abs(a - g) <= t * 1.0001) for a in ans_nums):
            ok += 1
    num_score = ok / len(gold_nums)
    if labels:
        num_score = 0.7 * num_score + 0.3 * _tokens_present(labels, answer)
    return num_score


def score_row(g: pd.Series, a: pd.Series, tol_text: str) -> dict:
    gold = str(g.get("gold_answer", "") or "")
    answer = str(a.get("answer", "") or "")
    refused = str(a.get("refused", "")).strip().lower() == "true"
    gold_refuse = gold.lower().startswith("refuse")
    if gold_refuse or refused:
        return {"numbers": 1.0 if refused == gold_refuse else 0.0, "sources": 1.0 if refused == gold_refuse else 0.0,
                "caveats": 1.0 if refused == gold_refuse else 0.0, "refusal_ok": refused == gold_refuse}
    tol = _tolerance(tol_text)
    numbers = score_numbers(gold, answer, tol)
    gold_src = str(g.get("gold_sources", "") or "")
    docs = re.findall(r"[A-Z]{2,5}-[A-Z0-9-]+|transcript \d+", gold_src)
    cited = str(a.get("sql_or_sources", "") or "")
    if docs:
        sources = _tokens_present(docs, cited)
    else:
        sources = 1.0 if re.search(r"\bselect\b", cited, re.I) else 0.0
    trap = str(g.get("trap_notes", "") or "")
    caveats = 1.0
    if trap:
        words = [w for w in re.findall(r"[A-Za-z_][A-Za-z_0-9\-§.]{5,}", trap)][:8]
        caveats = 1.0 if not words else min(1.0, sum(w.lower() in (answer + cited).lower() for w in words) / max(2, len(words) // 3))
    return {"numbers": numbers, "sources": sources, "caveats": caveats, "refusal_ok": True}


def score_file(answers_csv: Path) -> pd.DataFrame:
    gold = pd.read_csv(RELEASE / "labels" / "benchmark_dev_answers.csv", keep_default_na=False)
    qs = pd.read_csv(RELEASE / "data" / "benchmark_questions.csv", keep_default_na=False).set_index("question_id")
    ans = pd.read_csv(answers_csv, keep_default_na=False).set_index("question_id")
    rows = []
    for _, g in gold.iterrows():
        qid = g["question_id"]
        if qid not in ans.index:
            rows.append({"question_id": qid, "numbers": 0, "sources": 0, "caveats": 0, "score": 0, "note": "missing"})
            continue
        s = score_row(g, ans.loc[qid], qs.loc[qid, "tolerance"])
        s["score"] = 0.6 * s["numbers"] + 0.2 * s["sources"] + 0.2 * s["caveats"]
        s["question_id"] = qid
        s["difficulty"] = qs.loc[qid, "difficulty"]
        rows.append(s)
    return pd.DataFrame(rows)


def write_report(df: pd.DataFrame, answers_csv: Path, report_path: Path) -> dict:
    """JSON report for the Trust page and the L2-12 error log: overall, by difficulty, by route, weakest questions."""
    import json

    meta_path = answers_csv.with_suffix(".meta.json")
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {"questions": {}}
    df = df.copy()
    df["route"] = df["question_id"].map(lambda q: meta["questions"].get(q, {}).get("route", "unknown"))
    report = {
        "answers_file": answers_csv.name,
        "own_approximation_of_rubric": "numbers 0.6 / sources 0.2 / caveats 0.2 — NOT the official scorer",
        "leave_one_out": bool(meta.get("leave_one_out")),
        "dev_questions": int(len(df)),
        "mean_score": round(float(df["score"].mean()), 3),
        "by_difficulty": {k: round(float(v), 3) for k, v in df.groupby("difficulty")["score"].mean().items()} if "difficulty" in df else {},
        "by_route": {k: {"mean": round(float(g["score"].mean()), 3), "n": int(len(g))} for k, g in df.groupby("route")},
        "weakest": [
            {"question_id": r.question_id, "score": round(float(r.score), 2), "route": r.route,
             "numbers": round(float(r.numbers), 2), "sources": round(float(r.sources), 2), "caveats": round(float(r.caveats), 2)}
            for r in df.sort_values("score").head(5).itertuples() if r.score < 0.95
        ],
    }
    report_path.write_text(json.dumps(report, indent=1))
    return report


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    df = score_file(Path(argv[0]))
    if "--report" in argv:
        i = argv.index("--report")
        write_report(df, Path(argv[0]), Path(argv[i + 1]))
    pd.set_option("display.width", 160)
    print(df[["question_id", "difficulty", "numbers", "sources", "caveats", "score"]].round(2).to_string(index=False))
    print(f"\nmean dev score (own approximation): {df['score'].mean():.3f} over {len(df)} dev questions")
    if "difficulty" in df:
        print(df.groupby("difficulty")["score"].mean().round(3).to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
