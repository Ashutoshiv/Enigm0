# ENIGM0 2.0 — Local Configuration and Approval Behavior

## Environment

Copy the root `.env.example` to `.env` and enter credentials locally. Keep `.env` untracked and never paste secrets into issues or chat.

- `GROQ_API_KEY`: existing cloud LLM/STT provider key.
- `TELEGRAM_BOT_TOKEN`: optional Telegram bot token.
- `TELEGRAM_ALLOWED_CHAT_ID`: required numeric chat ID. The Telegram bridge remains disabled when it is missing; it no longer trusts the first sender.
- `ENIGM0_ENABLE_OMNI_LOGGER`: leave `false` unless active-window and clipboard observation is deliberately enabled.
- `ENIGM0_ENABLE_VOICE`: defaults to `false`. Set to `true` only when you intend to start wake-word and microphone listening. The API/UI can run without microphone activation.

## Approval behavior

The active desktop chat surface polls the local API for pending requests. A request includes its action, exact target, source channel and expiry. Approval tickets are in-memory, expire after the configured short TTL, are tied to the exact action/resource and can be consumed only once.

The API listens on loopback. CORS is limited to the Vite development origins at `127.0.0.1:5173` and `localhost:5173`; the approval POST also requires the dedicated header used by the explicit desktop button. This is local-origin/CSRF friction, not cryptographic authentication against another process running as the same user.

Supported approved operations in this milestone are configured app launch, valid HTTP(S) URL opening, typing the previewed text into the currently focused application, one-shot screen analysis and memory writes. Read-only chat, weather, crypto, web search and cyber/CVE lookups remain available without desktop approval.

Arbitrary agent-generated Python/PowerShell and unrestricted self-editing remain blocked. The old agent modules are not a supported execution path. They will only be reconsidered after a constrained Linux tool runner, path confinement, reviewable diffs and tests exist.

## Privacy changes

- Screen capture is one-shot and occurs only after the user approves a vision request. Frames are encoded in memory and are not written to `brain/current_view.png`.
- Omni-Logger is disabled by default. Enabling it permits active-window and clipboard collection.
- Telegram requires a preconfigured numeric chat allowlist.
