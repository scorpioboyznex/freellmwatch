# Changelog

## v0.2.0 — 2026-12-13

Auto-detect release: more free providers, your own providers, and the LLM
built into your agent harness.

- **5 new providers (13 total)**, free tiers verified against official docs
  2026-12-13: SambaNova (partial, day headers), Cohere (estimate, trial key
  labelled evaluation-only), Pollinations + OVH AI Endpoints (keyless
  estimates), Numes (partial, live `:free` catalog discovery).
- Rejected after verification: Together AI ($15 minimum, no free trial),
  Fireworks AI ($1 one-time starter credit), DeepInfra (card/pre-pay
  required), HuggingFace (zero free inference credits), GitHub Models
  (retired 2026-07-30), Yeta (pay-per-token), Apinex (unstable quota,
  top-up gate). One-time trial credits are not a free tier.
- **Custom OpenAI-compatible providers** via `custom_providers` in config:
  probe `{base_url}/models`, generic rate-limit headers, always labelled
  `ESTIMATE`. No code update needed to monitor a new endpoint.
- **Key auto-detection expanded**: env-var dictionary covers all providers;
  `status` reports detected key variable names (never values, never imports
  without opt-in in `init`).
- **Agent harness detection** (`freellmwatch harnesses` + dashboard section):
  Claude Code, Muse, Gemini CLI, Antigravity, OpenCode, Cursor/Grok
  Build, Muse, Aider, Cline, Windsurf/Devin, Zed, Continue, Goose,
  Crush, Hermes — installed/model/provider/free option. Credentials are
  never read (existence + allowlisted fields + env names only). Quota is
  honestly "not readable locally" with where to check, except opt-in
  `harnesses --usage` for Antigravity (`agy usage --json`, quota fields only).

## v0.1.0 — 2026-12-13

First release.

- 8 free LLM providers: OpenRouter + TokenHarbor (accurate quota), Groq
  (partial, from rate-limit headers), Gemini / Cloudflare Workers AI /
  BlockRun / Kilo / NVIDIA NIM (honestly labelled estimates).
- Zero-to-first-key onboarding: BlockRun + Kilo work keyless with zero signup;
  built-in provider directory with verified signup links; `init` wizard with
  opt-in `.env` key detection; `demo` mode with clearly labelled sample data.
- CLI: `init`, `demo`, `status` (+ `--json`), `dashboard`, `watch`
  (+ webhook alerts), `models` (free-model catalog diff).
- Neon HTML dashboard, single file, no CDN, motion gate + Pause/Resume,
  keyboard-first, 375px-friendly.
- Python standard library only. Keys never leave your machine.
