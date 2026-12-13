# Changelog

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
