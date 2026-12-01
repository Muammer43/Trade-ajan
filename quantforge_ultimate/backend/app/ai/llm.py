"""Optional LLM helper layer (explanations / reports only).

The quantitative system never depends on it. The adapter receives facts that
were computed by the engines and may only return TEXT; it has no access to
the broker, the risk engine or settings. With provider "none" (default),
``explain`` returns a deterministic template built from the same facts.
"""
from __future__ import annotations

import json

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger("llm")


class LLMAdapter:
    name = "none"

    def available(self) -> bool:
        return False

    def complete(self, system: str, prompt: str) -> str:
        raise RuntimeError("no LLM configured")


class AnthropicAdapter(LLMAdapter):
    name = "anthropic"

    def __init__(self, api_key: str, model: str):
        self.api_key, self.model = api_key, model

    def available(self) -> bool:
        return bool(self.api_key)

    def complete(self, system: str, prompt: str) -> str:
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=60.0,
                       headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01"},
                       json={"model": self.model, "max_tokens": 800, "system": system,
                             "messages": [{"role": "user", "content": prompt}]})
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json().get("content", []))


class OpenAICompatibleAdapter(LLMAdapter):
    name = "openai_compatible"

    def __init__(self, api_key: str, model: str, base_url: str):
        self.api_key, self.model, self.base_url = api_key, model, base_url.rstrip("/")

    def available(self) -> bool:
        return bool(self.api_key and self.base_url)

    def complete(self, system: str, prompt: str) -> str:
        r = httpx.post(f"{self.base_url}/chat/completions", timeout=60.0,
                       headers={"Authorization": f"Bearer {self.api_key}"},
                       json={"model": self.model, "messages": [{"role": "system", "content": system},
                                                               {"role": "user", "content": prompt}]})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


def get_adapter() -> LLMAdapter:
    s = get_settings()
    import os

    if s.llm_provider == "anthropic" and s.llm_api_key:
        return AnthropicAdapter(s.llm_api_key, s.llm_model or "claude-sonnet-5-5")
    if s.llm_provider == "openai_compatible" and s.llm_api_key:
        return OpenAICompatibleAdapter(s.llm_api_key, s.llm_model or "", os.environ.get("QF_LLM_BASE_URL", ""))
    return LLMAdapter()


SYSTEM = ("You explain quantitative trading research results. Use ONLY the JSON facts given. Do not invent "
          "numbers, do not give investment advice, state uncertainty and sample-size limits explicitly.")


def template_explanation(kind: str, facts: dict) -> str:
    if kind == "strategy":
        m = facts.get("oos", {})
        lines = [f"Strategy {facts.get('name')} status: {facts.get('status')}.",
                 f"Out-of-sample: {m.get('total_trades')} trades, expectancy {m.get('expectancy_r')}R, "
                 f"profit factor {m.get('profit_factor')}, max drawdown {m.get('max_drawdown')}."]
        if facts.get("failure_reasons"):
            lines.append("Reasons: " + "; ".join(facts["failure_reasons"][:5]))
        if m.get("reliable") is False:
            lines.append("The sample is too small for reliable conclusions.")
        return " ".join(lines)
    return json.dumps(facts, default=str)[:1500]


def explain(kind: str, facts: dict) -> dict:
    adapter = get_adapter()
    base = template_explanation(kind, facts)
    if not adapter.available():
        return {"provider": "none", "text": base}
    try:
        text = adapter.complete(SYSTEM, f"Kind: {kind}\nFacts JSON:\n{json.dumps(facts, default=str)[:12000]}")
        return {"provider": adapter.name, "text": text, "facts_template": base}
    except Exception as exc:  # network / quota – fall back, never fail the request
        log.warning("LLM explain failed: %s", type(exc).__name__)
        return {"provider": "none", "text": base, "llm_error": type(exc).__name__}
