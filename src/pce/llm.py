"""Thin OpenAI client (plain HTTPS, no SDK) with timeout, retries, a daily call limit
and a run log. The model is chosen by configuration (LLM_MODEL).

LLM_PROVIDER=fake gives a stand-in model that costs nothing: used by the tests.
"""
from __future__ import annotations

import hashlib
import re
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from . import config

# USD per 1M tokens (input, output). Source: https://developers.openai.com/api/docs/pricing
PRICES = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-5.6-luna": (0.20, 1.20),
    "gpt-5-mini": (0.25, 2.00),
    "gpt-5-nano": (0.05, 0.40),
    "gpt-5": (1.25, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-4o-mini": (0.15, 0.60),
}


class LLMError(Exception):
    """Raised with a message that is safe to show to the user."""


def _is_reasoning_model(model: str) -> bool:
    """Newer models (gpt-5 and later, o-series) take max_completion_tokens and no temperature."""
    import re
    m = re.match(r"gpt-(\d+)", model)
    return bool(m and int(m.group(1)) >= 5) or bool(re.match(r"o\d", model))


def cost_usd(model: str, tokens_in: int, tokens_out: int):
    for name, (pin, pout) in sorted(PRICES.items(), key=lambda kv: -len(kv[0])):
        if model.startswith(name):
            return round(tokens_in / 1e6 * pin + tokens_out / 1e6 * pout, 6)
    return None


