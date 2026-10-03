"""L3-05 LLM tier — transcript signals through llm/gateway.py (PII masked, logged, budget-capped).

Only calls the rule tier can't settle (`needs_llm`) plus the labelled
evaluation calls go to the LLM. Calls are batched (BATCH per request) and
paced (PAUSE_S between requests) to stay inside the free-tier rate limit.
Results are cached in data/llm_cache/<prompt>_<version>.jsonl, so a re-run
never pays twice. The batch job (`python -m features.text.transcript_llm`)
holds no DuckDB connection, so it can run for an hour beside other work.
"""

from __future__ import annotations

import json
import re
import time

import pandas as pd

from features.db import DATA_DIR
from llm import gateway

PROMPT_NAME = "transcript_signals"
PROMPT_VERSION = "v1"
BATCH = 8
PAUSE_S = 7.0
SYSTEM = (gateway.REPO_ROOT / "llm" / "prompts" / f"{PROMPT_NAME}_{PROMPT_VERSION}.md").read_text(encoding="utf-8")


def _parse(text: str) -> list[dict]:
    m = re.search(r"\[.*\]", text, re.S)
    return json.loads(m.group(0)) if m else []


def _targets(rules: pd.DataFrame, limit: int) -> list[str]:
    labelled = pd.read_csv(
        DATA_DIR / "labels" / "call_transcripts_labels_public_500.csv", dtype=str, usecols=["transcript_id"]
    ).transcript_id.tolist()
    flagged = rules.loc[rules.needs_llm, "transcript_id"].tolist()
    ordered = list(dict.fromkeys(flagged + labelled))
    return ordered[:limit]


CACHE_DIR = gateway.REPO_ROOT / "data" / "llm_cache"
CACHE = CACHE_DIR / f"{PROMPT_NAME}_{PROMPT_VERSION}.jsonl"
TARGETS = CACHE_DIR / f"{PROMPT_NAME}_targets.parquet"


def read_cache() -> dict[str, dict]:
    out = {}
    if CACHE.exists():
        for line in CACHE.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                out[str(r["id"])] = r
    return out


def prepare(con, rules: pd.DataFrame, limit: int = 800) -> int:
    """Export the target calls' turns so the batch job needs no DB connection."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    targets = _targets(rules, limit)
    con.execute(
        f"COPY (SELECT transcript_id, turn_index, speaker, start_sec, text FROM features.transcript_turns "
        f"WHERE transcript_id IN (SELECT unnest(?)) ORDER BY transcript_id, turn_index) TO '{TARGETS.as_posix()}'",
        [targets],
    )
    return len(targets)


def send_batches() -> None:
    """Background job: send uncached target calls to the LLM, append to the JSONL cache."""
    turns = pd.read_parquet(TARGETS)
    cached = read_cache()
    by_call = {tid: g for tid, g in turns.groupby("transcript_id")}
    todo = [t for t in by_call if t not in cached]
    print(f"{len(by_call)} targets, {len(cached)} cached, {len(todo)} to send", flush=True)
    for i in range(0, len(todo), BATCH):
        batch = todo[i : i + BATCH]
        payload = {"calls": [{"id": tid, "turns": [f"{r.turn_index}. {r.speaker}: {r.text}"
                                                   for r in by_call[tid].itertuples()]} for tid in batch]}
        results = []
        for attempt in range(5):
            try:
                resp = gateway.call("transcript_signals", PROMPT_NAME, PROMPT_VERSION, payload,
                                    model_tier="light", system=SYSTEM, max_tokens=4096)
                results = _parse(resp["text"])
                break
            except gateway.BudgetExceeded:
                raise
            except Exception as e:  # rate limit, DB busy, malformed JSON: back off, retry
                print(f"  batch {i // BATCH + 1}: attempt {attempt + 1} failed: {str(e)[:100]}", flush=True)
                time.sleep(PAUSE_S * (attempt + 2))
        with open(CACHE, "a", encoding="utf-8") as f:
            for r in results:
                if str(r.get("id")) in batch:
                    f.write(json.dumps(r) + "\n")
        print(f"  batch {i // BATCH + 1}/{(len(todo) + BATCH - 1) // BATCH}: {len(results)} results", flush=True)
        time.sleep(PAUSE_S)


def run_llm(con, rules: pd.DataFrame, limit: int = 800) -> pd.DataFrame:
    """Turn cached LLM results into rows shaped like the rule tier's (no API calls)."""
    cached = read_cache()
    targets = [t for t in _targets(rules, limit) if t in cached]
    base = rules.set_index("transcript_id")
    turn_sec = {
        (r[0], r[1]): (r[2], r[3])
        for r in con.execute(
            "SELECT transcript_id, turn_index, start_sec, text FROM features.transcript_turns "
            "WHERE transcript_id IN (SELECT unnest(?))", [targets]
        ).fetchall()
    }

    def ev(tid, turn):
        try:
            turn = int(turn)
        except (TypeError, ValueError):
            return json.dumps(None)
        sec, text = turn_sec.get((tid, turn), (None, None))
        return json.dumps([turn, sec, text])

    rows = []
    for tid in targets:
        if tid not in base.index:
            continue
        r, b = cached[tid], base.loc[tid]
        rows.append({
            **b.to_dict(),
            "transcript_id": tid,
            "extractor": f"llm_{PROMPT_NAME}_{PROMPT_VERSION}",
            "hardship_level": r.get("hardship_level") or "none",
            "hardship_reason": r.get("hardship_reason"),
            "hardship_evidence": ev(tid, r.get("hardship_turn")),
            "dispute_flag": bool(r.get("dispute_flag")),
            "dispute_type": r.get("dispute_type"),
            "dispute_evidence": ev(tid, r.get("dispute_turn")),
            "ptp_intent_strength": r.get("ptp_intent_strength"),
            "sentiment": r.get("sentiment") or b["sentiment"],
            "needs_llm": False,
        })
    return pd.DataFrame(rows)


if __name__ == "__main__":
    send_batches()
