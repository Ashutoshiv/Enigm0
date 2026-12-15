# ENIGM0 2.0 — Repository Architecture Audit

**Audit date:** 2026-12-15  
**Audited baseline:** `main` at `6a741fd10b75ef62487f39972ef0d5006d04917c`  
**Working branch:** `feat/enigm0-linux-first-2.0`  
**Scope:** Static source inspection of the GitHub repository. No claim of runtime testing is made in this document.

## Executive summary

ENIGM0 already contains substantial experiments and reusable building blocks: a Python assistant brain, Groq-backed intent routing, ChromaDB memory, OpenWakeWord, cloud speech recognition and synthesis, screen analysis, cybersecurity retrieval, CVE lookup, a task-agent prototype, a Telegram bridge, and a React interface.

It is not yet a dependable Linux desktop assistant. The main blockers are platform-specific execution, unsafe action paths, lifecycle coupling, incomplete integration between newer and older UI/backend modules, and inconsistent data/configuration contracts.

**Recommendation:** keep ENIGM0 as the product and migrate in place on a feature branch. Do not replace the repository with OpenUltron. Reuse ideas and independently verified components, while building the desktop experience for Arch Linux/Hyprland.

## Baseline repository observations

- The default branch is `main`; the audit baseline is commit `6a741fd`.
- The repository is Python-heavy with a React 19 / TypeScript / Vite frontend.
- `api_server.py` exposes a FastAPI WebSocket at `/ws/chat` and imports `master.py`.
- `master.py` centralizes model routing, wake-word listening, execution, memory, vision, Telegram and background services.
- The frontend entry point `frontend/src/main.tsx` imports `frontend/src/App.tsx`. The repository also contains a second shell/layout and placeholder page/service structure.
- ChromaDB stores user facts under `brain/memory_data` and cyber knowledge under `brain/chroma_db`.
- No root Python dependency manifest was present in the audited tree.
- The repository contains generated/dependency artifacts (including `node_modules`, Python bytecode/cache artifacts, audio/temp files and local database artifacts). These should be handled in a separate, reviewed repository-hygiene change, not deleted blindly.

## Findings and severity

### P0 — execution and privacy boundaries

1. **Unrestricted self-editing:** `skills/architect.py` accepts a model-produced filepath and overwrites that path. It has no project-root confinement, patch review, diff, test gate or explicit approval step.
2. **Unrestricted agent execution:** `skills/agent_core.py` executes model-produced PowerShell and Python. The prompt is Windows-specific, and the execution path has no general command allowlist or mandatory approval boundary.
3. **Platform-specific app launch:** `master.py` uses `os.system(f"start {target}")`, which is Windows-specific and interpolates model output into a shell command.
4. **Screen/clipboard monitoring:** `brain/vision.py` continuously captures the screen and writes a frame to `brain/current_view.png`. `senses/omni_logger.py` silently observes the active window and clipboard. These must become explicit, visible, opt-in capabilities with pause controls, minimised collection and retention rules.
5. **Telegram first-user trust:** `senses/mobile_bridge.py` grants control to the first chat ID that messages the bot. Authorization must instead be an explicit configured allowlist; first-contact enrollment is not an acceptable trust boundary.

### P1 — reliability and architecture

1. **Import-time side effects:** `master.py` creates a lock file, loads audio/runtime dependencies and initializes clients as a module import side effect. This makes tests, API startup and CLI startup fragile.
2. **Lock ownership conflict:** `api_server.py` removes `jarvis_bot.lock` during import/startup while `master.py` creates and owns the same lock. Startup must have one process-level lifecycle owner and must not delete a live process's lock.
3. **Web server and microphone lifecycle are coupled:** FastAPI startup launches an infinite voice loop in a daemon thread. The API process therefore owns server, wake-word, microphone and background integrations together. These need independently startable services and coordinated shutdown.
4. **Shared global conversation state:** `master.active_chat_history` is shared across WebSocket clients and the voice loop. Use per-session conversation IDs and a persistence layer with explicit retention.
5. **TTS concurrency:** speech playback and mixer initialization are global mutable resources. Concurrent API and voice tasks can collide. Use a single speech queue/worker and a clear audio-device owner.
6. **Memory export mismatch:** `master.py` imports `memory_core` from `brain.memory`, but the inspected `brain/memory.py` defines `AssistantMemory` and does not export `memory_core`. The import falls into the dummy-memory fallback, so the advertised persistent memory path is not connected through this import.
7. **Memory ID collision:** memory IDs use second-resolution timestamps with `collection.add`; repeated facts in the same second can collide. Use UUIDs, explicit deduplication and idempotent writes.
8. **CVE collection mismatch:** `daily_sync.py` writes to MongoDB collection `vulnerabilities`; `brain/cve_bridge.py` reads collection `cves`. Its configuration contract also differs: sync constructs a URI from component variables, while the lookup expects `MONGO_URI`.
9. **Vision portability and data handling:** `PIL.ImageGrab` and the current cursor/screen loop are not a robust Wayland capture interface. Use a Linux portal/PipeWire capture design and keep frames in memory by default.
10. **Frontend duplication:** `App.tsx` contains a legacy chat shell and a hard-coded WebSocket URL. A newer routed shell, stores, services and placeholder pages coexist. Establish one active frontend architecture before adding HUD features.
11. **CORS policy:** `api_server.py` allows all origins while also enabling credentials. Use an explicit local-origin allowlist and localhost binding.
12. **Error/health visibility:** the frontend currently exposes a basic health fetch helper, but the audited API source does not define the corresponding `/health` endpoint.

