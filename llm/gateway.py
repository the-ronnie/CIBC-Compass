"""LLM gateway — P0-05. Every LLM call in this project goes through `call()`.

`call(purpose, prompt_name, version, inputs, model_tier)`:
    1. masks PII in `inputs` (regex always on; Microsoft Presidio layered on
       top if it's installed) before anything leaves this process,
    2. calls the configured provider/model for the requested tier,
    3. logs purpose, model, prompt version, tokens, latency and cost to
       `ops.llm_calls` in the shared DuckDB file,
    4. enforces a running budget cap (`LLM_BUDGET_CAP_USD` in .env); once the
       cumulative logged cost reaches the cap, further calls raise instead of
       spending more.

Two tiers, mapped to model names in .env (LLM_MODEL_FRONTIER / LLM_MODEL_LIGHT,
falling back to provider-specific defaults if unset):
    "frontier" — field mapping (L1-03), router/planner (L2-04/05) — accuracy matters most
    "light"    — answerer, note/transcript scoring, explanation polish — volume matters most

Providers (LLM_PROVIDER in .env): "anthropic" (Messages API, SDK) or "gemini"
(plain REST — no extra SDK dependency). Add a branch in `call()` and a
`_call_<provider>()` function to support another one.

Note the distinction from docs/ai_tools_log.md: that file logs AI tools used
to *write* this repo (build-time, one line per human use). `ops.llm_calls`
logs calls the *built system* makes at runtime. Both are required; they are
not the same log.
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any, Literal

import duckdb
from dotenv import load_dotenv

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[1]

_db_path = Path(os.environ.get("DUCKDB_PATH", "data/compass.duckdb"))
# Relative paths mean "relative to the repo root", not to the process cwd.
DUCKDB_PATH = str(_db_path if _db_path.is_absolute() else REPO_ROOT / _db_path)
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "anthropic")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
_DEFAULT_MODELS = {
    "anthropic": {"frontier": "claude-opus-4-5", "light": "claude-haiku-4-5"},
    "gemini": {"frontier": "gemini-flash-latest", "light": "gemini-flash-latest"},
}
_provider_defaults = _DEFAULT_MODELS.get(LLM_PROVIDER, _DEFAULT_MODELS["anthropic"])
LLM_MODEL_FRONTIER = (
    os.environ.get("LLM_MODEL_FRONTIER") or os.environ.get("LLM_MODEL") or _provider_defaults["frontier"]
)
LLM_MODEL_LIGHT = (
    os.environ.get("LLM_MODEL_LIGHT") or os.environ.get("LLM_MODEL") or _provider_defaults["light"]
)
BUDGET_CAP_USD = float(os.environ.get("LLM_BUDGET_CAP_USD", "20.00"))

ModelTier = Literal["frontier", "light"]

# Rough per-1K-token USD prices, good enough to drive a budget cap display
# (not an invoice — check the real bill / free-tier status on the provider's
# console). Update if the team changes models in .env.
_PRICE_PER_1K: dict[str, dict[str, float]] = {
    LLM_MODEL_FRONTIER: {"in": 0.015, "out": 0.075},
    LLM_MODEL_LIGHT: {"in": 0.0008, "out": 0.004},
    "gemini-flash-latest": {"in": 0.0001, "out": 0.0004},
    "gemini-pro-latest": {"in": 0.00125, "out": 0.01},
}
_DEFAULT_PRICE = {"in": 0.01, "out": 0.03}


class BudgetExceeded(RuntimeError):
    """Raised by call() once cumulative logged cost reaches LLM_BUDGET_CAP_USD."""


# ---------------------------------------------------------------------------
# PII masking — regex first (always on, zero extra dependencies), Presidio
# layered on top when it's installed. See config/protected_columns.yaml for
# the structured-column blocklist this module does not handle (this module
# only masks free text going into LLM prompts).
# ---------------------------------------------------------------------------

_REGEX_PATTERNS: dict[str, re.Pattern] = {
    "EMAIL": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "PHONE": re.compile(r"(?<!\d)(\+?1?[\s.-]?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4})(?!\d)"),
    "SIN_OR_SSN": re.compile(r"\b\d{3}[\s-]\d{3}[\s-]\d{3}\b"),
    "POSTAL_CODE": re.compile(r"\b[A-Za-z]\d[A-Za-z][ -]?\d[A-Za-z]\d\b"),
    "LONG_ID_NUMBER": re.compile(r"\b\d{9,19}\b"),
}

# Lazy-loaded so this module stays importable without the (heavier,
# spacy-model-dependent) Presidio stack during early build hours.
_presidio_analyzer: Any = None
_presidio_anonymizer: Any = None
_presidio_load_attempted = False


def _load_presidio():
    global _presidio_analyzer, _presidio_anonymizer, _presidio_load_attempted
    if _presidio_load_attempted:
        return _presidio_analyzer, _presidio_anonymizer
    _presidio_load_attempted = True
    try:
        from presidio_analyzer import AnalyzerEngine
        from presidio_anonymizer import AnonymizerEngine

        _presidio_analyzer = AnalyzerEngine()
        _presidio_anonymizer = AnonymizerEngine()
    except Exception:
        _presidio_analyzer, _presidio_anonymizer = None, None
    return _presidio_analyzer, _presidio_anonymizer


def mask_pii(text: str) -> str:
    """Regex-mask common PII, then run Presidio over what's left if installed."""
    if not text:
        return text

    masked = text
    for label, pattern in _REGEX_PATTERNS.items():
        masked = pattern.sub(f"[{label}]", masked)

    analyzer, anonymizer = _load_presidio()
    if analyzer and anonymizer:
        results = analyzer.analyze(text=masked, language="en")
        if results:
            masked = anonymizer.anonymize(text=masked, analyzer_results=results).text
    return masked


