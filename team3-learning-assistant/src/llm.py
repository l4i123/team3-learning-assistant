"""Единен LLM клиент: Anthropic, OpenAI-съвместими API (OpenAI, Gemini, Groq, Ollama) и mock режим."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent

PRESETS = {
    "mock": {"base": None, "model": "mock-1", "key_env": None},
    "anthropic": {"base": "https://api.anthropic.com", "model": "claude-haiku-5-5", "key_env": "ANTHROPIC_API_KEY"},
    "gemini": {"base": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-2.5-flash", "key_env": "GEMINI_API_KEY"},
    "groq": {"base": "https://api.groq.com/openai/v1", "model": "llama-3.3-70b-versatile", "key_env": "GROQ_API_KEY"},
    "openai": {"base": "https://api.openai.com/v1", "model": "gpt-4o-mini", "key_env": "OPENAI_API_KEY"},
    "ollama": {"base": "http://localhost:11434/v1", "model": "qwen2.5:7b", "key_env": None},
}


class LLMError(RuntimeError):
    pass


def load_dotenv(path: Path | None = None) -> None:
    """Минимален .env loader (без външна зависимост)."""
    path = path or ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_dotenv()


def extract_json(text: str):
    """Извлича JSON от отговор на модел (с или без ```fences```)."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t, flags=re.I)
    t = re.sub(r"\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    starts = [i for i in (t.find("{"), t.find("[")) if i != -1]
    if not starts:
        raise LLMError("В отговора няма JSON.")
    end = max(t.rfind("}"), t.rfind("]"))
    try:
        return json.loads(t[min(starts): end + 1])
    except json.JSONDecodeError as e:
        raise LLMError(f"Невалиден JSON от модела: {e}") from e


class LLMClient:
    def __init__(self, provider=None, model=None, api_key=None, base_url=None,
                 temperature=0.4, timeout=120):
        self.provider = (provider or os.getenv("LLM_PROVIDER") or "mock").lower()
        if self.provider not in PRESETS:
            raise ValueError(f"Непознат доставчик '{self.provider}'. Валидни: {', '.join(PRESETS)}")
        p = PRESETS[self.provider]
        self.model = model or os.getenv("LLM_MODEL") or p["model"]
        self.base_url = (base_url or os.getenv("LLM_BASE_URL") or p["base"] or "").rstrip("/")
        self.api_key = api_key or (os.getenv(p["key_env"]) if p["key_env"] else None)
        self.temperature = temperature
        self.timeout = timeout
        self.min_interval = float(os.getenv("LLM_MIN_INTERVAL", "0"))
        self._last_call = 0.0
        self.stats = {"calls": 0, "seconds": 0.0, "input_tokens": 0, "output_tokens": 0}
        if self.provider not in ("mock", "ollama") and not self.api_key:
            raise LLMError(f"Липсва API ключ за '{self.provider}' (променлива {p['key_env']}).")

    @property
    def is_mock(self) -> bool:
        return self.provider == "mock"

    # ------------------------------------------------------------------ публичен API
    def complete(self, system: str, user: str, json_mode: bool = False, task: str = "generic",
                 temperature: float | None = None, max_tokens: int = 4096) -> str:
        temp = self.temperature if temperature is None else temperature
        if self.min_interval and not self.is_mock:
            wait = self.min_interval - (time.time() - self._last_call)
            if wait > 0:
                time.sleep(wait)
        t0 = time.time()
        if self.is_mock:
            from .mock import mock_complete
            text = mock_complete(task, system, user)
        elif self.provider == "anthropic":
            text = self._anthropic(system, user, temp, max_tokens)
        else:
            text = self._openai(system, user, temp, max_tokens, json_mode)
        self._last_call = time.time()
        self.stats["calls"] += 1
        self.stats["seconds"] += self._last_call - t0
        return text

    def complete_json(self, system: str, user: str, task: str = "generic",
                      temperature: float | None = None, max_tokens: int = 4096):
        text = self.complete(system, user, json_mode=True, task=task,
                             temperature=temperature, max_tokens=max_tokens)
        try:
            return extract_json(text)
        except LLMError:
            nudge = user + "\n\nВАЖНО: върни САМО валиден JSON, без обяснения и без markdown."
            text = self.complete(system, nudge, json_mode=True, task=task,
                                 temperature=0, max_tokens=max_tokens)
            return extract_json(text)

    # ------------------------------------------------------------------ доставчици
    def _post(self, url, headers, payload):
        last = ""
        for attempt in range(5):
            try:
                r = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
            except requests.RequestException as e:
                last = str(e)
                time.sleep(2 ** attempt)
                continue
            if r.status_code in (429, 500, 502, 503, 529):
                last = f"{r.status_code}: {r.text[:200]}"
                time.sleep(3 * (2 ** attempt))
                continue
            if not r.ok:
                raise LLMError(f"HTTP {r.status_code}: {r.text[:400]}")
            return r.json()
        raise LLMError(f"Неуспешна заявка след повторения ({last}). Проверете квотата/мрежата.")

    def _anthropic(self, system, user, temp, max_tokens):
        data = self._post(
            f"{self.base_url}/v1/messages",
            {"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            {"model": self.model, "max_tokens": max_tokens, "temperature": temp,
             "system": system, "messages": [{"role": "user", "content": user}]},
        )
        usage = data.get("usage", {})
        self.stats["input_tokens"] += usage.get("input_tokens", 0)
        self.stats["output_tokens"] += usage.get("output_tokens", 0)
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")

    def _openai(self, system, user, temp, max_tokens, json_mode):
        headers = {"content-type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {"model": self.model, "temperature": temp, "max_tokens": max_tokens,
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            data = self._post(f"{self.base_url}/chat/completions", headers, payload)
        except LLMError as e:
            if json_mode and "HTTP 400" in str(e):  # някои модели не поддържат response_format
                payload.pop("response_format")
                data = self._post(f"{self.base_url}/chat/completions", headers, payload)
            else:
                raise
        usage = data.get("usage") or {}
        self.stats["input_tokens"] += usage.get("prompt_tokens", 0)
        self.stats["output_tokens"] += usage.get("completion_tokens", 0)
        return data["choices"][0]["message"]["content"] or ""