### P2 — portability, maintainability and performance

- The agent planner explicitly asks for Windows tasks and the executor invokes PowerShell. Replace this with a capability-based Linux adapter; never perform a blind global PowerShell-to-Bash text substitution.
- `pygetwindow` is not a suitable Hyprland/Wayland window-awareness foundation. Prefer compositor-native IPC and explicit permissions.
- Clipboard integration needs an explicit Wayland backend and user opt-in.
- Python dependencies are imported across modules without a single pinned, documented Linux dependency manifest.
- The repo's ignore rules do not exclude every generated artifact. Repository hygiene needs a reviewed plan to avoid accidentally committing secrets, recordings, databases, caches or build output.
- The current agent's step plan is limited to 2–4 steps and executes generated code directly; it needs typed plans, constrained tool schemas, timeouts, audit logs, approvals and recovery/rollback.
- Model routing and tool execution are mixed in `master.py`; separate intent parsing, policy evaluation, tool adapters and response composition.

## Existing assets to preserve

| Area | Existing assets | Migration treatment |
|---|---|---|
| Intent router | `master.ask_local_ai` | Replace with typed model/provider router; preserve useful prompts and actions |
| Conversation | `active_chat_history` | Migrate to session-scoped history |
| Wake word | OpenWakeWord integration | Keep, isolate into voice service |
| STT | Groq Whisper transcription | Keep as cloud provider; add local backend |
| TTS | Edge TTS / pygame | Keep as optional provider; add offline provider and single playback queue |
| Memory | ChromaDB + MiniLM | Repair/export interface, add tests and migration metadata |
| Vision | Ollama/LLaVA screen analysis | Convert to user-triggered, permissioned Linux screen capture |
| Cyber | MITRE retrieval and NVD bridge | Preserve and repair ingestion/collection contracts |
| Agent | Planner/iterative executor | Replace unsafe executor with approved, typed Linux tools |
| Telegram | Telebot bridge | Preserve only after static allowlist authentication |
| UI | React, TypeScript, Zustand, Framer Motion | Consolidate and evolve into the ENIGM0 HUD |

## Proposed target architecture

1. **Desktop shell:** React/TypeScript HUD and optional Quickshell/Wayland shell bridge. The HUD is a client, not the owner of the assistant lifecycle.
2. **API gateway:** FastAPI with validated request/response models, localhost-only defaults, health/readiness endpoints and per-session WebSockets.
3. **Orchestrator:** session manager, model router, intent/tool planner, policy evaluator and response composer.
4. **Provider adapters:** local Ollama; configurable cloud LLM; local Whisper/faster-whisper; optional cloud STT; local/cloud TTS; vision providers.
5. **Capability tools:** Linux app launcher, Hyprland IPC, read-only system diagnostics, browser adapter, file tools, screen capture and cybersecurity knowledge tools.
6. **Memory:** explicit user-approved facts, session history, semantic retrieval, deduplication and deletion controls.
7. **Policy/security:** least privilege, per-action risk levels, approval UI, command allowlist, path confinement, secrets isolation and audit trail.
8. **Workers:** voice listener, speech playback, Telegram and scheduled sync each run as controlled workers with health checks and shutdown.

## Acceptance principles

- Nothing executes merely because a model emitted a command or code block.
- Destructive, privileged, network-changing, file-writing and source-editing actions require an approval token tied to the exact previewed action.
- User-visible privacy controls govern microphone, screen, clipboard and remote integrations.
- Local mode remains functional without cloud credentials for the capabilities advertised as offline.
- The assistant reports uncertainty, provenance and execution results; it does not claim an action succeeded without observing its result.
- Every new tool has unit tests and a dry-run path before it is enabled in the UI.
- Existing memory and cyber databases are migrated with backups and integrity checks; no existing data is removed as part of a code refactor.

## Known limitations of this audit

This is a static review of repository source on the recorded commit. It does not establish which code is currently installed or running on the user's laptop, nor does it claim successful microphone, audio, Ollama, GPU, Hyprland, Telegram, MongoDB or browser integration tests. Those require a local diagnostic run on the target Arch system.
