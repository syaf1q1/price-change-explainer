"""The only place that talks to the AI service.

- OpenAI-compatible chat API; model and base URL come from settings (switchable).
- Timeout and retries; a daily call limit as a cost cap.
- Every call is appended to the run log (JSON lines): prompt version, model, the exact
  input sent, the output, tokens in/out, time and cost. The key is never logged.
"""

from __future__ import annotations

import datetime as dt
import json
import time
from dataclasses import dataclass
from pathlib import Path

from .config import Settings


class LLMError(Exception):
    """Raised for any AI failure; the caller falls back to the no-AI answer."""


@dataclass
class LLMResult:
    text: str
    model: str
    tokens_in: int
    tokens_out: int
    seconds: float
    cost_usd: float


class LLMClient:
    def __init__(self, settings: Settings, log_dir: Path | None = None, transport=None):
        self.settings = settings
        self.log_path = (log_dir or settings.log_dir()) / "run_log.jsonl"
        self._transport = transport  # tests inject a stand-in so no real call is made

    def _client(self):
        from openai import OpenAI
        kwargs = {"api_key": self.settings.api_key,
                  "timeout": float(self.settings.get("LLM_TIMEOUT_SECONDS", "60")),
                  "max_retries": int(self.settings.get("LLM_MAX_RETRIES", "2"))}
        if self.settings.get("LLM_BASE_URL"):
            kwargs["base_url"] = self.settings.get("LLM_BASE_URL")
        return OpenAI(**kwargs)

    def calls_today(self) -> int:
        if not self.log_path.is_file():
            return 0
        today = dt.date.today().isoformat()
        n = 0
        with self.log_path.open(encoding="utf-8") as fh:
            for line in fh:
                if line.startswith('{"ts": "' + today):
                    n += 1
        return n

    def chat_json(self, system: str, user: str, prompt_version: str, tag: str, model: str | None = None) -> LLMResult:
        model = model or self.settings.model
        if self._transport is None and not self.settings.api_key:
            raise LLMError("No AI key is set")
        limit = int(self.settings.get("LLM_DAILY_CALL_LIMIT", "300"))
        if self.calls_today() >= limit:
            raise LLMError(f"Daily AI call limit ({limit}) reached; showing the answer without AI")
        start = time.perf_counter()
        error = None
        text, tin, tout = "", 0, 0
        try:
            if self._transport is not None:
                text, tin, tout = self._transport(system, user, model)
            else:
                kwargs = dict(model=model, response_format={"type": "json_object"},
                              messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
                if not model.startswith(("o1", "o3", "o4", "gpt-5")):
                    kwargs["temperature"] = 0
                resp = self._client().chat.completions.create(**kwargs)
                text = resp.choices[0].message.content or ""
                tin = getattr(resp.usage, "prompt_tokens", 0) or 0
                tout = getattr(resp.usage, "completion_tokens", 0) or 0
        except Exception as exc:  # noqa: BLE001 - every failure becomes a fallback
            error = f"{type(exc).__name__}: {str(exc)[:200]}"
        secs = time.perf_counter() - start
        cost = (tin * float(self.settings.get("LLM_PRICE_IN_PER_MTOK", "0")) +
                tout * float(self.settings.get("LLM_PRICE_OUT_PER_MTOK", "0"))) / 1_000_000
        self._log({"ts": dt.datetime.now().isoformat(timespec="seconds"), "tag": tag, "model": model,
                   "prompt_version": prompt_version, "tokens_in": tin, "tokens_out": tout,
                   "seconds": round(secs, 2), "cost_usd": round(cost, 6), "error": error,
                   "input": json.loads(user) if user.startswith("{") else user, "output": text})
        if error:
            raise LLMError(_friendly(error))
        return LLMResult(text, model, tin, tout, secs, cost)

    def _log(self, record: dict) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def test_key(self) -> tuple[bool, str]:
        """One tiny request to check the key (used by the first-run pop-up)."""
        try:
            client = self._client()
            client.models.retrieve(self.settings.model)
            return True, "Key accepted and model available"
        except Exception as exc:  # noqa: BLE001
            return False, _friendly(f"{type(exc).__name__}: {exc}")


def _friendly(error: str) -> str:
    e = error.lower()
    if "authentication" in e or "401" in e or "invalid api key" in e or "incorrect api key" in e:
        return "The AI service rejected the key. Check or replace it in Settings."
    if "insufficient_quota" in e or "429" in e or "rate" in e:
        return "The AI service refused the request (no credit or too many requests)."
    if "notfound" in e or "404" in e or "model" in e and "not" in e:
        return "The AI model name was not found. In Settings, Advanced, use gpt-4.1-mini (default) or gpt-5.6-luna."
    if "timeout" in e:
        return "The AI service did not answer in time."
    if "connection" in e:
        return "Could not reach the AI service (no internet?)."
    return "The AI service failed: " + error[:120]
