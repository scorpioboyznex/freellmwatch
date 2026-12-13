# Contributing to freellmwatch

Thanks for helping! The most valuable contributions:

1. **"Provider changed" reports** — free tier, endpoint, signup link or reset
   rule changed. Include the official docs URL and the date you checked.
   Provider facts live in `providers.json` (and the embedded fallback in
   `freellmwatch.py` — keep both in sync; a test enforces it).
2. **New provider requests** — only providers with a real free API tier.
   Include: probe endpoint that doesn't burn quota, how remaining quota is
   read (accurate / partial / estimate), reset rule, signup URL, and whether
   a credit card is required — all from official docs.
3. **Bug reports** — include your OS, Python version, the command you ran,
   and the output with keys masked. Never paste a real API key.

## Ground rules

- Python standard library only. Zero dependencies is a feature.
- Keys never leave the user's machine. No telemetry, ever.
- Estimates must stay labelled as estimates. Never invent a quota number.
- One legitimate account per provider. No multi-key rotation, no limit bypass.
- Probes must not burn user quota by default (metadata endpoints only).

## Tests

```sh
python3 -m unittest discover -s tests
```

Tests use mocked provider responses — no network, no real keys.
