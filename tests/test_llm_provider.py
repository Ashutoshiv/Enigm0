import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from brain.llm_provider import (
    DEFAULT_MODELS,
    GeminiProvider,
    GroqProvider,
    create_provider,
    load_provider_config,
)


class AIProviderConfigurationTests(unittest.TestCase):
    def test_gemini_uses_its_own_key_and_model(self):
        config = load_provider_config({
            "ENIGMO_AI_PROVIDER": "gemini",
            "GEMINI_API_KEY": "gemini-secret",
            "GEMINI_MODEL": "gemini-test-model",
            "GROQ_API_KEY": "unused-groq-secret",
            "GROQ_MODEL": "unused-groq-model",
        })

        self.assertEqual(config.name, "gemini")
        self.assertEqual(config.api_key, "gemini-secret")
        self.assertEqual(config.model, "gemini-test-model")

    def test_groq_uses_its_own_key_and_model(self):
        config = load_provider_config({
            "ENIGMO_AI_PROVIDER": "groq",
            "GROQ_API_KEY": "groq-secret",
            "GROQ_MODEL": "groq-test-model",
            "GEMINI_API_KEY": "unused-gemini-secret",
            "GEMINI_MODEL": "unused-gemini-model",
        })

        self.assertEqual(config.name, "groq")
        self.assertEqual(config.api_key, "groq-secret")
        self.assertEqual(config.model, "groq-test-model")

    def test_legacy_environment_defaults_to_groq(self):
        config = load_provider_config({"GROQ_API_KEY": "legacy-secret"})

        self.assertEqual(config.name, "groq")
        self.assertEqual(config.model, DEFAULT_MODELS["groq"])

    def test_provider_defaults_use_current_documented_model_ids(self):
        gemini = load_provider_config({
            "ENIGMO_AI_PROVIDER": "gemini",
            "GEMINI_API_KEY": "key",
        })
        groq = load_provider_config({"GROQ_API_KEY": "key"})

        self.assertEqual(gemini.model, "gemini-3.8-flash")
        self.assertEqual(groq.model, "openai/gpt-oss-120b")

    def test_unknown_provider_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported ENIGMO_AI_PROVIDER"):
            load_provider_config({
                "ENIGMO_AI_PROVIDER": "openai",
                "OPENAI_API_KEY": "key",
            })

    def test_only_selected_provider_key_is_required(self):
        with self.assertRaisesRegex(RuntimeError, "GEMINI_API_KEY is required"):
            load_provider_config({
                "ENIGMO_AI_PROVIDER": "gemini",
                "GROQ_API_KEY": "groq-only",
            })

        with self.assertRaisesRegex(RuntimeError, "GROQ_API_KEY is required"):
            load_provider_config({
                "ENIGMO_AI_PROVIDER": "groq",
                "GEMINI_API_KEY": "gemini-only",
            })


class FakeGroqClient:
    def __init__(self, response_text='{"action":"chat","target":"hello"}'):
        self.create = Mock(return_value=SimpleNamespace(
            choices=[SimpleNamespace(
                message=SimpleNamespace(content=response_text)
            )]
        ))
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self.create)
        )


class FakeGeminiClient:
    def __init__(self, response_text='{"action":"chat","target":"hello"}'):
        self.generate_content = Mock(return_value=SimpleNamespace(text=response_text))
        self.models = SimpleNamespace(generate_content=self.generate_content)


