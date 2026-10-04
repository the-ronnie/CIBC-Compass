"""Thin helpers over `llm.gateway.call` for Layer 2: versioned prompt files and JSON replies.

Every LLM call still goes through the gateway (PII masking, ops.llm_calls log, budget cap).
Prompts live in `llm/prompts/<name>_v<N>.md`; the version string logged is the file's N.
Gemini counts internal "thinking" tokens against max_tokens, so keep generous limits.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from llm import gateway

PROMPT_DIR = Path(__file__).resolve().parents[1] / "llm" / "prompts"
CACHE_DIR = Path(__file__).resolve().parents[1] / "data" / "llm_cache"

# Free-tier quotas are per model and tiny (20 requests/day on some), so on a quota/availability error
# the call moves to the next model in the chain. Override with LLM_FALLBACK_MODELS=a,b,c in .env.
# gemma-4-31b-it was measured at ~6 minutes per call and no better answers, so it is not in the default chain.
# Free-tier daily quotas are per model; newer flash models still had quota when the older ones ran out.
_FRONTIER_CHAIN = ["gemini-3.6-flash", "gemini-3.7-flash", "gemini-3.8-flash", "gemini-3.5-flash", "gemini-3-flash-preview",
                   "gemini-3.1-flash-lite", "gemini-flash-lite-latest"]
# light tasks (answer text, routing, planning) run on the lite models, which have a 25x larger free daily quota
_LIGHT_CHAIN = ["gemini-3.1-flash-lite", "gemini-flash-lite-latest", "gemini-3.6-flash", "gemini-3.7-flash", "gemini-3.5-flash"]
_DEAD: set[str] = set()   # models whose DAILY quota is exhausted in this process: skipped instantly, not retried


def _chain(tier: str) -> list[str | None]:
    primary = gateway.LLM_MODEL_FRONTIER if tier == "frontier" else gateway.LLM_MODEL_LIGHT
    extra = [m.strip() for m in os.environ.get("LLM_FALLBACK_MODELS", "").split(",") if m.strip()]
    if gateway.LLM_PROVIDER != "gemini":
        return [None]
    chain = [primary] + (extra or (_FRONTIER_CHAIN if tier == "frontier" else _LIGHT_CHAIN))
    return [m for m in dict.fromkeys(chain) if m not in _DEAD] or list(dict.fromkeys(chain))


def _cache_get(key: str) -> str | None:
    if os.environ.get("LLM_CACHE", "on").lower() == "off":
        return None
    f = CACHE_DIR / f"{key}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))["text"] if f.exists() else None
    except Exception:
        return None


def _cache_put(key: str, text: str) -> None:
    if os.environ.get("LLM_CACHE", "on").lower() == "off":
        return
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        (CACHE_DIR / f"{key}.json").write_text(json.dumps({"text": text}), encoding="utf-8")
    except Exception:
        pass


def _call(purpose: str, prompt: str, version: int, inputs: dict, tier: str, system: str, max_tokens: int, cache: bool = True) -> str:
    """gateway.call with response cache (keyed on prompt text + inputs, not on model) and model fallback."""
    key = hashlib.sha256(json.dumps([system, inputs, max_tokens], sort_keys=True, default=str).encode()).hexdigest()[:40]
    hit = _cache_get(key) if cache else None
    if hit is not None:
        return hit
    last: Exception | None = None
    for model in _chain(tier):
        try:
            res = gateway.call(purpose, prompt, str(version), inputs, tier, system=system, max_tokens=max_tokens, model=model)
            if res["text"].strip():
                if cache:
                    _cache_put(key, res["text"])
                return res["text"]
            last = RuntimeError(f"{model}: empty reply")
        except gateway.BudgetExceeded:
            raise
        except gateway.LLMError as e:
            last = e
            if e.status == 429 and "DAILY_QUOTA" in str(e) and model:
                _DEAD.add(model)  # out of daily quota: do not try it again in this process
            if e.status not in (429, 404, 500, 502, 503, 504, 400):
                raise
        except Exception as e:  # network errors etc.
            last = e
    raise RuntimeError(f"all models failed for {purpose}: {gateway._redact(str(last))[:200]}")


def load_prompt(name: str, version: int = 1) -> str:
    return (PROMPT_DIR / f"{name}_v{version}.md").read_text(encoding="utf-8")


def _extract_json(text: str):
    text = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1).strip()
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start > 0:
        text = text[start:]
    end = max(text.rfind("}"), text.rfind("]"))
    if end >= 0:
        text = text[: end + 1]
    return json.loads(text)


def ask_json(purpose: str, prompt: str, version: int, inputs: dict, tier: str = "frontier", max_tokens: int = 2048,
             cache: bool = True) -> dict:
    """Call the gateway and parse a JSON object; one retry with a stricter reminder."""
    system = load_prompt(prompt, version)
    last_err = None
    for attempt in range(2):
        nudge = "" if attempt == 0 else "\n\nYour previous reply was not valid JSON. Reply with ONE JSON object only, no prose."
        text = _call(purpose, prompt, version, inputs, tier, system + nudge, max_tokens, cache)
        try:
            out = _extract_json(text)
            if isinstance(out, dict):
                return out
        except (ValueError, json.JSONDecodeError) as e:
            last_err = e
    raise ValueError(f"LLM did not return valid JSON for {purpose}: {last_err}")


def ask_text(purpose: str, prompt: str, version: int, inputs: dict, tier: str = "light", max_tokens: int = 1024) -> str:
    system = load_prompt(prompt, version)
    return _call(purpose, prompt, version, inputs, tier, system, max_tokens).strip()
