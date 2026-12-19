"""Metered OpenRouter text calls. No automatic retries or unpriced requests."""
import json
import math
import os
import re
import time
import urllib.request
import urllib.error
from pathlib import Path
import yaml
from core.runtime_paths import CouncilError
from core.state import State, uid, now


class ProviderError(CouncilError):
    def __init__(self, message, transient=False):
        super().__init__(message)
        self.transient = transient


class OpenRouter:
    def __init__(self, source, transport=None):
        self.state = State(source)
        config = self.state.paths.source / "config"
        self.agents = yaml.safe_load((config / "agents.yaml").read_text(encoding="utf-8"))["agents"]
        settings = yaml.safe_load((config / "settings.yaml").read_text(encoding="utf-8")) if (config / "settings.yaml").exists() else {}
        self.key = os.environ.get("OPENROUTER_API_KEY") or (settings or {}).get("api", {}).get("openrouter", {}).get("key", "")
        if self.key == "YOUR_OPENROUTER_API_KEY":
            self.key = ""
        self.transport = transport or self._http
        self.prices = {}
        self.prices_at = 0

    def _http(self, route, payload=None):
        headers = {"Content-Type": "application/json"}
        if payload is not None:
            headers["Authorization"] = "Bearer " + self.key
        request = urllib.request.Request("https://openrouter.ai/api/v1/" + route,
                    data=json.dumps(payload).encode() if payload is not None else None, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            raise ProviderError(f"OpenRouter HTTP {exc.code}", exc.code == 429 or exc.code >= 500) from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise ProviderError("OpenRouter connection failed; billing reservation retained", True) from None

    def pricing(self, model):
        if time.time() - self.prices_at > 60:
            data = self.transport("models")
            self.prices = {m["id"]: m.get("pricing", {}) for m in data["data"]}
            self.prices_at = time.time()
        value = self.prices.get(model)
        if not value or "prompt" not in value or "completion" not in value:
            raise ProviderError("Current model pricing is unavailable")
        try:
            prices = tuple(float(value.get(k, 0)) for k in ("prompt", "completion", "request"))
            if any(not math.isfinite(v) or v < 0 for v in prices):
                raise ValueError()
            return prices
        except (ValueError, TypeError):
            raise ProviderError("Invalid model pricing") from None

    def complete(self, job_id, agent, messages, max_tokens=2048, structured=False):
        if not self.key:
            raise ProviderError("No OpenRouter API key configured")
        if agent not in self.agents:
            raise ProviderError("Unknown agent")
        model = self.agents[agent]["model"]
        full = [{"role": "system", "content": self.agents[agent]["system_prompt"]}] + messages
        prompt_price, output_price, request_price = self.pricing(model)
        # UTF-8 bytes plus framing overhead conservatively bound text-token input.
        input_bound = len(json.dumps(full, ensure_ascii=False).encode("utf-8")) + 1024
        reservation = input_bound * prompt_price + max_tokens * output_price + request_price
        call_id = self.state.reserve(job_id, agent, model, reservation)
        payload = {"model": model, "messages": full, "max_tokens": max_tokens, "temperature": 0.2,
                   "provider": {"allow_fallbacks": False, "max_price": {
                       "prompt": prompt_price * 1000000, "completion": output_price * 1000000}},
                   "usage": {"include": True}}
        if structured:
            payload["response_format"] = {"type": "json_object"}
        started = time.monotonic()
        try:
            response = self.transport("chat/completions", payload)
            usage = response.get("usage", {})
            actual = usage.get("cost")
            if actual is not None:
                actual = float(actual)
                if not math.isfinite(actual) or actual < 0:
                    actual = None
            self.state.settle(call_id, actual, {"usage": usage, "response_id": response.get("id"),
                              "duration_seconds": time.monotonic()-started, "input_bound": input_bound})
            if actual is not None and actual > reservation + 0.000001:
                raise ProviderError("Provider charge exceeded its quoted bound; execution stopped")
            choice = response["choices"][0]
            if choice.get("finish_reason") not in ("stop", None):
                raise ProviderError("Incomplete model response")
            text = choice["message"]["content"]
            if not isinstance(text, str) or not text.strip():
                raise ProviderError("Empty model response")
            if structured:
                text = text.strip()
                diagnostic = self.state.paths.logs / (call_id + "-response.txt")
                diagnostic.write_text(re.sub(r"sk-[A-Za-z0-9_-]{16,}", "[REDACTED]", text), encoding="utf-8")
                fenced = re.findall(r"```json\s*\n(.*?)\n```", text, flags=re.S)
                if len(fenced) == 1:
                    text = fenced[0]
                result = json.loads(text)
                if not isinstance(result, dict):
                    raise ValueError()
                return result
            return text
        except ProviderError:
            raise
        except (KeyError, IndexError, ValueError, TypeError):
            raise ProviderError("Malformed model response") from None
