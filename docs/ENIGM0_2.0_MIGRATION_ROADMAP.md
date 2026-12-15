# ENIGM0 2.0 — Linux-First Migration Roadmap

**Working branch:** `feat/enigm0-linux-first-2.0`  
**Baseline:** `main` at `6a741fd10b75ef62487f39972ef0d5006d04917c`

## Product objective

Build ENIGM0 into a personal, voice-first, privacy-controlled Linux desktop assistant inspired by the useful interaction model of OpenUltron, while retaining ENIGM0's memory, cybersecurity intelligence, vision and agent ambitions.

This is an evolution of ENIGM0, not a rebrand or a replacement.

## Non-negotiable constraints

- Arch Linux + Hyprland is the primary desktop target.
- The existing active NEXUS wallpaper, Hyprland configuration and system services must not be changed as a side effect of ENIGM0 work.
- Preserve existing project data and memory stores. Any database schema change requires backup, migration and verification.
- Do not modify the original `main` branch until the feature branch passes review and local tests.
- No autonomous shell execution, unrestricted self-editing, silent screen capture, clipboard collection or first-contact remote authorization.
- Keep the assistant usable with cloud providers disabled wherever a local provider is available.
- Prefer incremental, reversible commits over broad rewrites.

## Phases and gates

### Phase 0 — Baseline and safety foundation (current)

- [x] Identify the actual default branch and baseline commit.
- [x] Create isolated feature branch.
- [x] Perform static architecture audit.
- [x] Add a pure, testable action/command policy module.
- [x] Add unit tests for policy decisions (27 tests currently passing in GitHub Actions, Python 3.12).
- [ ] Establish a single documented backend startup path before changing runtime wiring.

**Gate:** policy tests pass; no command is executed by the policy module.

### Phase 1 — Linux compatibility and service boundaries

- [x] Add an in-memory, expiring, single-use approval registry bound to the exact action and resource.
- [x] Add a Linux desktop launcher for a short, fixed application allowlist; launch uses argv directly and never invokes a shell.
- [x] Add unit tests for approval expiry boundaries, exact-resource matching, replay prevention and launcher behavior.
- [ ] Add authenticated/local-only API routes for preview, approve, reject and execute; do not expose approval methods through unauthenticated routes.
- [ ] Replace Windows-only application launch and PowerShell agent assumptions with Linux tool adapters.
- Replace Windows-only application launch and PowerShell agent assumptions with Linux tool adapters.
- Move import-time work behind explicit factories/startup functions.
- Remove conflicting lock-file ownership and define one process lifecycle.
- Decouple the HTTP/WebSocket server from microphone capture and TTS playback.
- Introduce structured health/readiness reports and configuration validation.
- Define a pinned optional-dependency strategy for Arch Linux.

**Gate:** API can start without opening a microphone; voice service can run and stop independently; no Windows-only command is dispatched on Linux.

### Phase 2 — Intelligence and accuracy

- Replace loosely structured JSON routing with typed schemas and provider adapters.
- Route between local Ollama models and cloud models based on capability, latency, privacy and availability.
- Keep model choice configurable; benchmark memory/latency on the user's 6 GB RTX 4050 and 14 GB RAM.
- Add retrieval evaluation for personal memory and cyber knowledge.
- Fix memory initialization, idempotent writes, fact provenance, correction and deletion.
- Align NVD sync and lookup on one documented collection and schema.

**Gate:** golden test set for intent/tool selection, memory retrieval, cyber retrieval and refusal/uncertainty behavior.

### Phase 3 — Voice experience

- Keep OpenWakeWord as an offline wake-word option.
- Add local faster-whisper as the offline STT provider; retain cloud Whisper as optional fallback.
- Add a local TTS provider and retain Edge TTS as optional cloud voice.
- Use a single playback queue with interrupt/stop support.
- Add language and device settings, mic status, push-to-talk and a clear standby state.

**Gate:** repeated wake/listen/respond/interrupt cycles without deadlock, duplicate microphones or stuck playback.

### Phase 4 — Linux desktop and vision

- Add Hyprland IPC adapter for active workspace/window and safe focus/launch operations.
- Add native Linux application launching without shell interpolation.
- Replace passive screen polling with explicit screenshot or temporary live-session permission.
- Keep screenshots in memory by default; provide visible capture state and a stop control.
- Add file-manager and browser adapters behind tool schemas.

**Gate:** every desktop action has an observable result; capture is visible, opt-in and stoppable.

### Phase 5 — HUD and interaction

- Consolidate the current legacy `App.tsx` and newer placeholder shell into one routed frontend.
- Add neural orb states: idle, listening, thinking, speaking, approval-needed, error.
- Add real-time transcript, tool activity, cancellation and approval previews.
- Add audio device/provider settings, connection status and privacy controls.
- Match ENIGM0's own identity; use OpenUltron as a feature reference, not copied branding.

**Gate:** keyboard-accessible, reconnecting UI; WebSocket disconnects do not lose the session or imply task success.

### Phase 6 — Integrations and autonomy

- Secure Telegram with a configured user/chat allowlist.
- Add browser tasks with explicit domain and action permissions.
- Add Gmail and Calendar only as separately enabled integrations.
- Use scheduled workers for sync and reminders.
- Build typed multi-step plans, checkpoints, per-step approval and rollback where possible.
- Make self-improvement generate a patch/diff on a feature branch; require tests and explicit approval before applying.

**Gate:** integration permissions are visible and revocable; agent cannot silently escalate privileges or bypass the approval system.

### Phase 7 — Release hardening

- Run static checks, unit tests, integration tests and target-laptop smoke tests.
- Benchmark idle and active CPU, RAM, GPU, latency and battery consumption.
- Add install/uninstall/update scripts and systemd --user units only after service behavior stabilizes.
- Document recovery, backup and upgrade procedures.

**Gate:** reproducible setup, verified rollback, performance baseline and user acceptance.

## First implementation batch

The initial code changes should be narrowly scoped:

1. Add `skills/security/action_policy.py` as a pure policy decision module. It must never execute commands.
2. Add stdlib `unittest` coverage for allowed, approval-required and blocked actions/commands.
3. Add a local test command to project documentation.
4. Do not wire policy into `master.py` until the current execution flow is refactored; an incomplete gate is worse than no gate because it can create false confidence.

## Local verification commands

From the repository root on Arch Linux:

```bash
python -m unittest discover -s tests -v
python -m compileall -q skills/security tests
```

Frontend and backend runtime checks will be added once the dependency manifest and app entry point are consolidated. Do not run the existing assistant as a routine test until microphone, screen capture and automation side effects have been disabled or isolated.
