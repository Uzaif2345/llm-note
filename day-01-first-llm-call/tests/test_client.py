"""Provider and client tests: retries, fallback, error handling, env config."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from llm_note.client import AllProvidersFailed, LLMClient
from llm_note.providers import (
    ConfigError,
    DemoProvider,
    FailingDemoProvider,
    OpenAICompatibleProvider,
    build_providers,
)
from tests.helpers import MockServer, ok_payload


def make_provider(mock: MockServer, name: str = "primary", *, retries: int = 2,
                  backoff: float = 0.0) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        name=name,
        base_url=mock.base_url,
        model="test/model",
        api_key="test-key",
        retries=retries,
        backoff=backoff,
        timeout=5,
    )


class ProviderTests(unittest.TestCase):
    def test_success_returns_text_and_usage(self) -> None:
        with MockServer([(200, ok_payload("42", 7, 3))]) as mock:
            client = LLMClient([make_provider(mock)], system="be brief")
            completion = client.ask("the answer?")
        self.assertEqual(completion.text, "42")
        self.assertEqual(completion.provider, "primary")
        self.assertEqual(completion.model, "test/model")
        self.assertEqual(completion.prompt_tokens, 7)
        self.assertEqual(completion.completion_tokens, 3)
        self.assertEqual(len(completion.attempts), 1)
        self.assertTrue(completion.attempts[0].ok)
        self.assertFalse(completion.fallback_used)

    def test_request_shape_and_auth_header(self) -> None:
        with MockServer([(200, ok_payload())]) as mock:
            LLMClient([make_provider(mock)], system="sys", max_tokens=123).ask("hi")
            request = mock.requests[0]
        self.assertEqual(request["path"], "/v1/chat/completions")
        self.assertEqual(request["authorization"], "Bearer test-key")
        self.assertEqual(request["body"]["model"], "test/model")
        self.assertEqual(request["body"]["max_tokens"], 123)
        self.assertEqual(request["body"]["messages"][0], {"role": "system", "content": "sys"})
        self.assertEqual(request["body"]["messages"][1], {"role": "user", "content": "hi"})

    def test_missing_usage_is_allowed(self) -> None:
        with MockServer([(200, ok_payload("plain", None))]) as mock:
            completion = LLMClient([make_provider(mock)], system="s").ask("q")
        self.assertEqual(completion.text, "plain")
        self.assertIsNone(completion.prompt_tokens)
        self.assertIsNone(completion.completion_tokens)

    def test_retryable_error_is_retried_then_succeeds(self) -> None:
        script = [(500, {"error": "boom"}), (200, ok_payload("recovered"))]
        with MockServer(script) as mock:
            client = LLMClient([make_provider(mock, retries=2)], system="s")
            completion = client.ask("q")
            request_count = len(mock.requests)
        self.assertEqual(completion.text, "recovered")
        self.assertEqual(len(completion.attempts), 2)
        self.assertFalse(completion.attempts[0].ok)
        self.assertIn("HTTP 500", completion.attempts[0].error or "")
        self.assertTrue(completion.attempts[1].ok)
        self.assertTrue(completion.fallback_used)
        self.assertEqual(request_count, 2)

    def test_non_retryable_error_is_not_retried_and_falls_back(self) -> None:
        with MockServer([(401, {"error": "bad key"})]) as primary, \
                MockServer([(200, ok_payload("from backup"))]) as backup:
            providers = [make_provider(primary, "primary", retries=2),
                         make_provider(backup, "backup", retries=0)]
            completion = LLMClient(providers, system="s").ask("q")
            primary_calls = len(primary.requests)
        self.assertEqual(completion.text, "from backup")
        self.assertEqual(completion.provider, "backup")
        self.assertEqual(primary_calls, 1)
        self.assertEqual([a.ok for a in completion.attempts], [False, True])
        self.assertIn("HTTP 401", completion.attempts[0].error or "")

    def test_all_providers_failed_raises_with_attempt_history(self) -> None:
        with MockServer([(500, {"error": "down"}), (500, {"error": "still down"})]) as primary, \
                MockServer([(429, {"error": "slow down"})]) as backup:
            providers = [make_provider(primary, "primary", retries=1),
                         make_provider(backup, "backup", retries=0)]
            with self.assertRaises(AllProvidersFailed) as caught:
                LLMClient(providers, system="s").ask("q")
        self.assertEqual(len(caught.exception.attempts), 3)
        self.assertTrue(all(not attempt.ok for attempt in caught.exception.attempts))
        message = str(caught.exception)
        self.assertIn("primary", message)
        self.assertIn("backup", message)

    def test_demo_chain_fails_primary_then_answers(self) -> None:
        client = LLMClient([FailingDemoProvider(), DemoProvider()], system="s")
        completion = client.ask("what is an API?")
        self.assertEqual(completion.provider, "demo-backup")
        self.assertEqual([a.ok for a in completion.attempts], [False, True])
        self.assertTrue(completion.fallback_used)
        self.assertIsNone(completion.prompt_tokens)


class BuildProvidersTests(unittest.TestCase):
    def test_demo_builds_both_offline_providers(self) -> None:
        providers = build_providers(demo=True)
        self.assertEqual([p.name for p in providers], ["demo-primary", "demo-backup"])

    def test_no_key_raises_config_error(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ConfigError) as caught:
                build_providers()
        self.assertIn("OPENROUTER_API_KEY", str(caught.exception))

    def test_openrouter_provider_from_env(self) -> None:
        env = {
            "OPENROUTER_API_KEY": "or-key",
            "LLM_MODEL": "some/model",
            "LLM_BASE_URL": "https://example.test/v1",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            providers = build_providers()
        self.assertEqual(len(providers), 1)
        self.assertEqual(providers[0].name, "openrouter")
        self.assertEqual(providers[0].model, "some/model")

    def test_fallback_provider_from_env(self) -> None:
        env = {
            "OPENROUTER_API_KEY": "or-key",
            "LLM_FALLBACK_BASE_URL": "https://backup.test/v1",
            "LLM_FALLBACK_MODEL": "backup/model",
            "LLM_FALLBACK_API_KEY": "fb-key",
            "LLM_FALLBACK_NAME": "groq",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            providers = build_providers()
        self.assertEqual([p.name for p in providers], ["openrouter", "groq"])
        self.assertEqual(providers[1].model, "backup/model")

    def test_fallback_without_key_is_skipped(self) -> None:
        env = {
            "OPENROUTER_API_KEY": "or-key",
            "LLM_FALLBACK_BASE_URL": "https://backup.test/v1",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            providers = build_providers()
        self.assertEqual([p.name for p in providers], ["openrouter"])


class DotenvTests(unittest.TestCase):
    def test_read_dotenv_skips_existing_and_parses_quotes(self) -> None:
        from llm_note.config import read_dotenv

        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "# comment\nFROM_FILE='quoted value'\nALREADY=from-file\nNO_EQUALS\n",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"ALREADY": "from-env"}, clear=True):
                read_dotenv(env_file)
                self.assertEqual(os.environ["FROM_FILE"], "quoted value")
                self.assertEqual(os.environ["ALREADY"], "from-env")
                self.assertNotIn("NO_EQUALS", os.environ)


if __name__ == "__main__":
    unittest.main()
