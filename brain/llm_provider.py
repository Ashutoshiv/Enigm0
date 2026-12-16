"""Configurable text-generation adapters for Gemini and Groq.

Provider SDKs are imported lazily so selecting one backend does not require the
other provider's package or credentials.
"""

from dataclasses import dataclass
import os
from typing import Mapping, Optional


DEFAULT_MODELS = {
    "gemini": "gemini-3.8-flash",
    "groq": "openai/gpt-oss-120b",
}

API_KEY_ENV = {
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
}

MODEL_ENV = {
    "gemini": "GEMINI_MODEL",
    "groq": "GROQ_MODEL",
}

ACTION_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string"},
        "target": {"type": "string"},
    },
    "required": ["action", "target"],
}


@dataclass(frozen=True)
class ProviderConfig:
    """Resolved provider, credential and model selection."""

    name: str
    api_key: str
    model: str


def load_provider_config(environ: Optional[Mapping[str, str]] = None) -> ProviderConfig:
    """Resolve provider-specific settings without exposing secret values.

    The default remains Groq for existing .env files that predate provider
    selection. New installations can select Gemini in .env.example.
    """
    env = os.environ if environ is None else environ
    provider = str(env.get("ENIGMO_AI_PROVIDER", "groq")).strip().lower()

    if provider not in API_KEY_ENV:
        allowed = ", ".join(sorted(API_KEY_ENV))
        raise ValueError(
            f"Unsupported ENIGMO_AI_PROVIDER '{provider}'. Choose one of: {allowed}."
        )

    key_name = API_KEY_ENV[provider]
    api_key = str(env.get(key_name, "") or "").strip()
    if not api_key:
        raise RuntimeError(
            f"{key_name} is required when ENIGMO_AI_PROVIDER={provider}."
        )

    model_name = MODEL_ENV[provider]
    model = str(env.get(model_name, "") or "").strip() or DEFAULT_MODELS[provider]

    return ProviderConfig(name=provider, api_key=api_key, model=model)


def _extract_text(value, provider_name):
    text = getattr(value, "text", None)
    if not isinstance(text, str) or not text.strip():
        raise RuntimeError(f"{provider_name} returned an empty text response.")
    return text


class GroqProvider:
    """Groq chat-completions adapter."""

    def __init__(self, config: ProviderConfig, client=None):
        self.config = config
        if client is None:
            try:
                from groq import Groq
            except ImportError as exc:
                raise RuntimeError(
                    "The Groq provider requires the 'groq' package. "
                    "Install it with: .venv/bin/python -m pip install groq"
                ) from exc
            client = Groq(api_key=config.api_key)
        self.client = client

    def generate_text(self, messages, temperature=0.3, json_mode=False):
        request = {
            "model": self.config.model,
            "messages": list(messages),
            "temperature": temperature,
        }
        if json_mode:
            request["response_format"] = {"type": "json_object"}

        response = self.client.chat.completions.create(**request)
        content = response.choices[0].message.content
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("Groq returned an empty text response.")
        return content


class GeminiProvider:
    """Google Gemini generate-content adapter."""

    def __init__(self, config: ProviderConfig, client=None):
        self.config = config
        if client is None:
            try:
                from google import genai
            except ImportError as exc:
                raise RuntimeError(
                    "The Gemini provider requires the 'google-genai' package. "
                    "Install it with: .venv/bin/python -m pip install google-genai"
                ) from exc
            client = genai.Client(api_key=config.api_key)
        self.client = client

    def generate_text(self, messages, temperature=0.3, json_mode=False):
        system_parts = []
        contents = []

        for message in messages:
            role = message.get("role")
            content = message.get("content", "")
            if not isinstance(content, str):
                raise TypeError("AI message content must be text.")

            if role == "system":
                system_parts.append(content)
            elif role == "user":
                contents.append({"role": "user", "parts": [{"text": content}]})
            elif role in {"assistant", "model"}:
                contents.append({"role": "model", "parts": [{"text": content}]})
            else:
                raise ValueError(f"Unsupported AI message role: {role!r}")

        if not contents:
            raise ValueError("At least one user or assistant message is required.")

        config = {"temperature": temperature}
        if system_parts:
            config["system_instruction"] = "\n\n".join(system_parts)
        if json_mode:
            config["response_mime_type"] = "application/json"
            config["response_json_schema"] = ACTION_RESPONSE_SCHEMA

        response = self.client.models.generate_content(
            model=self.config.model,
            contents=contents,
            config=config,
        )
        return _extract_text(response, "Gemini")


def create_provider(environ: Optional[Mapping[str, str]] = None, client=None):
    """Create the configured provider; client injection supports offline tests."""
    config = load_provider_config(environ)
    if config.name == "gemini":
        return GeminiProvider(config, client=client)
    if config.name == "groq":
        return GroqProvider(config, client=client)
    raise AssertionError("Provider validation and factory dispatch are inconsistent.")
