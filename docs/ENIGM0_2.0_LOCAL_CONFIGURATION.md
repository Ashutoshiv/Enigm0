# ENIGM0 2.0 — Local Configuration and Approval Behavior

## AI provider configuration

ENIGM0 supports Gemini and Groq for text generation through a provider adapter. Select exactly one provider with `ENIGMO_AI_PROVIDER`; credentials and models are provider-specific.

| Setting | Purpose | Default |
| --- | --- | --- |
| `ENIGMO_AI_PROVIDER` | Text provider: `gemini` or `groq` | `groq` for older .env files |
| `GEMINI_API_KEY` | Gemini Developer API key | — |
| `GEMINI_MODEL` | Gemini text model | `gemini-3.8-flash` |
| `GROQ_API_KEY` | Groq API key | — |
| `GROQ_MODEL` | Groq text model | `openai/gpt-oss-120b` |
| `GROQ_STT_MODEL` | Groq Whisper speech-to-text model | `whisper-large-v3` |

Install the SDK for each provider you intend to use:

```bash
# Gemini text provider
.venv/bin/python -m pip install google-genai

# Groq text provider or optional Groq Whisper voice transcription
.venv/bin/python -m pip install groq
```

Example Gemini configuration:

```dotenv
ENIGMO_AI_PROVIDER=gemini
GEMINI_API_KEY=your_gemini_key
GEMINI_MODEL=gemini-3.8-flash
```

Example Groq configuration:

```dotenv
ENIGMO_AI_PROVIDER=groq
GROQ_API_KEY=your_groq_key
GROQ_MODEL=openai/gpt-oss-120b
```

Only the selected text provider's key is required for text chat, action routing, cybersecurity/CVE summaries, and memory synthesis. The other provider's SDK and key are not needed unless you select that provider or use a separate feature that requires it.

**Voice transcription is currently a separate Groq Whisper integration.** If `ENIGM0_ENABLE_VOICE=true`, configure `GROQ_API_KEY` and, optionally, `GROQ_STT_MODEL`, even when Gemini is selected for text generation. Gemini selection does not silently route audio to Google.

Provider SDK calls are lazy: ENIGM0 can start without initializing a cloud SDK. The chosen provider is initialized on the first text-generation request. Missing credentials or SDKs produce a provider-specific configuration error; there is no silent provider fallback.

Copy the root `.env.example` to `.env` and enter credentials locally. Keep `.env` untracked and never paste secrets into issues or chat.

## Telegram and optional services

- `ENIGM0_ENABLE_TELEGRAM`: defaults to `false`. Set to `true` to explicitly enable the Telegram background bridge.
- `TELEGRAM_BOT_TOKEN`: required Telegram bot token.
- `TELEGRAM_ALLOWED_CHAT_ID`: required numeric ID of your private Telegram chat with the bot.
- `TELEGRAM_ALLOWED_USER_ID`: required numeric Telegram user ID for the one person authorized to issue commands. The bridge rejects group, supergroup and channel messages, missing sender identities, bot senders, other users, and any private chat not matching the configured chat ID. Both IDs must be configured along with the bot token and explicit opt-in; group access is not supported.
- `ENIGM0_ENABLE_OMNI_LOGGER`: leave `false` unless active-window and clipboard observation is deliberately enabled.
- `ENIGM0_ENABLE_VOICE`: defaults to `false`. Set to `true` only when you intend to start wake-word and microphone listening. The API/UI can run without microphone activation.

## Persistent memory relevance

Persistent memory is stored in `brain/memory_data` by default. Install its dependencies with `.venv/bin/python -m pip install -r requirements-memory.txt`.

| Setting | Purpose | Default |
| --- | --- | --- |
| `ENIGMO_MEMORY_PATH` | Override the persistent ChromaDB directory | `brain/memory_data` |
| `ENIGMO_MEMORY_MODEL` | Sentence-Transformers embedding model | `all-MiniLM-L6-v2` |
| `ENIGMO_MEMORY_MIN_SIMILARITY` | Minimum cosine similarity required before a fact is added to the AI context; valid range is 0.0–1.0 | `0.40` |

Recall first asks ChromaDB for a bounded candidate set, then calculates cosine similarity between the query embedding and each candidate's stored embedding. Only facts meeting the threshold are returned, ordered from highest to lowest cosine similarity. If no candidate meets the threshold, recall returns an empty string rather than injecting unrelated memories.

The threshold defaults to `0.40`. Increase it to make recall stricter; decrease it to admit looser semantic matches. Invalid values fall back to the default. This cosine re-scoring works with the existing collection's stored vectors and does not change its index metric, recreate the collection, or require deleting/migrating `brain/memory_data`.

## Approval behavior

The active desktop chat surface polls the local API for pending requests. A request includes its action, exact target, source channel and expiry. Approval tickets are in-memory, expire after the configured short TTL, are tied to the exact action/resource and can be consumed only once.

The API listens on loopback. CORS is limited to the Vite development origins at `127.0.0.1:5173` and `localhost:5173`; the approval POST also requires the dedicated header used by the explicit desktop button. This is local-origin/CSRF friction, not cryptographic authentication against another process running as the same user.

Supported approved operations in this milestone are configured app launch, valid HTTP(S) URL opening, one-shot screen analysis and memory writes. Read-only chat, weather, crypto, web search and cyber/CVE lookups remain available without desktop approval.

Keyboard automation is disabled. The current desktop adapter cannot bind an approval ticket to a verified destination window, so focus can change between review and execution. ENIGM0 blocks typing requests instead of risking input in an unintended application. Re-enable this capability only after a destination-window identity is captured, shown in the approval preview, and revalidated immediately before typing.

Arbitrary agent-generated Python/PowerShell and unrestricted self-editing remain blocked. The old agent modules are not a supported execution path. They will only be reconsidered after a constrained Linux tool runner, path confinement, reviewable diffs and tests exist.

## Privacy changes

- Screen capture is one-shot and occurs only after the user approves a vision request. Frames are encoded in memory and are not written to `brain/current_view.png`.
- Omni-Logger is disabled by default. Enabling it permits active-window and clipboard collection.
- Telegram requires both a private-chat ID and a separately configured sender user ID; group chats and other senders are denied before AI or execution is reached.

## Linux API Runtime

Install the API dependencies inside the project virtual environment:

```bash
.venv/bin/python -m pip install fastapi uvicorn python-dotenv "websockets>=13.0"
```

Install persistent-memory dependencies separately with `.venv/bin/python -m pip install -r requirements-memory.txt` as described above.

The API uses Uvicorn's `websockets-sansio` implementation with a 16 KiB maximum WebSocket message size.

Start the API:

```bash
.venv/bin/python api_server.py
```

The API binds to `127.0.0.1:8000`. WebSocket connections are accepted only from the configured Vite frontend origins.

Speech output additionally requires `edge-tts` and `pygame`. Microphone and wake-word input remain opt-in.

## Legacy Tk entrypoint

`jarvis_ui.pyw` is intentionally retired. It predates the shared desktop approval panel and lifecycle management, so it now exits with migration instructions and cannot start background workers or execute actions. Use the Linux API runtime and React frontend described above; this keeps all execution channels behind the same approval workflow and process-level instance lock.

Start the frontend in a second terminal after installing its dependencies:

```bash
cd frontend
npm ci
npm run dev
```
