"""Policy RAG over `reference_documents` — L2-08.

Chunks every document by section (`## §x.y` headings, FAQ `**Qn.` items, table rows kept whole),
keeps only CURRENT versions (superseded_by empty), and ranks by TF-IDF cosine with a small boost
for authority (policy > procedure/terms > regulatory > script > FAQ). Each chunk carries doc id,
section, version, effective date and language so answers can cite `POL-COLL-004 §4.2`.

Superseded versions are never returned by `search()`; `superseded_notes()` lists them so the
answerer can warn when a stale copy (v4.1, script v1.0, the FAQ's "6 months") disagrees.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from insight.store import RELEASE_DIR

_AUTHORITY = {"policy": 1.0, "hardship_programme_terms": 0.95, "procedure": 0.95, "regulatory_summary": 0.85,
              "call_script": 0.8, "data_contract": 0.6, "incident_report": 0.8, "release_note": 0.8, "faq": 0.7}
_FRENCH = re.compile(r"[àâçéèêëîïôûùüœ]|\b(quel|quelle|quels|comment|est-ce|combien|clients?|politique|paiement|difficult)", re.I)


@dataclass
class Chunk:
    doc_id: str
    base_id: str       # doc id without version/language suffix, e.g. POL-COLL-004
    section: str
    title: str
    version: str
    language: str
    doc_type: str
    effective_date: str
    text: str

    @property
    def cite(self) -> str:
        return f"{self.base_id} {self.section}".strip()


def _split(text: str) -> list[tuple[str, str]]:
    text = re.sub(r"^>.*\n", "", text, flags=re.M)
    parts: list[tuple[str, str]] = []
    if re.search(r"^## ", text, re.M):
        for block in re.split(r"(?m)^(?=## )", text):
            m = re.match(r"## (§[\d.]+|\S+)\s*(.*)", block)
            if m:
                parts.append((m.group(1), block.strip()))
        head = re.split(r"(?m)^## ", text)[0].strip()
        if head:
            parts.append(("§0", head))
    elif re.search(r"\*\*Q\d", text):
        for block in re.split(r"(?m)^(?=\*\*Q\d)", text):
            m = re.match(r"\*\*(Q\d+)", block)
            if m:
                parts.append((m.group(1), block.strip()))
    elif "|" in text and "---" in text:
        for line in text.splitlines():
            if line.startswith("| HP-"):
                parts.append((line.split("|")[1].strip(), line.strip()))
        parts.append(("§1", text.strip()))
    else:
        parts.append(("§1", text.strip()))
    return parts


@lru_cache(maxsize=1)
def _index():
    docs = pd.read_csv(RELEASE_DIR / "data" / "reference_documents.csv", keep_default_na=False)
    chunks: list[Chunk] = []
    superseded: list[dict] = []
    for _, d in docs.iterrows():
        base = re.sub(r"(-V\d+\.\d+|-FR|-QC)$", "", d.doc_id)
        path = RELEASE_DIR / "files" / d.file_path
        if not path.exists():
            continue
        if d.superseded_by:
            superseded.append({"doc_id": d.doc_id, "base_id": base, "version": str(d.version),
                               "superseded_by": d.superseded_by, "text": path.read_text(encoding="utf-8")})
            continue
        for sec, body in _split(path.read_text(encoding="utf-8")):
            chunks.append(Chunk(d.doc_id, base, sec, d.title, str(d.version), d.language, d.doc_type,
                                str(d.effective_date), body))
    vec = TfidfVectorizer(ngram_range=(1, 2), stop_words="english", sublinear_tf=True)
    mat = vec.fit_transform([f"{c.title} {c.section} {c.text}" for c in chunks])
    return chunks, vec, mat, superseded


def search(question: str, k: int = 5, language: str | None = None) -> list[Chunk]:
    chunks, vec, mat, _ = _index()
    lang = language or ("FR" if _FRENCH.search(question) else "EN")
    sims = cosine_similarity(vec.transform([question]), mat)[0]
    scored = []
    for i, c in enumerate(chunks):
        if c.language != lang and not (lang == "FR" and c.language == "EN"):
            continue
        if lang == "EN" and c.language != "EN":
            continue
        scored.append((sims[i] * _AUTHORITY.get(c.doc_type, 0.8), i))
    scored.sort(reverse=True)
    return [chunks[i] for s, i in scored[:k] if s > 0]


def superseded_notes(base_ids: set[str]) -> list[dict]:
    """Superseded documents for the given base ids — shown as 'stale copy says X' warnings."""
    _, _, _, sup = _index()
    return [s for s in sup if s["base_id"] in base_ids]


def faq_conflicts() -> str:
    return "FAQ-COLL-001 is current but non-authoritative: where it disagrees with a policy, procedure or terms document the policy wins."
