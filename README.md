<div align="center">

<img src="docs/banner.png" alt="freellmwatch — free LLM API quota checker" width="100%">

# freellmwatch — Free LLM API Quota Checker

**Know which of your free LLM keys still work — quota, reset times and live probes
for every free AI API. Local, BYO key, no gateway.**

**No keys yet? Four providers work with zero signup — we'll walk you to your first key.**

**Plus: auto-detects the agent harnesses on your machine** (Claude Code, Codex, Gemini CLI, Antigravity, OpenCode, Cursor, Copilot…) and the LLM built into each — credentials are never read.

[![Free](https://img.shields.io/badge/free-no%20limits%2C%20no%20sign--up-00b7ff?style=for-the-badge)](https://github.com/bangdodonbotak-art/freellmwatch)
[![MIT](https://img.shields.io/badge/license-MIT-22d3ee?style=for-the-badge)](LICENSE)
[![Local only](https://img.shields.io/badge/local--only-keys%20never%20leave%20your%20machine-00d4ff?style=for-the-badge)](#security--privacy)
[![Python stdlib](https://img.shields.io/badge/python-stdlib%20only%2C%20zero%20dependencies-3776ab?style=for-the-badge)](#install)
[![13 providers](https://img.shields.io/badge/13%20providers-OpenRouter%20%C2%B7%20Groq%20%C2%B7%20Gemini%20%C2%B7%20more-ff2ea6?style=for-the-badge)](#providers)

<img src="docs/dashboard.png" alt="freellmwatch dashboard — free LLM quota, reset countdowns and live probe status per provider" width="100%">

*Demo data shown. Your dashboard shows your keys, your quota, your timezone.*

<img src="docs/demo.gif" alt="freellmwatch demo — terminal status table and neon dashboard" width="100%">

</div>

## The problem

You have a pile of free LLM API keys. Every morning you have no idea which ones still
work, how much quota is left, or when they reset — 00:00 UTC? Midnight Pacific?
A rolling 7-day window? Per-IP hourly buckets?

**freellmwatch** probes every free provider you use and answers in one glance:

> **OpenRouter: alive, 37/50 left, resets 07:00 your time.**
> **Gemini: exhausted, resets 15:00 your time.**
> **Kilo: rate-limited, back in 41 minutes.**

It's a local observability dashboard + CLI for free LLM API keys — a free LLM
API quota checker and rate-limit tracker. It is **not** a gateway: your requests
never pass through it. Your keys never leave your machine. There is no server,
no account, no telemetry.

## Install

One command, no sudo, no dependencies (Python 3 standard library only):

```sh
curl -fsSL https://raw.githubusercontent.com/bangdodonbotak-art/freellmwatch/main/install.sh | sh
```

Or clone and run it directly:

```sh
git clone https://github.com/bangdodonbotak-art/freellmwatch.git
cd freellmwatch
python3 freellmwatch.py demo
```

## Quickstart (60 seconds)

```sh
freellmwatch demo       # see it with sample data — no setup at all
freellmwatch status     # 4 keyless providers already work, zero signup
freellmwatch harnesses  # which agent harnesses + built-in LLMs are on this machine
freellmwatch init       # guided setup: paste keys, or get walked to your first one
freellmwatch dashboard  # neon HTML dashboard with reset countdowns
```

## No keys yet? Start here

Four providers need **zero signup and zero keys** — they work the second you run
`freellmwatch status`. For the rest, `freellmwatch init` walks you through
getting each key, and the built-in directory tells you exactly what each free
tier gives you. Verified against official docs on 2026-12-13:

| Provider | Free tier | Credit card? | Get a key |
|---|---|---|---|
| **BlockRun** | Free models, 10 req/min + 100/hour per IP | No — no signup at all | Nothing to do, it just works |
| **Kilo AI Gateway** | `:free` models, 200 req/hour per IP | No — anonymous | Nothing to do, it just works |
| **OpenRouter** | `:free` models, 20/min, 50/day (1,000/day after $10 lifetime credits) | No | [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys) |
| **TokenHarbor** | Free allowance, rolling 7-day window | No | [tokenharbor.ai/dashboard/api-keys](https://tokenharbor.ai/dashboard/api-keys) |
| **Groq** | Free plan, rate-limited per model | Not stated in official docs | [console.groq.com/keys](https://console.groq.com/keys) |
| **Google Gemini** | Free tier within per-project rate limits | No | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) |
| **Cloudflare Workers AI** | 10,000 Neurons/day, resets 00:00 UTC | No | [dash.cloudflare.com/sign-up](https://dash.cloudflare.com/sign-up) |
| **NVIDIA NIM** | Free prototyping, up to ~40 RPM | Not stated in official docs | [build.nvidia.com/settings/api-keys](https://build.nvidia.com/settings/api-keys) |
| **SambaNova** | 20 requests/day per model while no payment method is linked | No | [cloud.sambanova.ai](https://cloud.sambanova.ai) |
| **Cohere** | Trial key: 1,000 calls/month, 20 chat req/min — evaluation only, not commercial | Not stated in official docs | [dashboard.cohere.com/api-keys](https://dashboard.cohere.com/api-keys) |
| **Pollinations** | Classic API: 100 replies/day per IP, ≥45s between requests | No — no signup at all | Nothing to do, it just works |
| **OVH AI Endpoints** | Anonymous sandbox: 2 req/min per IP per model | No — anonymous | Nothing to do, it just works |
| **Numes** | `:free` marketplace models, zero-priced endpoints only (offers rotate) | No (email verification) | [numes.ai](https://numes.ai/) |

Already have keys buried in a `.env` file? `freellmwatch init` can find them —
**only if you explicitly say yes**, showing variable names only, importing
nothing unless you pick it.

## Providers

Honesty is a feature: every quota figure carries a badge saying how it was
obtained. Estimates never dress up as accurate numbers.

| Provider | Remaining quota | Reset | Badge |
|---|---|---|---|
| OpenRouter | Exact used/limit/remaining from the provider API | 00:00 UTC | `ACCURATE` |
| TokenHarbor | Exact % + reset timestamp from the provider API | Rolling 7×24h personal window | `ACCURATE` |
| Groq | Requests/day + tokens/min from rate-limit headers | From response headers | `PARTIAL` |
| Google Gemini | Local estimate (no quota endpoint exists) | Midnight Pacific, DST-aware | `ESTIMATE` |
| Cloudflare Workers AI | Local Neuron estimate (10,000/day) | 00:00 UTC | `ESTIMATE` |
| BlockRun | Per-IP estimate (10/min + 100/hour), keyless | Rolling window | `ESTIMATE` |
| Kilo AI Gateway | Per-IP estimate (200/hour), keyless | Rolling window | `ESTIMATE` |
| NVIDIA NIM | RPM estimate, prototyping-only | Rolling | `ESTIMATE` |
| SambaNova | Requests/day per model from `x-ratelimit-*-day` headers | From response headers | `PARTIAL` |
| Cohere | Trial cap estimate (1,000 calls/month, no quota endpoint) | Monthly, date unpublished | `ESTIMATE` |
| Pollinations | Per-IP estimate (100 replies/day), keyless | 00:00 UTC | `ESTIMATE` |
| OVH AI Endpoints | Anonymous sandbox estimate (2/min/IP/model), keyless | Per-minute window | `ESTIMATE` |
| Numes | Live `:free` catalog count; free quota is not published | Not published | `PARTIAL` |
| **Your custom provider** | Generic rate-limit headers from any OpenAI-compatible `/models` | From response headers | `ESTIMATE` |

Plus: **free-model catalog diffing** (`freellmwatch models`) — when a free model
quietly dies or a new one appears, you see `+ new` / `- gone` instead of finding
out mid-request. And **key auto-detection**: if `GROQ_API_KEY`, `SAMBANOVA_API_KEY`,
`COHERE_API_KEY`, `NUMES_API_KEY` (or any known variable) is already in your
environment, `status` tells you by name — importing still needs your explicit
opt-in in `init`.

### Bring your own provider

Any OpenAI-compatible endpoint can be monitored without waiting for an update.
Add it to `~/.config/freellmwatch/config.json`:

```json
{
  "custom_providers": [
    {"id": "myapi", "name": "My API",
     "base_url": "https://example.com/v1",
     "env_var": "MYAPI_KEY",
     "signup_url": "https://example.com/keys"}
  ]
}
```

freellmwatch probes `GET {base_url}/models`, reads generic `x-ratelimit-*`
headers when present, and labels the result `ESTIMATE` — a custom endpoint has
no verified quota semantics, so it never pretends otherwise.

## Agent harnesses on this machine

Your coding agent has an LLM built in — which one, on which provider, and is it
free? `freellmwatch harnesses` (also a dashboard section) auto-detects
**Claude Code, Muse, Gemini CLI, Antigravity (`agy`), OpenCode, Cursor /
Grok Build, Muse, Aider, Cline, Windsurf / Devin Desktop, Zed AI,
Continue, Goose, Crush and Hermes Agent**: installed or not, configured model,
provider (subscription vs API key vs custom base URL), and each one's free
option — Antigravity's free weekly quota, OpenCode's free built-in models,
Copilot Free, and friends.

**Security red line, explicit:** harness detection reads only binary presence
on PATH, whether known config/credential files *exist*, allowlisted non-secret
config fields (model / provider / base URL / auth type), and env var *names*.
It **never opens credential files, never reads tokens, cookies or API-key
values, and never dumps a whole config** — several harness configs mix model
settings and keys in one file, so every parser is a field allowlist, covered by
tests with planted secrets.

Quota honesty applies here too: besides Antigravity's opt-in
`freellmwatch harnesses --usage` (runs `agy usage --json`, shows quota fields
only), no harness exposes remaining quota in a local file — so freellmwatch
tells you where to check (`/usage`, `/status`, `/stats model`) instead of
inventing a number.

## Commands

```sh
freellmwatch init                    # zero-to-first-key setup wizard
freellmwatch demo                    # sample data, clearly labelled DEMO
freellmwatch status                  # terminal table: status, quota, reset, latency
freellmwatch status --json           # stable JSON for scripts and agents
freellmwatch dashboard               # generate + open the HTML dashboard
freellmwatch watch --interval 300    # keep probing, alert on status change
freellmwatch watch --webhook <url>   # POST status changes to your webhook (no keys in payload)
freellmwatch models                  # free-model catalog diff vs last snapshot
freellmwatch harnesses               # agent harnesses + built-in LLM on this machine
freellmwatch harnesses --usage       # opt-in: real Antigravity quota via `agy usage`
```

Config lives at `~/.config/freellmwatch/config.json` (mode `600`, outside any
repo). Environment overrides: `FREELLMWATCH_OPENROUTER_KEY`,
`FREELLMWATCH_GROQ_KEY`, `FREELLMWATCH_TIMEZONE`, and friends — see
[config.example.json](config.example.json).

## Security & privacy

- **Keys never leave your machine.** There is no freellmwatch server. Probes go
  only to each provider's official API domain, from your machine, with your key.
- **No telemetry, no analytics, no account.** The whole tool is one Python file
  using only the standard library — audit it yourself in one sitting.
- **Probing doesn't burn quota.** Default probes hit metadata/allowance
  endpoints only, never chat completions. Intervals are polite and respect
  `Retry-After`.
- **One legitimate account per provider, by design.** The config format
  deliberately has no multi-key rotation. This is observability for your own
  keys, not a limit-bypass tool.
- **`.env` scanning is opt-in.** Nothing is read or imported unless you
  explicitly agree, and only variable names are ever shown.
- **Harness credentials are never read.** Detection is existence + allowlisted
  model/provider fields + env var names. Token files (`auth.json`,
  `.credentials.json`, `oauth_creds.json`, `state.vscdb`, …) are never opened.
- Keys are masked everywhere (`sk-or-…1234`) and never written to logs, JSON
  output, or the dashboard HTML.

## FAQ

**Does it send my keys anywhere?**
No. There is nowhere to send them — no server, no telemetry. Probes go directly
from your machine to each provider's official API.

**Does probing burn my free quota?**
No. Probes use metadata/allowance endpoints (e.g. OpenRouter `GET /key`,
TokenHarbor's read-only free-tier endpoint, model catalogs). No chat
completions are sent by default.

**Why is Gemini (or Cloudflare / BlockRun / Kilo / NVIDIA) an "estimate"?**
Because those providers don't expose remaining quota for API keys. Rather than
invent a number, freellmwatch labels it `ESTIMATE` and shows the reset rule it
does know. Where a provider does expose exact numbers (OpenRouter, TokenHarbor),
you get them, labelled `ACCURATE`.

**Is this against provider ToS?**
freellmwatch only reads status of your own legitimate account, one per
provider, at polite intervals. It doesn't route requests, rotate keys, farm
accounts, or bypass limits.

**I don't have any free LLM keys. Is this for me?**
Yes — that's the point of zero-to-first-key. BlockRun, Kilo, Pollinations and
OVH work with zero signup the moment you run it, and `freellmwatch init` walks
you to your first OpenRouter/Groq/Gemini key with the exact signup links above.
No agent harness either? `freellmwatch harnesses` points at the free ones.

**What about Cerebras / Mistral / Together / Fireworks / DeepInfra / HuggingFace / GitHub Models?**
Checked against official docs on 2026-12-13: Cerebras and Mistral free tiers no
longer include API access; Together requires a $15 credit purchase (no free
trial); Fireworks gives a one-time $1 starter credit, then suspends without a
payment method; DeepInfra requires a card or pre-pay; HuggingFace free users get
zero monthly inference credits; GitHub Models was fully retired on 2026-07-30.
One-time trial credits are not a free tier, so none of them are listed as free.
Paid-key monitoring may come later if there's demand — open an issue. Until
then, any of them can be added as a [custom provider](#bring-your-own-provider).

## Honest limitations

- Per-IP estimates (BlockRun, Kilo, Pollinations, OVH) can be off on shared
  IPs — someone else on your IP may be eating the bucket. Pollinations and OVH
  are best-effort sandboxes with no uptime guarantee.
- Numes `:free` supply is a marketplace: models can vanish at any time and the
  free quota is not published, so freellmwatch shows the live catalog count,
  not an invented remaining number.
- Cohere's free key is a trial key for evaluation — not production or
  commercial use — and its monthly reset date is not published.
- Free-tier numbers change without notice. Provider facts live in
  [providers.json](providers.json) so they can be fixed without a code release;
  if a provider changed, please open an issue.
- NVIDIA NIM free access is prototyping-only and prompts may be logged by
  NVIDIA for service improvement — the dashboard labels this.
- Groq's exact free limits are read live from headers, never hardcoded,
  because the published tables are ambiguous.

## Roadmap

- More providers as free tiers are verified (open an issue to request one);
  custom OpenAI-compatible providers already work today
- Desktop notifications, quota history graphs
- GitHub Action: "check my keys every morning"
- Prometheus exporter

## Contributing

Issues and PRs welcome — especially "provider changed" reports (free tier,
endpoint, signup link). Run the tests before submitting:

```sh
python3 -m unittest discover -s tests
```

Tests use mocked provider responses: no network, no real keys.

## License

[MIT](LICENSE) — free forever, no limits, no sign-up.

---

<div align="center">

**If freellmwatch saved your morning, give it a star ⭐**

Built by [bangdodonbotak-art](https://github.com/bangdodonbotak-art) ·
Sister tool: [MetaClean](https://github.com/bangdodonbotak-art/metaclean) — free metadata remover

</div>
