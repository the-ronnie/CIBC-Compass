"""Verified-query bank retrieval (few-shot examples for the long-tail SQL writer) — L2-05.

`insight/query_bank/*.sql` hold verified DuckDB queries, each with a `-- question:` header.
`similar(question, k)` returns the k most similar by TF-IDF cosine. `exclude` lets the
benchmark's leave-one-out mode hide a question's own entry so the dev score stays honest.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

BANK_DIR = Path(__file__).resolve().parents[1] / "query_bank"


@lru_cache(maxsize=1)
def _load() -> tuple[list[dict], TfidfVectorizer, object]:
    entries = []
    for f in sorted(BANK_DIR.glob("*.sql")):
        text = f.read_text(encoding="utf-8")
        q = next((l[len("-- question:"):].strip() for l in text.splitlines() if l.startswith("-- question:")), f.stem)
        trap = next((l[len("-- trap:"):].strip() for l in text.splitlines() if l.startswith("-- trap:")), "")
        sql = "\n".join(l for l in text.splitlines() if not l.startswith("--")).strip()
        entries.append({"id": f.stem, "question": q, "trap": trap, "sql": sql})
    vec = TfidfVectorizer(ngram_range=(1, 2), stop_words="english", sublinear_tf=True)
    mat = vec.fit_transform([e["question"] + " " + e["trap"] for e in entries])
    return entries, vec, mat


def similar(question: str, k: int = 4, exclude: set[str] | None = None) -> list[dict]:
    entries, vec, mat = _load()
    sims = cosine_similarity(vec.transform([question]), mat)[0]
    ranked = sorted(range(len(entries)), key=lambda i: -sims[i])
    out = []
    for i in ranked:
        if exclude and entries[i]["id"] in exclude:
            continue
        if sims[i] <= 0 and out:
            break
        out.append({**entries[i], "score": float(sims[i])})
        if len(out) >= k:
            break
    return out
