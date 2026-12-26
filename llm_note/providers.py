"""Chat providers. One OpenAI-compatible HTTP provider, two offline demo providers."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

from .config import (
    DEFAULT_BACKOFF,
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    DEFAULT_RETRIES,
    DEFAULT_TIMEOUT,
)

DEMO_ANSWER = (
    "An API (application programming interface) is a way for one program to ask another program "
    "for something over the web. For an LLM API you send your prompt as JSON over HTTP and the "
    "service sends the model's answer back as JSON. The key in the request identifies your "
    "account, so it belongs in a .env file, never in the code you push."
)


class ProviderError(Exception):
    """A single provider call failed. `retryable` says whether trying again could help."""

    def __init__(self, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.retryable = retryable


class ConfigError(Exception):
    """The configuration cannot build any provider (for example, no API key is set)."""


@dataclass(frozen=True)
class ProviderResult:
    text: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class ChatProvider:
    """Interface every provider implements."""

    name: str = "provider"
    model: str = "model"
    retries: int = 0
    backoff: float = 0.0

    def complete(self, prompt: str, system: str, max_tokens: int) -> ProviderResult:
        raise NotImplementedError


class OpenAICompatibleProvider(ChatProvider):
    """Any OpenAI-compatible /chat/completions endpoint (OpenRouter by default)."""

    def __init__(
        self,
        name: str,
        base_url: str,
        model: str,
        api_key: str,
        *,
        retries: int = DEFAULT_RETRIES,
        backoff: float = DEFAULT_BACKOFF,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._api_key = api_key
        self.retries = retries
        self.backoff = backoff
        self.timeout = timeout

    def complete(self, prompt: str, system: str, max_tokens: int) -> ProviderResult:
        url = self.base_url + "/chat/completions"
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": max_tokens,
        }
        request = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:300]
            retryable = error.code in (408, 409, 425, 429) or error.code >= 500
            raise ProviderError(f"HTTP {error.code}: {detail}", retryable=retryable) from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise ProviderError(f"network error: {error}", retryable=True) from error
        if not isinstance(data, dict):
            raise ProviderError("unexpected response: not a JSON object", retryable=False)
        try:
            text = data["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError, AttributeError) as error:
            raise ProviderError(
                "unexpected response shape: " + json.dumps(data)[:200], retryable=False
            ) from error
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        prompt_tokens = usage.get("prompt_tokens")
        completion_tokens = usage.get("completion_tokens")
        return ProviderResult(
            text=text,
            prompt_tokens=prompt_tokens if isinstance(prompt_tokens, int) else None,
            completion_tokens=completion_tokens if isinstance(completion_tokens, int) else None,
        )


class DemoProvider(ChatProvider):
    """Offline provider that returns a fixed answer so the demo needs no key or network."""

    name = "demo-backup"
    model = "demo"
    retries = 0
    backoff = 0.0

    def complete(self, prompt: str, system: str, max_tokens: int) -> ProviderResult:
        return ProviderResult(text=DEMO_ANSWER)


class FailingDemoProvider(ChatProvider):
    """Offline provider that always fails, to demonstrate the fallback path."""

    name = "demo-primary"
    model = "demo"
    retries = 0
    backoff = 0.0

    def complete(self, prompt: str, system: str, max_tokens: int) -> ProviderResult:
        raise ProviderError("simulated outage (demo)", retryable=False)


def _specs_from_env() -> list[tuple[str, str, str, str]]:
    """(name, base_url, model, api_key_env) for the configured chain, in order."""
    base_url = os.environ.get("LLM_BASE_URL", DEFAULT_BASE_URL).strip() or DEFAULT_BASE_URL
    model = os.environ.get("LLM_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    specs = [("openrouter", base_url, model, "OPENROUTER_API_KEY")]

    fallback_base = os.environ.get("LLM_FALLBACK_BASE_URL", "").strip()
    if fallback_base:
        fallback_name = os.environ.get("LLM_FALLBACK_NAME", "fallback").strip() or "fallback"
        fallback_model = os.environ.get("LLM_FALLBACK_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
        specs.append((fallback_name, fallback_base, fallback_model, "LLM_FALLBACK_API_KEY"))
    return specs


def build_providers(demo: bool = False) -> list[ChatProvider]:
    """Build the provider chain from the environment, or the two offline demo providers."""
    if demo:
        return [FailingDemoProvider(), DemoProvider()]

    providers: list[ChatProvider] = []
    for name, base_url, model, key_env in _specs_from_env():
        api_key = os.environ.get(key_env, "").strip()
        if not api_key:
            continue
        providers.append(
            OpenAICompatibleProvider(name=name, base_url=base_url, model=model, api_key=api_key)
        )
    if not providers:
        raise ConfigError(
            "No LLM API key found. Set OPENROUTER_API_KEY in your environment or .env "
            "(create a free key at https://openrouter.ai/), or run with --demo."
        )
    return providers
