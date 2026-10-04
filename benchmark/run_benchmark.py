"""Benchmark runner — L2-01 / L2-14. One command, the SAME code path as the Ask page (`insight.answer.ask`).

    make benchmark                                   # all 50 questions -> submission/benchmark_answers.csv
    make benchmark QUESTIONS=<questions.csv>         # any file with question_id, question_text
    python -m benchmark.run_benchmark [questions.csv] [--out submission/benchmark_answers.csv]
                                      [--only BQ-003,BQ-004] [--leave-one-out] [--workers 3]

Input: a CSV with at least `question_id, question_text`. Default: `benchmark/questions/all_questions.csv`, the 35
released questions plus the 15 extra ones, so a plain `make benchmark` always rewrites the complete submission file.
Output: `question_id, answer, sql_or_sources, refused` in the organisers' template format, one row per
question, in input order. No hand edits — the file is written only by this script, and every question is
also recorded in `ops.audit_log` like any Ask question.

`--leave-one-out` hides each dev question's own entry in the verified-query bank while answering it, so
the dev score reflects how the system does on questions it has not been shown (use it for honest scoring;
the final run for submission does not need it because using the released dev answers is allowed).
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
RELEASED_QUESTIONS = (
    REPO_ROOT / "data" / "maple_data" / "maple_collections_release" / "data" / "benchmark_questions.csv"
)
ALL_QUESTIONS = REPO_ROOT / "benchmark" / "questions" / "all_questions.csv"   # released + the 15 extra questions
DEFAULT_QUESTIONS = ALL_QUESTIONS if ALL_QUESTIONS.exists() else RELEASED_QUESTIONS
ANSWERS_DIR = REPO_ROOT / "benchmark" / "answers"
COLUMNS = ["question_id", "answer", "sql_or_sources", "refused"]
BENCH_ROLE = "analyst"   # portfolio scope, no direct PII: the role a data analyst asking these questions would have


def _bank_id(qid: str) -> str:
    return qid.lower().replace("-", "_")


def answer_one(row: dict, leave_one_out: bool) -> dict:
    from insight.answer import ask

    exclude = {_bank_id(row["question_id"])} if leave_one_out else None
    started = time.time()
    a = ask(row["question_text"], BENCH_ROLE, leave_out=exclude)
    text = a.answer
    if a.caveats and not a.refused:
        text += "\n\nCaveats: " + " | ".join(a.caveats)
    return {
        "question_id": row["question_id"],
        "answer": text,
        "sql_or_sources": a.sql_or_sources if not a.refused else (f"Refused ({a.refusal_code}): {a.reason}"),
        "refused": "true" if a.refused else "false",
        "_route": a.route,
        "_secs": round(time.time() - started, 1),
    }


def validate(out_csv: Path, questions: pd.DataFrame) -> list[str]:
    """Problems that would make the file invalid; empty list = OK."""
    problems = []
    df = pd.read_csv(out_csv, keep_default_na=False, dtype=str)
    if list(df.columns) != COLUMNS:
        problems.append(f"columns are {list(df.columns)}, expected {COLUMNS}")
    missing = set(questions["question_id"]) - set(df["question_id"])
    if missing:
        problems.append(f"missing question_ids: {sorted(missing)}")
    if df["question_id"].duplicated().any():
        problems.append("duplicate question_ids")
    bad = df[~df["refused"].isin(["true", "false"])]
    if len(bad):
        problems.append(f"`refused` must be true/false for: {bad['question_id'].tolist()}")
    empty = df[(df["answer"].str.strip() == "")]
    if len(empty):
        problems.append(f"empty answers: {empty['question_id'].tolist()}")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("questions", nargs="?", default=os.environ.get("QUESTIONS") or str(DEFAULT_QUESTIONS))
    ap.add_argument("--out", default=None)
    ap.add_argument("--only", default=None, help="comma-separated question ids")
    ap.add_argument("--leave-one-out", action="store_true")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--meta", action="store_true", help="also write <out>.meta.json (route and seconds per question)")
    args = ap.parse_args(argv)

    qpath = Path(args.questions)
    questions = pd.read_csv(qpath, keep_default_na=False, dtype=str)
    # the extra-questions file may name the text column differently; accept the obvious spellings
    if "question_text" not in questions.columns:
        alt = next((c for c in ("question", "text", "question_en", "prompt") if c in questions.columns), None)
        if alt is None or "question_id" not in questions.columns:
            raise SystemExit(f"{qpath} needs columns question_id and question_text (found {list(questions.columns)})")
        questions = questions.rename(columns={alt: "question_text"})
    if args.only:
        questions = questions[questions["question_id"].isin(args.only.split(","))]
    out = Path(args.out) if args.out else ANSWERS_DIR / f"{qpath.stem}_answers.csv"
    out.parent.mkdir(parents=True, exist_ok=True)

    rows = questions.to_dict("records")
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        results = list(pool.map(lambda r: answer_one(r, args.leave_one_out), rows))

    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, quoting=csv.QUOTE_MINIMAL)
        w.writeheader()
        for r in results:
            w.writerow({k: r[k] for k in COLUMNS})

    import json as _json

    meta = {r["question_id"]: {"route": r["_route"], "seconds": r["_secs"], "refused": r["refused"]} for r in results}
    if args.leave_one_out or args.meta:  # dev scoring needs the routes; the submission folder must hold only the CSV
        out.with_suffix(".meta.json").write_text(_json.dumps({"leave_one_out": args.leave_one_out, "questions": meta}, indent=1))
    for r in results:
        print(f"{r['question_id']:8s} {r['_route']:12s} refused={r['refused']:5s} {r['_secs']:5.1f}s")
    problems = validate(out, questions)
    print(f"\nwrote {out} ({len(results)} rows, {time.time() - t0:.0f}s)")
    if problems:
        print("INVALID:", *problems, sep="\n  - ")
        return 1
    print("template check: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