def _mask_inputs(inputs: Any) -> Any:
    if isinstance(inputs, str):
        return mask_pii(inputs)
    if isinstance(inputs, dict):
        return {k: _mask_inputs(v) for k, v in inputs.items()}
    if isinstance(inputs, list):
        return [_mask_inputs(v) for v in inputs]
    return inputs


# ---------------------------------------------------------------------------
# ops.llm_calls logging + budget cap
# ---------------------------------------------------------------------------

def _is_lock_error(error: BaseException) -> bool:
    """DuckDB's "another process has the file" message differs by platform: Linux/macOS say "Could not set lock
    on file", Windows says "File is already open in <exe> (PID n)", with no word "lock" in it."""
    text = str(error).lower()
    return any(marker in text for marker in ("lock", "already open", "being used by another process"))


def _open_db() -> duckdb.DuckDBPyConnection:
    """DuckDB allows one writer process at a time; several of us (benchmark, app, pipelines) share this file,
    so wait briefly for the lock instead of failing the whole LLM call."""
    last: Exception | None = None
    for attempt in range(40):
        try:
            return duckdb.connect(DUCKDB_PATH)
        except duckdb.IOException as e:
            if not _is_lock_error(e):
                raise
            last = e
            time.sleep(0.25 + 0.05 * attempt)
    raise last  # type: ignore[misc]


def _connect() -> duckdb.DuckDBPyConnection:
    con = _open_db()
    con.execute("CREATE SCHEMA IF NOT EXISTS ops")
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS ops.llm_calls (
            call_id         VARCHAR,
            purpose         VARCHAR,
            model           VARCHAR,
            prompt_name     VARCHAR,
            prompt_version  VARCHAR,
            tokens_in       BIGINT,
            tokens_out      BIGINT,
            cost_usd        DOUBLE,
            latency_ms      DOUBLE,
            ts              TIMESTAMP
        )
        """
    )
    return con


def _spent_so_far(con: duckdb.DuckDBPyConnection) -> float:
    row = con.execute("SELECT COALESCE(SUM(cost_usd), 0.0) FROM ops.llm_calls").fetchone()
    return float(row[0]) if row else 0.0


def _estimate_cost(model: str, tokens_in: int, tokens_out: int) -> float:
    price = _PRICE_PER_1K.get(model, _DEFAULT_PRICE)
    return (tokens_in / 1000) * price["in"] + (tokens_out / 1000) * price["out"]


# ---------------------------------------------------------------------------
# Provider call. Anthropic only for now (LLM_PROVIDER in .env); add a branch
# here if the team picks a second provider.
# ---------------------------------------------------------------------------

def _call_anthropic(model: str, system: str, user_content: str, max_tokens: int) -> tuple[str, int, int]:
    import anthropic

    client = anthropic.Anthropic(api_key=LLM_API_KEY)
    resp = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system or "You are a helpful assistant.",
        messages=[{"role": "user", "content": user_content}],
    )
    text = "".join(block.text for block in resp.content if getattr(block, "type", None) == "text")
    return text, resp.usage.input_tokens, resp.usage.output_tokens


def _redact(text: str) -> str:
    """Never let the API key reach logs, answers or CSVs (it used to ride in the request URL)."""
    return text.replace(LLM_API_KEY, "<redacted>") if LLM_API_KEY else text


class LLMError(RuntimeError):
    """Provider call failed; message is safe to show (key redacted). `status` is the HTTP status if any."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def _call_gemini(model: str, system: str, user_content: str, max_tokens: int) -> tuple[str, int, int]:
    import requests

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": user_content}]}],
        "generationConfig": {"maxOutputTokens": max_tokens},
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}

    # Key goes in a header, not the query string, so it cannot appear in error URLs.
    headers = {"x-goog-api-key": LLM_API_KEY}
    resp = None
    for attempt in range(4):  # short backoff on rate limits / transient server errors
        # (connect, read): a short connect timeout so an unreachable address (seen with IPv6 on Windows) is skipped
        # in seconds instead of stalling the page for minutes; the model still gets 90 s to answer.
        resp = requests.post(url, headers=headers, json=body, timeout=(5, 90))
        if resp.status_code in (500, 502, 503, 504) or (resp.status_code == 429 and "PerMinute" in resp.text):
            time.sleep(2 ** attempt * 3)
            continue
        break
    if resp.status_code != 200:
        tag = "[DAILY_QUOTA] " if resp.status_code == 429 and "PerDay" in resp.text else ""
        raise LLMError(f"{model}: HTTP {resp.status_code} {tag}{_redact(resp.text)[:300]}", resp.status_code)
    data = resp.json()

    candidates = data.get("candidates") or []
    parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
    text = "".join(p.get("text", "") for p in parts)

    usage = data.get("usageMetadata", {})
    tokens_in = usage.get("promptTokenCount", 0)
    # Gemini 3 "thinks" before it answers and bills those tokens as output, and they count against
    # maxOutputTokens too: a tiny max_tokens can leave nothing for the answer (empty text). Count them
    # in the usage we log, so the cost and token figures on the Trust page are not understated.
    tokens_out = usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)
    return text, tokens_in, tokens_out