class AIProviderAdapterTests(unittest.TestCase):
    def test_groq_json_generation_passes_model_messages_and_json_mode(self):
        client = FakeGroqClient()
        provider = create_provider(
            environ={
                "ENIGMO_AI_PROVIDER": "groq",
                "GROQ_API_KEY": "groq-secret",
                "GROQ_MODEL": "groq-model",
            },
            client=client,
        )
        messages = [{"role": "user", "content": "hello"}]

        response = provider.generate_text(messages, temperature=0.2, json_mode=True)

        self.assertEqual(response, '{"action":"chat","target":"hello"}')
        client.create.assert_called_once_with(
            model="groq-model",
            messages=messages,
            temperature=0.2,
            response_format={"type": "json_object"},
        )

    def test_groq_plain_text_does_not_request_json_mode(self):
        client = FakeGroqClient("summary")
        provider = GroqProvider(
            load_provider_config({
                "ENIGMO_AI_PROVIDER": "groq",
                "GROQ_API_KEY": "secret",
                "GROQ_MODEL": "configured-groq",
            }),
            client=client,
        )

        self.assertEqual(
            provider.generate_text([{"role": "user", "content": "summarize"}]),
            "summary",
        )
        self.assertNotIn("response_format", client.create.call_args.kwargs)

    def test_gemini_converts_messages_and_uses_json_schema(self):
        client = FakeGeminiClient()
        provider = create_provider(
            environ={
                "ENIGMO_AI_PROVIDER": "gemini",
                "GEMINI_API_KEY": "gemini-secret",
                "GEMINI_MODEL": "gemini-model",
            },
            client=client,
        )

        response = provider.generate_text(
            [
                {"role": "system", "content": "System rules"},
                {"role": "user", "content": "hello"},
                {"role": "assistant", "content": "previous answer"},
                {"role": "user", "content": "next"},
            ],
            temperature=0.4,
            json_mode=True,
        )

        self.assertEqual(response, '{"action":"chat","target":"hello"}')
        client.generate_content.assert_called_once()
        kwargs = client.generate_content.call_args.kwargs
        self.assertEqual(kwargs["model"], "gemini-model")
        self.assertEqual(kwargs["config"]["system_instruction"], "System rules")
        self.assertEqual(kwargs["config"]["temperature"], 0.4)
        self.assertEqual(kwargs["config"]["response_mime_type"], "application/json")
        self.assertEqual(kwargs["config"]["response_json_schema"]["required"], ["action", "target"])
        self.assertEqual(
            kwargs["contents"],
            [
                {"role": "user", "parts": [{"text": "hello"}]},
                {"role": "model", "parts": [{"text": "previous answer"}]},
                {"role": "user", "parts": [{"text": "next"}]},
            ],
        )

    def test_gemini_plain_text_does_not_force_json_output(self):
        client = FakeGeminiClient("report")
        provider = GeminiProvider(
            load_provider_config({
                "ENIGMO_AI_PROVIDER": "gemini",
                "GEMINI_API_KEY": "secret",
            }),
            client=client,
        )

        self.assertEqual(
            provider.generate_text([{"role": "user", "content": "summarize"}]),
            "report",
        )
        config = client.generate_content.call_args.kwargs["config"]
        self.assertNotIn("response_mime_type", config)
        self.assertNotIn("response_json_schema", config)

    def test_gemini_rejects_messages_without_user_or_assistant_content(self):
        provider = GeminiProvider(
            load_provider_config({
                "ENIGMO_AI_PROVIDER": "gemini",
                "GEMINI_API_KEY": "secret",
            }),
            client=FakeGeminiClient(),
        )

        with self.assertRaisesRegex(ValueError, "At least one"):
            provider.generate_text([{"role": "system", "content": "only system"}])

    def test_empty_provider_responses_fail_closed(self):
        gemini = GeminiProvider(
            load_provider_config({
                "ENIGMO_AI_PROVIDER": "gemini",
                "GEMINI_API_KEY": "secret",
            }),
            client=FakeGeminiClient(""),
        )
        groq = GroqProvider(
            load_provider_config({
                "ENIGMO_AI_PROVIDER": "groq",
                "GROQ_API_KEY": "secret",
            }),
            client=FakeGroqClient(""),
        )

        with self.assertRaisesRegex(RuntimeError, "Gemini returned an empty"):
            gemini.generate_text([{"role": "user", "content": "test"}])
        with self.assertRaisesRegex(RuntimeError, "Groq returned an empty"):
            groq.generate_text([{"role": "user", "content": "test"}])


if __name__ == "__main__":
    unittest.main()
