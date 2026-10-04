"""Model fallback chain: models out of DAILY quota are skipped for the rest of the process."""
from insight import llm_util
from llm import gateway


def test_daily_quota_model_is_skipped_next_time(monkeypatch):
    monkeypatch.setattr(gateway, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(llm_util, "_DEAD", set())
    monkeypatch.setenv("LLM_CACHE", "off")
    calls = []

    def fake_call(purpose, prompt, version, inputs, tier, system="", max_tokens=0, model=None):
        calls.append(model)
        if model == "gemini-3.5-flash":
            raise gateway.LLMError(f"{model}: HTTP 429 [DAILY_QUOTA] quota", 429)
        return {"text": '{"ok": true}'}

    monkeypatch.setattr(gateway, "call", fake_call)
    monkeypatch.setattr(gateway, "LLM_MODEL_FRONTIER", "gemini-3.5-flash")
    assert llm_util.ask_json("t", "router", 1, {"q": 1}, "frontier", cache=False) == {"ok": True}
    assert calls[0] == "gemini-3.5-flash" and len(calls) == 2
    calls.clear()
    llm_util.ask_json("t", "router", 1, {"q": 2}, "frontier", cache=False)
    assert "gemini-3.5-flash" not in calls and len(calls) == 1