class Client:
    def __init__(self, settings: dict | None = None):
        s = settings or config.get_settings()
        self.provider = s.get("LLM_PROVIDER", "openai")
        self.model = s.get("LLM_MODEL") or "gpt-5-mini"
        self.base_url = (s.get("LLM_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        self._key = s.get("LLM_API_KEY", "")
        self.timeout = float(s.get("LLM_TIMEOUT_SECONDS") or 40)
        self.daily_limit = int(s.get("DAILY_AI_CALL_LIMIT") or 200)
        self.log_dir = config.log_dir(s)

    # ------------------------------------------------------------------ logging
    def _log(self, record: dict):
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            with open(self.log_dir / "run_log.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        except OSError:
            pass

    def calls_today(self) -> int:
        path = self.log_dir / "run_log.jsonl"
        if not path.is_file():
            return 0
        today = datetime.now(timezone.utc).date().isoformat()
        n = 0
        with open(path, encoding="utf-8") as f:
            for line in f:
                if f'"ts": "{today}' in line and '"provider": "openai"' in line:
                    n += 1
        return n

    # ------------------------------------------------------------------ calls
    def test_key(self) -> tuple[bool, str]:
        """One tiny request (lists models; no tokens are charged)."""
        if self.provider == "fake":
            return True, "stand-in model (no key needed)"
        if not self._key:
            return False, "Please paste your OpenAI API key."
        try:
            r = requests.get(f"{self.base_url}/models", headers={"Authorization": f"Bearer {self._key}"}, timeout=15)
        except requests.RequestException:
            return False, "Could not reach the AI service. Check your internet connection."
        if r.status_code == 200:
            ids = {m.get("id") for m in r.json().get("data", [])}
            if ids and self.model not in ids:
                return True, f"Key works, but model '{self.model}' is not available to this key. Choose another model under Advanced."
            return True, "Key works."
        if r.status_code == 401:
            return False, "The AI service rejected this key. Check that you copied all of it."
        if r.status_code == 429:
            return False, "The key is valid but the account has no credit or is rate limited."
        return False, f"The AI service answered with status {r.status_code}."

    def chat_json(self, system: str, user: str, meta: dict) -> dict:
        """Send one request and return {'content': dict, 'tokens_in', 'tokens_out', 'latency_s'}."""
        started = time.time()
        record = {"ts": datetime.now(timezone.utc).isoformat(), "provider": self.provider, "model": self.model,
                  **meta, "input_chars": len(system) + len(user),
                  "input_sha256": hashlib.sha256((system + user).encode()).hexdigest()[:16]}
        if self.provider == "fake":
            from .fake_model import answer
            content = answer(user)
            text = json.dumps(content)
            record.update(status="ok", tokens_in=(len(system) + len(user)) // 4, tokens_out=len(text) // 4,
                          latency_s=round(time.time() - started, 3), output=content, input=user)
            self._log(record)
            return {"content": content, "tokens_in": record["tokens_in"], "tokens_out": record["tokens_out"],
                    "latency_s": record["latency_s"]}
        if not self._key:
            raise LLMError("No AI key is set. Open Settings and add your key.")
        if self.calls_today() >= self.daily_limit:
            raise LLMError(f"The daily limit of {self.daily_limit} AI questions is reached. The comparison is shown without AI.")
        body = {"model": self.model, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if _is_reasoning_model(self.model):
            body["reasoning_effort"] = "low"
            body["max_completion_tokens"] = 6000
        else:
            body["temperature"] = 0
            body["max_tokens"] = 3000
        last_err = "unknown error"
        for attempt in range(3):
            try:
                r = requests.post(f"{self.base_url}/chat/completions", json=body, timeout=self.timeout,
                                  headers={"Authorization": f"Bearer {self._key}"})
            except requests.Timeout:
                last_err = f"the AI service did not answer within {self.timeout:.0f} seconds"
            except requests.RequestException:
                last_err = "the AI service could not be reached"
            else:
                if r.status_code == 200:
                    data = r.json()
                    text = data["choices"][0]["message"].get("content") or ""
                    usage = data.get("usage", {})
                    try:
                        content = json.loads(text)
                    except json.JSONDecodeError:
                        last_err = "the AI answer was not valid JSON"
                        record.update(status="bad_json", output_text=text[:2000])
                        self._log(record)
                        continue
                    record.update(status="ok", tokens_in=usage.get("prompt_tokens"), tokens_out=usage.get("completion_tokens"),
                                  latency_s=round(time.time() - started, 3), attempts=attempt + 1,
                                  cost_usd=cost_usd(self.model, usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0),
                                  output=content, input=user)
                    self._log(record)
                    return {"content": content, "tokens_in": usage.get("prompt_tokens"),
                            "tokens_out": usage.get("completion_tokens"), "latency_s": record["latency_s"]}
                if r.status_code in (401, 403):
                    record.update(status="key_rejected", http=r.status_code)
                    self._log(record)
                    raise LLMError("The AI service rejected the key (revoked or wrong). Open Settings to enter a new key.")
                if r.status_code == 400 and attempt == 0 and re.search(r"unsupported|not supported|temperature|max_tokens|reasoning_effort", r.text, re.I):
                    # the model rejects a parameter: retry once with the newer, minimal parameter set
                    body.pop("temperature", None)
                    body.pop("reasoning_effort", None)
                    if "max_tokens" in body:
                        body["max_completion_tokens"] = body.pop("max_tokens")
                    continue
                if r.status_code in (400, 404):
                    record.update(status="bad_request", http=r.status_code, detail=r.text[:300])
                    self._log(record)
                    hint = "the model name is not available to this key" if r.status_code == 404 or "model" in r.text.lower() else "the request was refused"
                    raise LLMError(f"The AI service refused the request for model '{self.model}' ({hint}). Choose another model in Settings, for example gpt-5-mini.")
                last_err = f"the AI service answered with status {r.status_code}"
            time.sleep(min(2 ** attempt, 4))
        record.update(status="failed", error=last_err, latency_s=round(time.time() - started, 3))
        self._log(record)
        raise LLMError(f"No AI answer: {last_err}. The comparison and the raw remarks are shown instead.")


def load_prompt(name: str = "explain_v1") -> tuple[str, str, str]:
    """Returns (version, system, user_template) from prompts/<name>.md."""
    path = config.bundle_dir() / "prompts" / f"{name}.md"
    text = path.read_text(encoding="utf-8")
    version = text.splitlines()[0].split(":", 1)[1].strip()
    system = text.split("## system", 1)[1].split("## user", 1)[0].strip()
    user = text.split("## user", 1)[1].strip()
    return version, system, user