def call(
    purpose: str,
    prompt_name: str,
    version: str,
    inputs: dict,
    model_tier: ModelTier = "light",
    system: str = "",
    max_tokens: int = 1024,
    model: str | None = None,
) -> dict:
    """The one function every layer uses to talk to an LLM.

    purpose     short tag, e.g. "field_mapping", "router", "note_label" — shown
                in ops.llm_calls and the Trust page's cost breakdown
    prompt_name name of the prompt template (lives in llm/prompts/<prompt_name>_v<N>.md)
    version     the prompt version string (keep in sync with the file's <N>)
    inputs      dict merged into the prompt; every string value is PII-masked
                before it is sent anywhere
    model_tier  "frontier" for field mapping / routing / planning, "light" for
                high-volume calls (answerer, note/transcript scoring, polish)
    system      system prompt / instructions — not masked, so it must never
                contain customer data itself
    """
    if not LLM_API_KEY:
        raise RuntimeError(
            "LLM_API_KEY is not set. Copy .env.example to .env and fill it in "
            "before any code path calls llm.gateway.call()."
        )

    # `model` overrides the tier's configured model (used to fall back when one model's quota is exhausted).
    model = model or (LLM_MODEL_FRONTIER if model_tier == "frontier" else LLM_MODEL_LIGHT)
    masked_inputs = _mask_inputs(inputs)
    user_content = json.dumps(masked_inputs, default=str)

    con = _connect()
    try:
        spent = _spent_so_far(con)
        if spent >= BUDGET_CAP_USD:
            raise BudgetExceeded(
                f"LLM budget cap (${BUDGET_CAP_USD:.2f}) reached (${spent:.2f} logged so far). "
                "Raise LLM_BUDGET_CAP_USD in .env if this is expected."
            )

        started = time.perf_counter()
        if LLM_PROVIDER == "anthropic":
            text, tokens_in, tokens_out = _call_anthropic(model, system, user_content, max_tokens)
        elif LLM_PROVIDER == "gemini":
            text, tokens_in, tokens_out = _call_gemini(model, system, user_content, max_tokens)
        else:
            raise NotImplementedError(f"LLM_PROVIDER={LLM_PROVIDER!r} is not wired up yet")
        latency_ms = (time.perf_counter() - started) * 1000

        cost = _estimate_cost(model, tokens_in, tokens_out)
        con.execute(
            "INSERT INTO ops.llm_calls VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, now())",
            [
                str(uuid.uuid4()),
                purpose,
                model,
                prompt_name,
                version,
                tokens_in,
                tokens_out,
                cost,
                latency_ms,
            ],
        )

        return {
            "text": text,
            "model": model,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "cost_usd": cost,
            "latency_ms": latency_ms,
        }
    finally:
        con.close()
