"""The LLM client: retries, fallback across providers, usage and latency capture."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from .providers import ChatProvider, ProviderError

LOG = logging.getLogger("llm_note.client")


@dataclass
class Attempt:
    provider: str
    model: str
    ok: bool
    error: str | None
    latency_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


@dataclass
class Completion:
    text: str
    provider: str
    model: str
    latency_ms: int
    prompt_tokens: int | None
    completion_tokens: int | None
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def failed_attempts(self) -> list[Attempt]:
        return [attempt for attempt in self.attempts if not attempt.ok]

    @property
    def fallback_used(self) -> bool:
        return bool(self.failed_attempts)


class AllProvidersFailed(Exception):
    """Every provider in the chain failed. Carries the full attempt history."""

    def __init__(self, attempts: list[Attempt]) -> None:
        self.attempts = attempts
        summary = "; ".join(
            f"{a.provider}: {a.error or 'ok'}" for a in attempts if not a.ok
        )
        super().__init__("every provider failed — " + (summary or "no attempts were made"))


class LLMClient:
    """Try each provider in order; retry retryable errors with exponential backoff."""

    def __init__(
        self,
        providers: list[ChatProvider],
        *,
        system: str,
        max_tokens: int = 400,
        sleep=time.sleep,
    ) -> None:
        self.providers = providers
        self.system = system
        self.max_tokens = max_tokens
        self._sleep = sleep

    def ask(self, prompt: str) -> Completion:
        attempts: list[Attempt] = []
        for provider in self.providers:
            for attempt_number in range(provider.retries + 1):
                started = time.perf_counter()
                try:
                    result = provider.complete(
                        prompt=prompt, system=self.system, max_tokens=self.max_tokens
                    )
                except ProviderError as error:
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    attempts.append(
                        Attempt(provider.name, provider.model, False, str(error), latency_ms)
                    )
                    LOG.warning(
                        "llm_call_failed",
                        extra={
                            "fields": {
                                "provider": provider.name,
                                "model": provider.model,
                                "attempt": attempt_number + 1,
                                "retryable": error.retryable,
                                "latency_ms": latency_ms,
                                "error": str(error),
                            }
                        },
                    )
                    if error.retryable and attempt_number < provider.retries:
                        self._sleep(provider.backoff * (2 ** attempt_number))
                        continue
                    break
                latency_ms = int((time.perf_counter() - started) * 1000)
                attempts.append(
                    Attempt(
                        provider.name,
                        provider.model,
                        True,
                        None,
                        latency_ms,
                        result.prompt_tokens,
                        result.completion_tokens,
                    )
                )
                LOG.info(
                    "llm_call_ok",
                    extra={
                        "fields": {
                            "provider": provider.name,
                            "model": provider.model,
                            "attempt": attempt_number + 1,
                            "latency_ms": latency_ms,
                            "prompt_tokens": result.prompt_tokens,
                            "completion_tokens": result.completion_tokens,
                        }
                    },
                )
                return Completion(
                    text=result.text,
                    provider=provider.name,
                    model=provider.model,
                    latency_ms=latency_ms,
                    prompt_tokens=result.prompt_tokens,
                    completion_tokens=result.completion_tokens,
                    attempts=attempts,
                )
        raise AllProvidersFailed(attempts)
