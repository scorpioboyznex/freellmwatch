#!/usr/bin/env python3
"""freellmwatch — know which of your free LLM keys still work.

Personal observability dashboard for free LLM API keys: quota, reset times
and live metadata probes for 13 free providers. Local only, BYO key, no
gateway: your keys never leave your machine, there is no server and no
telemetry. Python 3 standard library only — zero dependencies.

Quota honesty is the core design rule. Every provider is labelled with a
quota class and that badge is shown in every output:

  accurate  remaining quota comes from an official provider endpoint
  partial   remaining quota comes from rate-limit response headers
  estimate  no official readout; local estimate + reset calendar only

Probes are metadata-only (key/allowance/model-list endpoints). Probing never
sends a chat completion, so checking your quota does not burn your quota.
"""

from __future__ import annotations

import argparse
import http.client
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - Python < 3.9
    ZoneInfo = None  # type: ignore[assignment]

__version__ = "0.2.0"
USER_AGENT = (
    "freellmwatch/0.2.0 "
    "(+https://github.com/bangdodonbotak-art/freellmwatch)"
)
PROBE_TIMEOUT_SECONDS = 10
DEFAULT_WATCH_INTERVAL = 300
MIN_WATCH_INTERVAL = 60  # OpenRouter /key burst limit; TokenHarbor <=1/min

STATUSES = ("alive", "exhausted", "rate_limited", "dead", "unknown")
QUOTA_CLASSES = ("accurate", "partial", "estimate")

# ---------------------------------------------------------------------------
# Provider definitions.
#
# The canonical copy lives in providers.json next to this file so directory
# facts (signup links, free-tier summaries) can be edited without a code
# release. The embedded copy below is the fallback for single-file installs
# (install.sh ships this file alone); keep the two in sync.
#
# signup_url / credit_card verified against official docs 2026-12-13;
# "unknown" where official docs are silent. Do not invent URLs here.
# ---------------------------------------------------------------------------

EMBEDDED_PROVIDERS = [
    {
        "id": "openrouter",
        "name": "OpenRouter",
        "quota_class": "accurate",
        "keyless": False,
        "probe_url": "https://openrouter.ai/api/v1/key",
        "models_url": "https://openrouter.ai/api/v1/models",
        "auth": "bearer",
        "reset_rule": "daily 00:00 UTC",
        "free_summary": "Models tagged :free \u2014 20 req/min, 50 req/day (1,000/day if lifetime credits >= $10). Resets 00:00 UTC.",
        "signup_url": "https://openrouter.ai/settings/keys",
        "credit_card": False,
        "env_vars": [
            "OPENROUTER_API_KEY"
        ],
        "steps": [
            "Sign up / log in at openrouter.ai (no card required to start).",
            "Open Settings -> API Keys and click Create.",
            "Copy the sk-or-... key, then run `freellmwatch init`."
        ]
    },
    {
        "id": "tokenharbor",
        "name": "TokenHarbor",
        "quota_class": "accurate",
        "keyless": False,
        "probe_url": "https://tokenharbor.ai/api/cli/free-tier",
        "models_url": None,
        "auth": "bearer",
        "reset_rule": "rolling 7x24h personal window",
        "free_summary": "Free allowance as a percentage, rolling 7-day personal window. Free tier must be activated on the account first.",
        "signup_url": "https://tokenharbor.ai/dashboard/api-keys",
        "credit_card": False,
        "env_vars": [
            "TOKENHARBOR_API_KEY"
        ],
        "steps": [
            "Sign in at tokenharbor.ai (free, no card needed).",
            "Copy your Universal Key (thk_live_...) from the dashboard; activate free models if asked.",
            "Run `freellmwatch init` and paste the key."
        ]
    },
    {
        "id": "groq",
        "name": "Groq",
        "quota_class": "partial",
        "keyless": False,
        "probe_url": "https://api.groq.com/openai/v1/models",
        "models_url": "https://api.groq.com/openai/v1/models",
        "auth": "bearer",
        "reset_rule": "from x-ratelimit-reset-requests header",
        "free_summary": "Free tier per model per organization. Exact limits change and are read live from rate-limit headers, never hardcoded.",
        "signup_url": "https://console.groq.com/keys",
        "credit_card": "unknown",
        "env_vars": [
            "GROQ_API_KEY"
        ],
        "steps": [
            "Sign up / log in at console.groq.com.",
            "Open API Keys and click Create API Key.",
            "Copy the key, then run `freellmwatch init`."
        ]
    },
    {
        "id": "gemini",
        "name": "Google Gemini",
        "quota_class": "estimate",
        "keyless": False,
        "probe_url": "https://generativelanguage.googleapis.com/v1beta/models",
        "models_url": "https://generativelanguage.googleapis.com/v1beta/models",
        "auth": "x-goog-api-key",
        "reset_rule": "daily 00:00 America/Los_Angeles (DST-aware)",
        "free_summary": "Free RPM/TPM/RPD per project per model; daily quota resets at midnight Pacific. No quota endpoint exists, so remaining quota is an estimate.",
        "signup_url": "https://aistudio.google.com/apikey",
        "credit_card": False,
        "env_vars": [
            "GEMINI_API_KEY",
            "GOOGLE_API_KEY"
        ],
        "steps": [
            "Log in to Google AI Studio and accept the terms (new users get a default project + key).",
            "Open API Keys / Create API key if you need a new key.",
            "Copy the key, then run `freellmwatch init`."
        ]
    },
    {
        "id": "cloudflare",
        "name": "Cloudflare Workers AI",
        "quota_class": "estimate",
        "keyless": False,
        "probe_url": "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/models/search",
        "models_url": "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/models/search",
        "auth": "bearer+account_id",
        "reset_rule": "daily 00:00 UTC",
        "free_summary": "10,000 Neurons/day per account across all models, resets 00:00 UTC. Needs an API token (Workers AI Read) + Account ID.",
        "signup_url": "https://dash.cloudflare.com/sign-up",
        "credit_card": False,
        "env_vars": [
            "CLOUDFLARE_API_TOKEN"
        ],
        "steps": [
            "Create a Cloudflare account (no credit card required).",
            "Dashboard -> Workers AI -> Use REST API -> Create a Workers AI API Token.",
            "Copy the token + your Account ID, then run `freellmwatch init`."
        ]
    },
    {
        "id": "blockrun",
        "name": "BlockRun",
        "quota_class": "estimate",
        "keyless": True,
        "probe_url": "https://blockrun.ai/api/v1/models",
        "models_url": "https://blockrun.ai/api/v1/models",
        "auth": "none",
        "reset_rule": "per-IP window (10/min + 100/hour)",
        "free_summary": "No signup, no key: 10 req/min + 100 req/hour per IP on free models. Works right now.",
        "signup_url": "none needed",
        "credit_card": False,
        "env_vars": [],
        "steps": [
            "Nothing to do \u2014 keyless. It is probed automatically."
        ]
    },
    {
        "id": "kilo",
        "name": "Kilo AI Gateway",
        "quota_class": "estimate",
        "keyless": True,
        "probe_url": "https://ai-gateway.kilo.ai/api/v1/models",
        "models_url": "https://ai-gateway.kilo.ai/api/v1/models",
        "auth": "none",
        "reset_rule": "per-IP window (200/hour)",
        "free_summary": "No signup, no key: 200 req/hour per IP on :free models. Works right now.",
        "signup_url": "none needed",
        "credit_card": False,
        "env_vars": [],
        "steps": [
            "Nothing to do \u2014 keyless. It is probed automatically."
        ]
    },
    {
        "id": "nvidia",
        "name": "NVIDIA NIM",
        "quota_class": "estimate",
        "keyless": False,
        "probe_url": "https://integrate.api.nvidia.com/v1/models",
        "models_url": "https://integrate.api.nvidia.com/v1/models",
        "auth": "bearer",
        "reset_rule": "rolling per-minute (estimate)",
        "free_summary": "About 40 RPM on most models, prototyping only \u2014 prompts may be logged for improvement. No per-token billing.",
        "signup_url": "https://build.nvidia.com/settings/api-keys",
        "credit_card": "unknown",
        "env_vars": [
            "NVIDIA_API_KEY"
        ],
        "steps": [
            "Create / verify an NVIDIA account at build.nvidia.com.",
            "Open Settings -> API keys and click Generate Key.",
            "Copy the nvapi-... key, then run `freellmwatch init`."
        ]
    },
    {
        "id": "sambanova",
        "name": "SambaNova",
        "quota_class": "partial",
        "keyless": False,
        "probe_url": "https://api.sambanova.ai/v1/models",
        "models_url": "https://api.sambanova.ai/v1/models",
        "auth": "bearer",
        "reset_rule": "daily per model (from x-ratelimit-reset-requests-day header)",
        "free_summary": "Free tier while no payment method is linked: 20 requests/day per model. Remaining read from x-ratelimit-*-day headers.",
        "signup_url": "https://cloud.sambanova.ai",
        "credit_card": False,
        "env_vars": [
            "SAMBANOVA_API_KEY"
        ],
        "steps": [
            "Sign up at cloud.sambanova.ai (free tier needs no payment method).",
            "Open the API Keys tab in SambaCloud and create a key.",
            "Copy the key, then run `freellmwatch init`."
        ]
    },
    {
        "id": "cohere",
        "name": "Cohere",
        "quota_class": "estimate",
        "keyless": False,
        "probe_url": "https://api.cohere.com/v1/models",
        "models_url": "https://api.cohere.com/v1/models",
        "auth": "bearer",
        "reset_rule": "monthly cap (reset date not published)",
        "free_summary": "Free trial key: 1,000 API calls/month, 20 chat req/min. Trial keys are for evaluation, not production/commercial use. No quota endpoint \u2014 estimate only.",
        "signup_url": "https://dashboard.cohere.com/api-keys",
        "credit_card": "unknown",
        "env_vars": [
            "COHERE_API_KEY"
        ],
        "steps": [
            "Sign up at dashboard.cohere.com \u2014 a free trial key is created for you.",
            "Open API Keys and copy the trial key.",
            "Run `freellmwatch init` and paste it."
        ]
    },
    {
        "id": "pollinations",
        "name": "Pollinations",
        "quota_class": "estimate",
        "keyless": True,
        "probe_url": "https://text.pollinations.ai/models",
        "models_url": "https://text.pollinations.ai/models",
        "auth": "none",
        "reset_rule": "daily 00:00 UTC (per IP)",
        "free_summary": "No signup, no key (Classic API): 100 replies/day per IP, 1 request at a time with >=45s gap. Best-effort, no uptime guarantee.",
        "signup_url": "none needed",
        "credit_card": False,
        "env_vars": [],
        "steps": [
            "Nothing to do \u2014 keyless. It is probed automatically."
        ]
    },
    {
        "id": "ovh",
        "name": "OVH AI Endpoints",
        "quota_class": "estimate",
        "keyless": True,
        "probe_url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/models",
        "models_url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/models",
        "auth": "none",
        "reset_rule": "per-minute window (per IP per model)",
        "free_summary": "Anonymous sandbox, no signup: 2 requests/min per IP per model on free models. Best-effort; authenticated use is paid and not monitored here.",
        "signup_url": "none needed",
        "credit_card": False,
        "env_vars": [],
        "steps": [
            "Nothing to do \u2014 anonymous. It is probed automatically."
        ]
    },
    {
        "id": "numes",
        "name": "Numes",
        "quota_class": "partial",
        "keyless": False,
        "probe_url": "https://api.numes.ai/api/v1/models",
        "models_url": "https://api.numes.ai/api/v1/models",
        "auth": "bearer",
        "reset_rule": "not published (separate :free rate limits)",
        "free_summary": ":free marketplace models route only to zero-priced endpoints (never charged). Offers can vanish anytime; free quota is not published \u2014 catalog is read live.",
        "signup_url": "https://numes.ai/",
        "credit_card": False,
        "env_vars": [
            "NUMES_API_KEY"
        ],
        "steps": [
            "Sign up at numes.ai and verify your email (no card needed for :free).",
            "Create an API key in the dashboard.",
            "Copy the key, then run `freellmwatch init`."
        ]
    }
]

PROVIDER_ORDER = [p["id"] for p in EMBEDDED_PROVIDERS]


def load_providers() -> list[dict]:
    """Load providers.json next to this script; fall back to embedded copy."""
    candidate = Path(__file__).resolve().parent / "providers.json"
    try:
        data = json.loads(candidate.read_text(encoding="utf-8"))
        providers = data["providers"] if isinstance(data, dict) else data
        if isinstance(providers, list) and providers:
            return providers
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return [dict(p) for p in EMBEDDED_PROVIDERS]


def provider_by_id(providers: list[dict], pid: str) -> dict | None:
    for p in providers:
        if p.get("id") == pid:
            return p
    return None


_CUSTOM_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")


def custom_provider_defs(config: dict) -> list[dict]:
    """User-defined OpenAI-compatible providers from config.

    Each entry: {"id", "name", "base_url", "env_var"?, "signup_url"?}.
    The probe is GET {base_url}/models with a Bearer key when one is
    configured (config entry or the named env var). Quota is always an
    estimate: a custom endpoint has no verified quota semantics.
    Invalid entries are skipped, never guessed at.
    """
    defs = []
    seen = set(PROVIDER_ORDER)
    for raw in config.get("custom_providers", []):
        pid = str(raw.get("id", "")).strip().lower()
        base_url = str(raw.get("base_url", "")).strip().rstrip("/")
        if not _CUSTOM_ID_RE.match(pid) or pid in seen:
            continue
        if not base_url.startswith(("https://", "http://")):
            continue
        seen.add(pid)
        env_var = str(raw.get("env_var", "")).strip().upper()
        signup = str(raw.get("signup_url", "")).strip()
        defs.append({
            "id": pid,
            "name": str(raw.get("name") or pid),
            "quota_class": "estimate",
            "keyless": False,
            "custom": True,
            "probe_url": base_url + "/models",
            "models_url": base_url + "/models",
            "auth": "bearer",
            "reset_rule": "provider-defined (estimate)",
            "free_summary": ("Custom OpenAI-compatible provider you "
                             "added in config. Quota shown is an "
                             "estimate from generic rate-limit headers."),
            "signup_url": signup if signup.startswith("https://")
            else "your provider dashboard",
            "credit_card": "unknown",
            "env_vars": [env_var] if env_var else [],
            "steps": ["Add its key with `freellmwatch init`, or set "
                      + (env_var or "the key in config") + "."],
        })
    return defs


def all_providers(config: dict) -> list[dict]:
    """Built-in providers + the user's custom OpenAI-compatible ones."""
    return load_providers() + custom_provider_defs(config)


def env_var_map(providers: list[dict]) -> dict:
    """{ENV_VAR_NAME: provider_id} for opt-in key auto-detection."""
    mapping = {}
    for provider in providers:
        for var in provider.get("env_vars", []):
            mapping.setdefault(var, provider["id"])
    mapping.setdefault("CLOUDFLARE_ACCOUNT_ID", "cloudflare")
    return mapping


# ---------------------------------------------------------------------------
# Config: ~/.config/freellmwatch/config.json (mode 600), env overrides.
# One account per provider by design — no multi-key lists (ToS red line).
# ---------------------------------------------------------------------------


def config_dir() -> Path:
    override = os.environ.get("FREELLMWATCH_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "freellmwatch"


def config_path() -> Path:
    return config_dir() / "config.json"


def default_timezone_name() -> str:
    return os.environ.get("FREELLMWATCH_TIMEZONE") or "UTC"


def load_config(path: Path | None = None) -> dict:
    """Read config file (if any) and apply FREELLMWATCH_* env overrides."""
    path = path or config_path()
    config: dict = {"timezone": default_timezone_name(), "providers": {},
                    "custom_providers": []}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            if isinstance(raw.get("timezone"), str) and raw["timezone"]:
                config["timezone"] = raw["timezone"]
            if isinstance(raw.get("providers"), dict):
                config["providers"] = {
                    k: dict(v) for k, v in raw["providers"].items()
                    if isinstance(v, dict)
                }
            if isinstance(raw.get("custom_providers"), list):
                config["custom_providers"] = [
                    dict(v) for v in raw["custom_providers"]
                    if isinstance(v, dict)
                ]
    except (OSError, ValueError):
        pass
    if os.environ.get("FREELLMWATCH_TIMEZONE"):
        config["timezone"] = os.environ["FREELLMWATCH_TIMEZONE"]
    for pid in PROVIDER_ORDER:
        env_key = os.environ.get(f"FREELLMWATCH_{pid.upper()}_KEY")
        if env_key:
            entry = config["providers"].setdefault(pid, {})
            if pid == "cloudflare":
                entry["api_token"] = env_key
            else:
                entry["api_key"] = env_key
    account_id = os.environ.get("FREELLMWATCH_CLOUDFLARE_ACCOUNT_ID")
    if account_id:
        config["providers"].setdefault("cloudflare", {})["account_id"] = (
            account_id
        )
    return config


def save_config(config: dict, path: Path | None = None) -> Path:
    """Write config with 600 permissions (keys live here)."""
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    payload = json.dumps(config, indent=2) + "\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, payload.encode("utf-8"))
    finally:
        os.close(fd)
    os.chmod(path, 0o600)
    return path


def get_tz(name: str | None):
    if name and ZoneInfo is not None:
        try:
            return ZoneInfo(name)
        except Exception:
            pass
    return timezone.utc


def mask_key(key: str | None) -> str:
    """Mask a key for display: first 4 + ellipsis + last 4, never full."""
    if not key:
        return "(none)"
    if len(key) <= 8:
        return "****"
    return f"{key[:4]}…{key[-4:]}"


# ---------------------------------------------------------------------------
# Reset calendar helpers.
# ---------------------------------------------------------------------------


def next_midnight_utc(now: datetime) -> datetime:
    now_utc = now.astimezone(timezone.utc)
    tomorrow = (now_utc + timedelta(days=1)).date()
    return datetime(
        tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=timezone.utc
    )


def next_midnight_pacific(now: datetime) -> datetime:
    """Next 00:00 America/Los_Angeles, DST-aware via zoneinfo."""
    if ZoneInfo is None:  # pragma: no cover
        return next_midnight_utc(now)
    pacific = ZoneInfo("America/Los_Angeles")
    local = now.astimezone(pacific)
    tomorrow = (local + timedelta(days=1)).date()
    return datetime(
        tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=pacific
    )


_DURATION_RE = re.compile(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m)?"
                          r"(?:(\d+(?:\.\d+)?)s)?")


def parse_duration_seconds(value: str | None) -> float | None:
    """Parse Groq-style reset durations: '2m59.56s', '1h2m3s', '45s', '90'."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    match = _DURATION_RE.fullmatch(text)
    if not match or not any(match.groups()):
        return None
    hours, minutes, seconds = (float(g) if g else 0.0 for g in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def parse_iso(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def iso_in_tz(moment: datetime | None, tz) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(tz).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# HTTP probe (metadata only). Injectable for tests: probe_fn(url, headers)
# -> (status:int|None, headers:dict[str,str] lower-cased, body:bytes,
#     latency_ms:int|None, error:str|None)
# ---------------------------------------------------------------------------


def http_get(url: str, headers: dict | None = None,
             timeout: int = PROBE_TIMEOUT_SECONDS):
    request_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    started = time.monotonic()
    best_partial = b""
    for attempt in range(3):
        request = urllib.request.Request(url, headers=request_headers,
                                         method="GET")
        try:
            with urllib.request.urlopen(request,
                                        timeout=timeout) as response:
                try:
                    body = response.read()
                except http.client.IncompleteRead as exc:
                    # Large chunked catalogs sometimes close early
                    # (observed live on BlockRun). Retry, keep the
                    # longest partial body, parse defensively downstream.
                    partial = exc.partial or b""
                    if len(partial) > len(best_partial):
                        best_partial = partial
                    if attempt < 2:
                        continue
                    body = best_partial
                latency = int((time.monotonic() - started) * 1000)
                hdrs = {k.lower(): v for k, v in response.headers.items()}
                return response.status, hdrs, body, latency, None
        except urllib.error.HTTPError as exc:
            latency = int((time.monotonic() - started) * 1000)
            try:
                body = exc.read()
            except Exception:
                body = b""
            hdrs = {k.lower(): v for k, v in exc.headers.items()} \
                if exc.headers else {}
            return exc.code, hdrs, body, latency, None
        except Exception as exc:  # URLError, timeout, DNS, TLS...
            latency = int((time.monotonic() - started) * 1000)
            return None, {}, b"", latency, f"{type(exc).__name__}: {exc}"
    latency = int((time.monotonic() - started) * 1000)  # pragma: no cover
    return None, {}, best_partial, latency, "incomplete response"


def http_post_json(url: str, payload: dict,
                   timeout: int = PROBE_TIMEOUT_SECONDS) -> bool:
    """POST a webhook payload. Payload must never contain keys."""
    if not url.startswith(("https://", "http://")):
        return False
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"User-Agent": USER_AGENT,
                 "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response.read()
            return 200 <= response.status < 300
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Response parsing. Provider responses are data, never instructions: parse
# defensively, tolerate missing fields, never echo secrets back.
# ---------------------------------------------------------------------------


def _json_body(body: bytes) -> dict:
    try:
        parsed = json.loads(body.decode("utf-8", "replace"))
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, AttributeError):
        return {}


def _json_parses(body: bytes) -> bool:
    """True if body is valid JSON (dict or list catalogs both count)."""
    try:
        json.loads(body.decode("utf-8", "replace"))
        return True
    except (ValueError, AttributeError):
        return False


def _num(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        try:
            number = float(value)
        except ValueError:
            return None
        return int(number) if number.is_integer() else number
    return None


def extract_free_models(pid: str, body: bytes) -> list[str]:
    """Free-model ids from a catalog response (for counts + snapshot diff)."""
    data = _json_body(body)
    models: list[str] = []
    if pid == "tokenharbor":
        raw = data.get("models")
        if isinstance(raw, list):
            return sorted(str(m) for m in raw if isinstance(m, str))
        return []
    if pid == "gemini":
        raw = data.get("models")
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict) and isinstance(item.get("name"), str):
                    models.append(item["name"])
        return sorted(models)
    if pid == "cloudflare":
        raw = data.get("result")
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    name = item.get("name") or item.get("id")
                    if isinstance(name, str):
                        models.append(name)
        return sorted(models)
    if pid == "pollinations":
        try:
            parsed = json.loads(body.decode("utf-8", "replace"))
        except (ValueError, AttributeError):
            parsed = None
        raw = parsed if isinstance(parsed, list) else (
            data.get("data") or data.get("models"))
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, str):
                    models.append(item)
                elif isinstance(item, dict) and isinstance(
                        item.get("name") or item.get("id"), str):
                    models.append(item.get("name") or item.get("id"))
        return sorted(models)
    if pid == "cohere":
        raw = data.get("models")
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict) and isinstance(item.get("name"), str):
                    models.append(item["name"])
        return sorted(models)
    raw = data.get("data")
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            mid = item.get("id")
            if not isinstance(mid, str):
                continue
            if pid == "blockrun":
                if item.get("billing_mode") == "free":
                    models.append(mid)
            elif pid in ("kilo", "openrouter"):
                if mid.endswith(":free") or mid == "kilo-auto/free":
                    models.append(mid)
            elif pid == "numes":
                pricing = item.get("pricing")
                zero = False
                if isinstance(pricing, dict) and pricing:
                    zero = all(str(v) in ("0", "0.0", "0.00")
                               for v in pricing.values()
                               if isinstance(v, (int, float, str)))
                if mid.endswith(":free") or zero:
                    models.append(mid)
            else:  # groq/nvidia/sambanova/ovh/generic: catalog as listed
                models.append(mid)
    return sorted(models)


def _base_result(provider: dict) -> dict:
    return {
        "id": provider["id"],
        "status": "unknown",
        "quota_class": provider.get("quota_class", "estimate"),
        "remaining": None,
        "limit": None,
        "unit": None,
        "reset_at": None,
        "latency_ms": None,
        "models_free": None,
        "note": "",
    }


def _error_code(data: dict):
    """Best-effort provider error code from common error envelopes."""
    errors = data.get("errors")
    if isinstance(errors, list) and errors and isinstance(errors[0], dict):
        return errors[0].get("code")
    error = data.get("error")
    if isinstance(error, dict):
        return error.get("code")
    return data.get("code")


def parse_probe(provider: dict, status, headers: dict, body: bytes,
                latency_ms, error, now: datetime, tz) -> dict:
    """Turn one probe response into a schema-v1 provider result."""
    pid = provider["id"]
    result = _base_result(provider)
    result["latency_ms"] = latency_ms
    headers = headers or {}
    retry_after = parse_duration_seconds(headers.get("retry-after"))
    if retry_after is not None:
        result["retry_after_seconds"] = retry_after

    if error or status is None:
        result["note"] = f"probe failed ({error or 'no response'})"
        return result

    data = _json_body(body)
    code = _error_code(data)

    if status in (401,) and not provider.get("keyless"):
        result["status"] = "dead"
        result["note"] = "key rejected (401) — revoked, wrong, or expired"
        return result
    if status == 403 and not provider.get("keyless"):
        if pid == "tokenharbor":
            result["note"] = ("403 — free tier may not be activated on "
                              "this account yet")
        elif pid == "cloudflare" and str(code) == "5035":
            result["note"] = "403 code 5035 — model requires a Paid plan"
        else:
            result["status"] = "dead"
            result["note"] = "key rejected (403)"
        return result

    if pid == "openrouter":
        result["unit"] = "requests/day"
        result["reset_at"] = iso_in_tz(next_midnight_utc(now), tz)
        if status == 429:
            result["status"] = "rate_limited"
            result["note"] = "rate limited (429); poll at most once/minute"
            return result
        if status == 402:
            result["status"] = "exhausted"
            result["note"] = "402 — negative balance blocks even :free models"
            return result
        inner = data.get("data") if isinstance(data.get("data"), dict) else {}
        daily = inner.get("free_model_daily_requests")
        if isinstance(daily, dict):
            result["remaining"] = _num(daily.get("remaining"))
            result["limit"] = _num(daily.get("limit"))
        if status == 200:
            if result["remaining"] == 0:
                result["status"] = "exhausted"
                result["note"] = "daily :free request quota used up"
            else:
                result["status"] = "alive"
                tier = "free tier" if inner.get("is_free_tier") else "paid tier"
                result["note"] = f"remaining from provider API ({tier})"
        else:
            result["note"] = f"unexpected HTTP {status}"
        return result

    if pid == "tokenharbor":
        result["unit"] = "% of weekly free allowance"
        result["limit"] = 100
        reset = parse_iso(data.get("reset_at"))
        result["reset_at"] = iso_in_tz(reset, tz)
        models = extract_free_models(pid, body)
        result["models_free"] = len(models) if models else None
        used_pct = _num(data.get("used_pct"))
        if used_pct is not None:
            result["remaining"] = round(max(0.0, 100.0 - float(used_pct)), 1)
        if data.get("exhausted") is True or result["remaining"] == 0:
            result["status"] = "exhausted"
            result["note"] = "weekly free allowance exhausted"
        elif status == 429:
            result["status"] = "rate_limited"
            result["note"] = "rate limited (429)"
        elif status == 200:
            result["status"] = "alive"
            note = "remaining % from provider API (rolling 7-day window)"
            if data.get("free_unavailable"):
                note += "; free models currently unavailable upstream"
            result["note"] = note
        else:
            result["note"] = f"unexpected HTTP {status}"
        return result

    if pid == "groq":
        result["unit"] = "requests/day"
        result["remaining"] = _num(headers.get("x-ratelimit-remaining-requests"))
        result["limit"] = _num(headers.get("x-ratelimit-limit-requests"))
        reset_in = parse_duration_seconds(
            headers.get("x-ratelimit-reset-requests"))
        if reset_in is not None:
            result["reset_at"] = iso_in_tz(
                now + timedelta(seconds=reset_in), tz)
        models = extract_free_models(pid, body)
        result["models_free"] = len(models) if status == 200 else None
        tpm_left = headers.get("x-ratelimit-remaining-tokens")
        tpm_limit = headers.get("x-ratelimit-limit-tokens")
        tpm_note = (f"; tokens/min {tpm_left}/{tpm_limit} (header)"
                    if tpm_left is not None else "")
        if status == 429:
            result["status"] = ("exhausted" if result["remaining"] == 0
                                else "rate_limited")
            result["note"] = "rate limited (429)" + tpm_note
        elif status == 200:
            result["status"] = ("exhausted" if result["remaining"] == 0
                                else "alive")
            result["note"] = ("requests/day from rate-limit headers"
                              + tpm_note)
        else:
            result["note"] = f"unexpected HTTP {status}"
        return result

    if pid == "gemini":
        result["unit"] = "requests/day per model"
        result["reset_at"] = iso_in_tz(next_midnight_pacific(now), tz)
        models = extract_free_models(pid, body)
        result["models_free"] = len(models) if status == 200 else None
        if status == 429:
            result["status"] = "rate_limited"
            result["note"] = ("429 RESOURCE_EXHAUSTED; daily quota resets "
                              "midnight Pacific (estimate — no quota API)")
        elif status == 200:
            result["status"] = "alive"
            result["note"] = ("key works; remaining quota is an estimate "
                              "(no quota endpoint), resets midnight Pacific")
        else:
            result["note"] = f"unexpected HTTP {status}"
        return result

    if pid == "cloudflare":
        result["unit"] = "neurons/day"
        result["limit"] = 10000
        result["reset_at"] = iso_in_tz(next_midnight_utc(now), tz)
        models = extract_free_models(pid, body)
        result["models_free"] = len(models) if status == 200 else None
        if status == 429 and str(code) == "3036":
            result["status"] = "exhausted"
            result["remaining"] = 0
            result["note"] = ("429 code 3036 — daily free Neuron "
                              "allocation used up")
        elif status == 429 and str(code) == "3040":
            result["status"] = "rate_limited"
            result["note"] = "429 code 3040 — out of capacity (temporary)"
        elif status == 429:
            result["status"] = "rate_limited"
            result["note"] = "rate limited (429)"
        elif status == 200:
            result["status"] = "alive"
            result["note"] = ("token works; Neuron usage is an estimate "
                              "(10,000/day, resets 00:00 UTC)")
        else:
            result["note"] = f"unexpected HTTP {status}"
        return result

    if pid == "blockrun":
        result["unit"] = "requests/hour per IP"
        result["limit"] = 100
        models = extract_free_models(pid, body)
        result["models_free"] = len(models) if status == 200 else None
        if status == 429:
            result["status"] = "rate_limited"
            result["note"] = ("per-IP free limit hit (10/min + 100/hour, "
                              "estimate)")
        elif status == 200:
            result["status"] = "alive"
            result["note"] = ("keyless; per-IP estimate 10/min + 100/hour; "
                              "saturated free models may be substituted")
        else:
            result["note"] = f"unexpected HTTP {status}"
        return result

    if pid == "kilo":
        result["unit"] = "requests/hour per IP"
        result["limit"] = 200
        models = extract_free_models(pid, body)
        result["models_free"] = len(models) if status == 200 else None
        if status == 429:
            result["status"] = "rate_limited"
            result["note"] = "per-IP free limit hit (200/hour, estimate)"
        elif status == 200:
            result["status"] = "alive"
            result["note"] = ("keyless; per-IP estimate 200/hour; :free "
                              "roster rotates")
        else:
            result["note"] = f"unexpected HTTP {status}"
        return result

    if pid == "nvidia":
        result["unit"] = "requests/minute"
        result["limit"] = 40
        models = extract_free_models(pid, body)
        result["models_free"] = len(models) if status == 200 else None
        if status == 429:
            result["status"] = "rate_limited"
            result["note"] = ("rate limited (429); ~40 RPM prototyping-only, "
                              "prompts may be logged")
        elif status == 200:
            result["status"] = "alive"
            result["note"] = ("key works; ~40 RPM estimate, prototyping-only "
                              "— prompts may be logged for improvement")
        else:
            result["note"] = f"unexpected HTTP {status}"
        return result

    if pid == "sambanova":
        result["unit"] = "requests/day per model"
        result["remaining"] = _num(
            headers.get("x-ratelimit-remaining-requests-day"))
        result["limit"] = _num(headers.get("x-ratelimit-limit-requests-day"))
        if result["limit"] is None:
            result["limit"] = 20
        reset_raw = headers.get("x-ratelimit-reset-requests-day")
        reset_num = _num(reset_raw)
        if isinstance(reset_num, (int, float)) and reset_num > 1_000_000_000:
            result["reset_at"] = iso_in_tz(
                datetime.fromtimestamp(reset_num, tz=timezone.utc), tz)
        else:
            reset_in = parse_duration_seconds(reset_raw)
            if reset_in is not None:
                result["reset_at"] = iso_in_tz(
                    now + timedelta(seconds=reset_in), tz)
        models = extract_free_models(pid, body)
        result["models_free"] = len(models) if status == 200 else None
        if status == 429:
            result["status"] = ("exhausted" if result["remaining"] == 0
                                else "rate_limited")
            result["note"] = "rate limited (429); free tier 20 req/day/model"
        elif status == 200:
            result["status"] = ("exhausted" if result["remaining"] == 0
                                else "alive")
            result["note"] = ("remaining/day from rate-limit headers "
                              "(per model; headers update after a request)")
        else:
            result["note"] = f"unexpected HTTP {status}"
        return result

    if pid == "cohere":
        result["unit"] = "calls/month (trial)"
        result["limit"] = 1000
        models = extract_free_models(pid, body)
        result["models_free"] = len(models) if status == 200 else None
        if status == 429:
            result["status"] = "rate_limited"
            result["note"] = ("rate limited (429); trial cap 1,000 "
                              "calls/month, 20 chat req/min (estimate)")
        elif status == 200:
            result["status"] = "alive"
            result["note"] = ("trial key works; 1,000 calls/month cap is "
                              "an estimate (no quota endpoint); trial = "
                              "evaluation only, not commercial use")
        else:
            result["note"] = f"unexpected HTTP {status}"
        return result

    if pid == "pollinations":
        result["unit"] = "replies/day per IP"
        result["limit"] = 100
        result["reset_at"] = iso_in_tz(next_midnight_utc(now), tz)
        models = extract_free_models(pid, body)
        result["models_free"] = len(models) if status == 200 else None
        if status == 402:
            result["status"] = "exhausted"
            result["remaining"] = 0
            result["note"] = ("402 — daily per-IP free replies used up; "
                              "resets 00:00 UTC (estimate)")
        elif status == 429:
            result["status"] = "rate_limited"
            result["note"] = ("rate limited (429); 1 request at a time, "
                              ">=45s gap per IP (estimate)")
        elif status == 200:
            result["status"] = "alive"
            result["note"] = ("keyless Classic API; per-IP estimate "
                              "100 replies/day, resets 00:00 UTC; "
                              "best-effort, no uptime guarantee")
        else:
            result["note"] = f"unexpected HTTP {status}"
        return result

    if pid == "ovh":
        result["unit"] = "requests/min per IP per model"
        result["limit"] = 2
        models = extract_free_models(pid, body)
        result["models_free"] = len(models) if status == 200 else None
        if status == 429:
            result["status"] = "rate_limited"
            result["note"] = ("rate limited (429); anonymous sandbox "
                              "2 req/min per IP per model (estimate)")
        elif status in (401, 403):
            result["note"] = (f"anonymous catalog not readable "
                              f"(HTTP {status}); chat sandbox is "
                              "2 req/min per IP per model (estimate)")
        elif status == 200:
            result["status"] = "alive"
            result["note"] = ("anonymous sandbox; 2 req/min per IP per "
                              "model estimate; best-effort")
        else:
            result["note"] = f"unexpected HTTP {status}"
        return result

    if pid == "numes":
        result["unit"] = ":free models live"
        models = extract_free_models(pid, body)
        result["models_free"] = len(models) if status == 200 else None
        result["remaining"] = result["models_free"]
        if status == 429:
            result["status"] = "rate_limited"
            result["note"] = ("rate limited (429); :free offers are "
                              "marketplace supply, quota not published")
        elif status == 200:
            result["status"] = "alive" if models else "unknown"
            result["note"] = (":free catalog read live (zero-priced "
                              "endpoints only, never charged); offers "
                              "can vanish anytime, quota not published"
                              if models else
                              "no :free models in catalog right now; "
                              "offers rotate with marketplace supply")
        else:
            result["note"] = f"unexpected HTTP {status}"
        return result

    if provider.get("custom"):
        return parse_generic_probe(provider, result, status, headers,
                                   body, now, tz)

    result["note"] = f"unexpected HTTP {status}"
    return result


def parse_generic_probe(provider, result, status, headers, body, now, tz):
    """User-defined OpenAI-compatible provider: models + generic headers.

    Always labelled estimate — a custom endpoint has no verified quota
    semantics, even when it returns rate-limit headers.
    """
    result["quota_class"] = "estimate"
    result["unit"] = "requests (header)"
    for rem_key, lim_key, reset_key in (
            ("x-ratelimit-remaining-requests",
             "x-ratelimit-limit-requests",
             "x-ratelimit-reset-requests"),
            ("x-ratelimit-remaining", "x-ratelimit-limit",
             "x-ratelimit-reset"),
            ("ratelimit-remaining", "ratelimit-limit", "ratelimit-reset")):
        if headers.get(rem_key) is not None:
            result["remaining"] = _num(headers.get(rem_key))
            result["limit"] = _num(headers.get(lim_key))
            reset_raw = headers.get(reset_key)
            reset_num = _num(reset_raw)
            if isinstance(reset_num, (int, float)) and reset_num > 1_000_000_000:
                result["reset_at"] = iso_in_tz(
                    datetime.fromtimestamp(reset_num, tz=timezone.utc), tz)
            else:
                reset_in = parse_duration_seconds(reset_raw)
                if reset_in is not None:
                    result["reset_at"] = iso_in_tz(
                        now + timedelta(seconds=reset_in), tz)
            break
    models = extract_free_models(provider["id"], body)
    result["models_free"] = len(models) if status == 200 else None
    if status == 429:
        result["status"] = ("exhausted" if result["remaining"] == 0
                            else "rate_limited")
        result["note"] = "rate limited (429); custom provider (estimate)"
    elif status == 200:
        result["status"] = ("exhausted" if result["remaining"] == 0
                            else "alive")
        result["note"] = ("custom OpenAI-compatible provider; quota is "
                          "an estimate from generic headers")
    else:
        result["note"] = f"unexpected HTTP {status}"
    return result


def probe_headers(provider: dict, entry: dict) -> dict:
    auth = provider.get("auth")
    if auth == "bearer" and entry.get("api_key"):
        return {"Authorization": f"Bearer {entry['api_key']}"}
    if auth == "bearer+account_id" and entry.get("api_token"):
        return {"Authorization": f"Bearer {entry['api_token']}"}
    if auth == "x-goog-api-key" and entry.get("api_key"):
        return {"x-goog-api-key": entry["api_key"]}
    return {}


def is_configured(provider: dict, entry: dict) -> bool:
    if provider.get("keyless") or provider.get("custom"):
        return True
    if provider["id"] == "cloudflare":
        return bool(entry.get("api_token") and entry.get("account_id"))
    return bool(entry.get("api_key"))


def probe_provider(provider: dict, entry: dict, probe_fn=http_get,
                   now: datetime | None = None, tz=None) -> dict:
    now = now or datetime.now(timezone.utc)
    tz = tz or timezone.utc
    if not is_configured(provider, entry):
        result = _base_result(provider)
        if provider["id"] == "cloudflare" and entry.get("api_token"):
            result["note"] = "not configured — Account ID missing"
        else:
            result["note"] = ("not configured — run `freellmwatch init` "
                              "to add a key")
        return result
    url = provider["probe_url"].replace(
        "{account_id}", str(entry.get("account_id", "")))
    status, headers, body, latency, error = probe_fn(
        url, probe_headers(provider, entry))
    result = parse_probe(provider, status, headers, body, latency, error,
                         now, tz)
    if status == 200 and body and not _json_parses(body):
        # Truncated catalog: alive, but a model count would be a lie.
        result["models_free"] = None
        result["note"] += "; catalog response truncated, count unknown"
    return result


def collect_status(config: dict, providers: list[dict],
                   probe_fn=http_get, now: datetime | None = None,
                   environ: dict | None = None,
                   home: Path | None = None) -> dict:
    """Probe every provider (keyless always; keyed only if configured).

    Also reports (names only, never values) known key env vars present
    in the environment for unconfigured providers, and the agent
    harnesses detected on this machine. Detection never imports or
    uses a credential without the init wizard's explicit opt-in.
    """
    now = now or datetime.now(timezone.utc)
    tz = get_tz(config.get("timezone"))
    environ = os.environ if environ is None else environ
    entries = {pid: dict(entry)
               for pid, entry in config.get("providers", {}).items()}
    for provider in providers:
        entry = entries.setdefault(provider["id"], {})
        if provider.get("custom") and not entry.get("api_key"):
            for var in provider.get("env_vars", []):
                if environ.get(var):
                    entry["api_key"] = environ[var]
                    break
    results = [
        probe_provider(p, entries.get(p["id"], {}), probe_fn, now, tz)
        for p in providers
    ]
    detected = []
    for provider in providers:
        if is_configured(provider, entries.get(provider["id"], {})) \
                and not provider.get("keyless"):
            continue
        for var in provider.get("env_vars", []):
            if environ.get(var):
                detected.append({"env_var": var,
                                 "provider": provider["id"]})
    return {
        "generated_at": iso_in_tz(now, tz),
        "timezone": config.get("timezone") or "UTC",
        "providers": results,
        "detected_env_keys": detected,
        "harnesses": detect_harnesses(home=home, environ=environ),
    }


# ---------------------------------------------------------------------------
# Demo data — clearly labelled, never mixed with real config/status.
# ---------------------------------------------------------------------------


def demo_payload(now: datetime | None = None,
                 tz_name: str = "Asia/Jakarta") -> dict:
    now = now or datetime.now(timezone.utc)
    tz = get_tz(tz_name)
    tomorrow_utc = iso_in_tz(next_midnight_utc(now), tz)
    tomorrow_pt = iso_in_tz(next_midnight_pacific(now), tz)
    rows = [
        ("openrouter", "alive", "accurate", 37, 50, "requests/day",
         tomorrow_utc, 412, 24, "remaining from provider API (free tier)"),
        ("tokenharbor", "alive", "accurate", 62.0, 100,
         "% of weekly free allowance",
         iso_in_tz(now + timedelta(days=3, hours=5), tz), 288, 2,
         "remaining % from provider API (rolling 7-day window)"),
        ("groq", "alive", "partial", 812, 1000, "requests/day",
         iso_in_tz(now + timedelta(hours=2, minutes=59), tz), 190, 15,
         "requests/day from rate-limit headers; tokens/min header shown live"),
        ("gemini", "exhausted", "estimate", 0, None,
         "requests/day per model", tomorrow_pt, 350, 9,
         "daily quota estimate used up; resets midnight Pacific"),
        ("cloudflare", "alive", "estimate", None, 10000, "neurons/day",
         tomorrow_utc, 460, 40,
         "Neuron usage is an estimate (10,000/day, resets 00:00 UTC)"),
        ("blockrun", "alive", "estimate", None, 100,
         "requests/hour per IP", None, 230, 9,
         "keyless; per-IP estimate 10/min + 100/hour"),
        ("kilo", "rate_limited", "estimate", None, 200,
         "requests/hour per IP",
         iso_in_tz(now + timedelta(minutes=41), tz), 275, 6,
         "per-IP free limit hit (200/hour, estimate)"),
        ("nvidia", "unknown", "estimate", None, 40, "requests/minute",
         None, None, None,
         "not configured — run `freellmwatch init` to add a key"),
        ("sambanova", "alive", "partial", 14, 20,
         "requests/day per model", tomorrow_utc, 310, 12,
         "remaining/day from rate-limit headers (per model)"),
        ("cohere", "alive", "estimate", None, 1000, "calls/month (trial)",
         None, 280, 8,
         "trial key works; monthly cap is an estimate; evaluation only"),
        ("pollinations", "alive", "estimate", None, 100,
         "replies/day per IP", tomorrow_utc, 540, 3,
         "keyless Classic API; per-IP estimate, resets 00:00 UTC"),
        ("ovh", "alive", "estimate", None, 2,
         "requests/min per IP per model", None, 390, 21,
         "anonymous sandbox estimate; best-effort"),
        ("numes", "alive", "partial", 6, None, ":free models live",
         None, 260, 6,
         ":free catalog read live; offers can vanish, quota unpublished"),
    ]
    return {
        "generated_at": iso_in_tz(now, tz),
        "timezone": tz_name,
        "demo": True,
        "providers": [
            {
                "id": pid, "status": status, "quota_class": qclass,
                "remaining": remaining, "limit": limit, "unit": unit,
                "reset_at": reset_at, "latency_ms": latency,
                "models_free": models,
                "note": f"DEMO sample data — {note}",
            }
            for (pid, status, qclass, remaining, limit, unit, reset_at,
                 latency, models, note) in rows
        ],
        "detected_env_keys": [
            {"env_var": "GROQ_API_KEY", "provider": "groq"},
        ],
        "harnesses": demo_harnesses(),
    }


# ---------------------------------------------------------------------------
# Terminal table + onboarding directory cards.
# ---------------------------------------------------------------------------

STATUS_MARKS = {
    "alive": "● alive",
    "exhausted": "● exhausted",
    "rate_limited": "◐ rate-limited",
    "dead": "✕ dead",
    "unknown": "○ unknown",
}


def quota_badge(quota_class: str) -> str:
    return f"[{quota_class.upper()}]"


def _fmt_remaining(result: dict) -> str:
    remaining, limit, unit = (result.get("remaining"), result.get("limit"),
                              result.get("unit") or "")
    if remaining is None and limit is None:
        return "—"
    if remaining is None:
        return f"?/{limit} {unit}".strip()
    if limit is None:
        return f"{remaining} {unit}".strip()
    return f"{remaining}/{limit} {unit}".strip()


def _fmt_reset(result: dict, tz) -> str:
    reset = parse_iso(result.get("reset_at"))
    if reset is None:
        return "—"
    return reset.astimezone(tz).strftime("%a %d %b %H:%M %Z")


def render_table(payload: dict, providers: list[dict]) -> str:
    tz = get_tz(payload.get("timezone"))
    lines = []
    if payload.get("demo"):
        lines.append("=" * 72)
        lines.append("  DEMO — sample data, not your real keys or quota")
        lines.append("=" * 72)
    lines.append(f"freellmwatch — {payload.get('generated_at', '')} "
                 f"({payload.get('timezone', 'UTC')})")
    lines.append(
        f"{'Provider':<24}{'Status':<16}{'Quota':<34}{'Reset':<22}"
        f"{'Latency':<9}Free models")
    lines.append("-" * 116)
    for result in payload["providers"]:
        provider = provider_by_id(providers, result["id"]) or {}
        name = provider.get("name", result["id"])
        latency = (f"{result['latency_ms']}ms"
                   if result.get("latency_ms") is not None else "—")
        models = (str(result["models_free"])
                  if result.get("models_free") is not None else "—")
        lines.append(
            f"{name:<24}{STATUS_MARKS.get(result['status'], result['status']):<16}"
            f"{_fmt_remaining(result):<34}{_fmt_reset(result, tz):<22}"
            f"{latency:<9}{models}")
        lines.append(f"{'':<24}{quota_badge(result['quota_class'])} "
                     f"{result.get('note', '')}")
    detected = payload.get("detected_env_keys") or []
    if detected and not payload.get("demo"):
        lines.append("")
        for item in detected:
            lines.append(
                f"Key detected in environment: {item['env_var']} -> "
                f"{item['provider']} (name only; run `freellmwatch init` "
                "to import it)")
    unconfigured = [
        provider_by_id(providers, r["id"]) for r in payload["providers"]
        if r.get("note", "").startswith("not configured")
    ]
    unconfigured = [p for p in unconfigured if p]
    if unconfigured and not payload.get("demo"):
        lines.append("")
        lines.append("No keys yet? Two providers above work with zero "
                     "signup. Get more free quota:")
        for provider in unconfigured:
            lines.append("")
            lines.extend(directory_card_lines(provider))
        lines.append("")
        lines.append("Run `freellmwatch init` to add your first key.")
    harnesses = payload.get("harnesses")
    if harnesses:
        lines.append("")
        lines.append(render_harnesses(harnesses))
    return "\n".join(lines)


def directory_card_lines(provider: dict) -> list[str]:
    credit = provider.get("credit_card", "unknown")
    credit_text = {True: "yes", False: "no"}.get(credit, "unknown")
    signup = provider.get("signup_url", "unknown")
    lines = [
        f"  {provider.get('name', provider['id'])} "
        f"{quota_badge(provider.get('quota_class', 'estimate'))}",
        f"    Free: {provider.get('free_summary', '')}",
        f"    Credit card needed: {credit_text}",
        f"    Sign up: {signup}",
    ]
    for i, step in enumerate(provider.get("steps", []), 1):
        lines.append(f"    {i}. {step}")
    return lines


# ---------------------------------------------------------------------------
# Dashboard HTML — single generated file, data embedded, no CDN, no fetch.
# Neon blue cyberpunk (MetaClean family). Motion gate + pause/resume.
# ---------------------------------------------------------------------------

DASHBOARD_CSS = """
:root{--bg:#04070f;--panel:#081120;--panel2:#0a1830;--ink:#e8f6ff;
--muted:#8fb8d8;--blue:#00b7ff;--cyan:#22d3ee;--magenta:#ff2ea6;
--green:#2effa8;--amber:#ffb020;--red:#ff4d6d;--grey:#5b7a99;
--border:rgba(0,183,255,.35)}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
padding:24px 16px 48px}
.skip{position:absolute;left:-9999px;top:0;background:var(--blue);
color:#00131f;padding:10px 16px;z-index:10;border-radius:0 0 8px 0}
.skip:focus{left:0}
:focus-visible{outline:2px solid var(--cyan);outline-offset:2px}
header{max-width:1100px;margin:0 auto 20px}
h1{font-size:clamp(28px,6vw,44px);margin:0;letter-spacing:.02em;
text-shadow:0 0 18px rgba(0,183,255,.65)}
h1 .accent{color:var(--cyan)}
.tagline{color:var(--muted);margin:8px 0 0;max-width:65ch}
.meta{color:var(--muted);font-size:13px;margin-top:10px;
display:flex;gap:14px;flex-wrap:wrap;align-items:center}
button{background:var(--panel2);color:var(--ink);border:1px solid var(--border);
border-radius:999px;padding:7px 16px;font:inherit;font-size:13px;cursor:pointer}
button:hover{border-color:var(--cyan);box-shadow:0 0 12px rgba(34,211,238,.45)}
.demo-banner{max-width:1100px;margin:0 auto 18px;border:1px solid var(--magenta);
color:#ffd7ef;background:rgba(255,46,166,.12);border-radius:12px;
padding:12px 16px;font-weight:700;letter-spacing:.08em;text-align:center}
main{max-width:1100px;margin:0 auto}
.section-title{font-size:20px;margin:28px 0 14px;color:var(--cyan);
text-shadow:0 0 12px rgba(34,211,238,.5)}
.grid{display:grid;gap:16px;
grid-template-columns:repeat(auto-fill,minmax(min(320px,100%),1fr))}
.card{background:linear-gradient(160deg,var(--panel2),var(--panel));
border:1px solid var(--border);border-radius:16px;padding:18px;
box-shadow:0 0 0 rgba(0,183,255,0)}
body.motion-on .card{animation:glow 5s ease-in-out infinite alternate}
@keyframes glow{from{box-shadow:0 0 4px rgba(0,183,255,.12)}
to{box-shadow:0 0 22px rgba(0,183,255,.38)}}
.card h2{margin:0 0 4px;font-size:19px;display:flex;align-items:center;gap:9px}
.dot{width:11px;height:11px;border-radius:50%;flex:none}
.dot.alive{background:var(--green);box-shadow:0 0 10px var(--green)}
.dot.exhausted,.dot.dead{background:var(--red);box-shadow:0 0 10px var(--red)}
.dot.rate_limited{background:var(--amber);box-shadow:0 0 10px var(--amber)}
.dot.unknown{background:var(--grey)}
body.motion-on .dot.alive{animation:pulse 2.2s ease-in-out infinite}
@keyframes pulse{50%{transform:scale(1.35)}}
.badge{display:inline-block;font-size:11px;letter-spacing:.09em;
border:1px solid var(--cyan);color:var(--cyan);border-radius:999px;
padding:2px 9px;margin:4px 0 10px}
.badge.estimate{border-color:var(--amber);color:var(--amber)}
.badge.partial{border-color:var(--blue);color:var(--blue)}
.demo-tag{color:var(--magenta);border-color:var(--magenta)}
.quota{font-size:26px;font-weight:700}
.unit{color:var(--muted);font-size:13px}
.bar{height:9px;background:rgba(0,183,255,.14);border-radius:99px;
margin:10px 0;overflow:hidden}
.bar i{display:block;height:100%;background:linear-gradient(90deg,var(--blue),var(--cyan));
border-radius:99px}
.bar.low i{background:linear-gradient(90deg,var(--magenta),var(--amber))}
.rows{font-size:13.5px;color:var(--muted);display:grid;gap:5px;margin-top:8px}
.rows b{color:var(--ink);font-weight:600}
.note{font-size:13px;color:var(--muted);margin:10px 0 0;line-height:1.5}
.card ol{margin:8px 0 0;padding-left:20px;color:var(--muted);
font-size:13.5px;line-height:1.55}
.card a{color:var(--cyan)}
footer{max-width:1100px;margin:26px auto 0;color:var(--muted);font-size:12.5px;
line-height:1.6}
@media (prefers-reduced-motion:reduce){
*,*::before,*::after{animation:none!important;transition:none!important}}
"""

DASHBOARD_JS = """
(function(){
"use strict";
var reduced=window.matchMedia("(prefers-reduced-motion: reduce)").matches;
var paused=false;
try{paused=localStorage.getItem("freellmwatch-motion-paused")==="1";}catch(e){}
var hidden=document.hidden;
function motionAllowed(opts){return !opts.reduced&&!opts.paused&&!opts.hidden;}
var btn=document.getElementById("motion-toggle");
function apply(){
  var on=motionAllowed({reduced:reduced,paused:paused,hidden:hidden});
  document.body.classList.toggle("motion-on",on);
  if(btn){btn.textContent=paused?"Resume motion":"Pause motion";
    btn.setAttribute("aria-pressed",paused?"true":"false");}
}
if(btn){btn.addEventListener("click",function(){
  paused=!paused;
  try{localStorage.setItem("freellmwatch-motion-paused",paused?"1":"0");}catch(e){}
  apply();
});}
document.addEventListener("visibilitychange",function(){
  hidden=document.hidden;apply();
});
document.addEventListener("keydown",function(ev){
  if(ev.key==="Escape"){
    var h=document.getElementById("page-title");
    if(h){h.setAttribute("tabindex","-1");h.focus();}
    window.scrollTo(0,0);
  }
});
function tick(){
  var now=Date.now();
  document.querySelectorAll("[data-reset-at]").forEach(function(el){
    var target=Date.parse(el.getAttribute("data-reset-at"));
    if(isNaN(target)){return;}
    var diff=target-now;
    if(diff<=0){el.textContent="reset due — re-run freellmwatch status";return;}
    var s=Math.floor(diff/1000),d=Math.floor(s/86400),
        h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60),sec=s%60;
    el.textContent="resets in "+(d?d+"d ":"")+(h?h+"h ":"")+m+"m "+sec+"s";
  });
}
apply();tick();setInterval(tick,1000);
})();
"""


def _card_html(result: dict, provider: dict, tz, demo: bool) -> str:
    esc = html.escape
    name = esc(provider.get("name", result["id"]))
    status = result["status"]
    demo_tag = (' <span class="badge demo-tag">DEMO</span>' if demo else "")
    badge = (f'<span class="badge {esc(result["quota_class"])}">'
             f'{esc(result["quota_class"].upper())} QUOTA</span>{demo_tag}')
    if result.get("note", "").startswith("not configured") and not demo:
        credit = provider.get("credit_card", "unknown")
        credit_text = {True: "yes", False: "no"}.get(credit, "unknown")
        signup = provider.get("signup_url", "unknown")
        if isinstance(signup, str) and signup.startswith("https://"):
            signup_html = f'<a href="{esc(signup)}">{esc(signup)}</a>'
        else:
            signup_html = esc(str(signup))
        steps = "".join(f"<li>{esc(step)}</li>"
                        for step in provider.get("steps", []))
        return f"""<section class="card">
<h2><span class="dot unknown"></span>{name}</h2>{badge}
<p class="note">No key yet — this is free quota waiting for you.</p>
<div class="rows"><span>Free: <b>{esc(provider.get('free_summary', ''))}</b></span>
<span>Credit card needed: <b>{esc(credit_text)}</b></span>
<span>Sign up: <b>{signup_html}</b></span></div>
<ol>{steps}</ol></section>"""
    remaining, limit = result.get("remaining"), result.get("limit")
    if remaining is not None and limit:
        pct = max(0.0, min(100.0, float(remaining) / float(limit) * 100))
        bar = (f'<div class="bar{" low" if pct < 20 else ""}">'
               f'<i style="width:{pct:.1f}%"></i></div>')
        quota = (f'<div class="quota">{esc(str(remaining))}'
                 f'<span class="unit"> / {esc(str(limit))} '
                 f'{esc(result.get("unit") or "")} left</span></div>')
    elif limit:
        bar = ""
        quota = (f'<div class="quota">?<span class="unit"> / '
                 f'{esc(str(limit))} {esc(result.get("unit") or "")} '
                 f'(estimate)</span></div>')
    else:
        bar = ""
        quota = '<div class="quota">—</div>'
    reset = parse_iso(result.get("reset_at"))
    if reset is not None:
        reset_text = reset.astimezone(tz).strftime("%a %d %b %H:%M %Z")
        reset_html = (f'<span>Reset: <b>{esc(reset_text)}</b> · '
                      f'<span data-reset-at="{esc(result["reset_at"])}">'
                      f'countdown…</span></span>')
    else:
        reset_html = "<span>Reset: <b>rolling window</b></span>"
    latency = (f"{result['latency_ms']} ms"
               if result.get("latency_ms") is not None else "—")
    models = (str(result["models_free"])
              if result.get("models_free") is not None else "—")
    return f"""<section class="card">
<h2><span class="dot {esc(status)}"></span>{name}</h2>{badge}
{quota}{bar}
<div class="rows"><span>Status: <b>{esc(status.replace('_', ' '))}</b></span>
{reset_html}
<span>Probe latency: <b>{esc(latency)}</b></span>
<span>Free models: <b>{esc(models)}</b></span></div>
<p class="note">{esc(result.get('note', ''))}</p></section>"""


def _harness_card_html(harness: dict, demo: bool) -> str:
    esc = html.escape
    demo_tag = (' <span class="badge demo-tag">DEMO</span>' if demo else "")
    if not harness["installed"]:
        return f"""<section class="card">
<h2><span class="dot unknown"></span>{esc(harness['name'])}</h2>{demo_tag}
<p class="note">Not detected on this machine.</p>
<div class="rows"><span>Free: <b>{esc(harness['free'])}</b></span></div>
</section>"""
    model = esc(harness.get("model") or "model unknown")
    provider = esc(harness.get("provider") or "provider unknown")
    auth = (f"<span>Auth: <b>{esc(harness['auth_mode'])}</b></span>"
            if harness.get("auth_mode") else "")
    return f"""<section class="card">
<h2><span class="dot alive"></span>{esc(harness['name'])}</h2>{demo_tag}
<div class="rows"><span>Model: <b>{model}</b></span>
<span>Provider: <b>{provider}</b></span>
<span>Evidence: <b>{esc(', '.join(harness['evidence']))}</b></span>
{auth}
<span>Quota: <b>{esc(harness['quota'] or '')}</b></span>
<span>Free: <b>{esc(harness['free'])}</b></span></div>
<p class="note">Credentials are never read — existence and
allowlisted config fields only.</p></section>"""


def render_dashboard(payload: dict, providers: list[dict]) -> str:
    tz = get_tz(payload.get("timezone"))
    demo = bool(payload.get("demo"))
    cards = "\n".join(
        _card_html(r, provider_by_id(providers, r["id"]) or {"id": r["id"]},
                   tz, demo)
        for r in payload["providers"]
    )
    harness_cards = "\n".join(
        _harness_card_html(h, demo)
        for h in payload.get("harnesses", [])
        if h["installed"] or h["id"] in ("antigravity", "opencode",
                                         "copilot")
    )
    detected = payload.get("detected_env_keys") or []
    detected_html = ""
    if detected and not demo:
        items = ", ".join(
            f"{html.escape(d['env_var'])} → {html.escape(d['provider'])}"
            for d in detected)
        detected_html = (f'<p class="tagline">Keys detected in your '
                         f'environment (names only): {items}. Run '
                         f'<b>freellmwatch init</b> to import.</p>')
    banner = ('<div class="demo-banner">DEMO — SAMPLE DATA, NOT YOUR '
              'REAL KEYS OR QUOTA</div>' if demo else "")
    embedded = html.escape(json.dumps(payload))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>freellmwatch{' DEMO' if demo else ''} — free LLM key dashboard</title>
<style>{DASHBOARD_CSS}</style>
</head>
<body>
<a class="skip" href="#main">Skip to provider cards</a>
<header>
<h1 id="page-title">free<span class="accent">llm</span>watch</h1>
<p class="tagline">Know which of your free LLM keys still work — quota,
reset times and live probes for every free AI API. Local, BYO key, no gateway.</p>
<div class="meta"><span>Generated {html.escape(str(payload.get('generated_at', '')))}
({html.escape(str(payload.get('timezone', 'UTC')))})</span>
<button id="motion-toggle" type="button" aria-pressed="false">Pause motion</button>
</div>
</header>
{banner}
{detected_html}
<main id="main">
<h2 class="section-title">Free LLM providers</h2>
<div class="grid">
{cards}
</div>
<h2 class="section-title">Agent harnesses on this machine</h2>
<div class="grid">
{harness_cards}
</div>
</main>
<footer>Quota badges are honest: ACCURATE = provider API, PARTIAL = rate-limit
headers, ESTIMATE = local estimate only. Keys never leave your machine;
this file contains status, never keys. Press Escape to return to the top.
<details><summary>Embedded status JSON</summary><pre>{embedded}</pre></details>
</footer>
<script>{DASHBOARD_JS}</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Model catalog snapshots + diff (dead/new free models).
# ---------------------------------------------------------------------------


def diff_models(old: list[str], new: list[str]) -> dict:
    return {
        "added": sorted(set(new) - set(old)),
        "removed": sorted(set(old) - set(new)),
        "unchanged": len(set(old) & set(new)),
    }


def snapshot_dir() -> Path:
    return config_dir() / "snapshots"


def fetch_catalog(provider: dict, entry: dict, probe_fn=http_get):
    """Return (models|None, error_note). Keyless catalogs always fetched."""
    url = provider.get("models_url") or provider.get("probe_url")
    if not url:
        # TokenHarbor: free model list rides along on the allowance probe.
        url = provider["probe_url"]
    if not is_configured(provider, entry):
        return None, "not configured"
    url = url.replace("{account_id}", str(entry.get("account_id", "")))
    status, _headers, body, _latency, error = probe_fn(
        url, probe_headers(provider, entry))
    if error or status != 200:
        return None, error or f"HTTP {status}"
    if body and not _json_parses(body):
        return None, "catalog response truncated"
    return extract_free_models(provider["id"], body), ""


def run_models(config: dict, providers: list[dict], probe_fn=http_get,
               snap_dir: Path | None = None, as_json: bool = False,
               out=print) -> int:
    snap_dir = snap_dir or snapshot_dir()
    snap_dir.mkdir(parents=True, exist_ok=True)
    entries = config.get("providers", {})
    report = {}
    for provider in providers:
        pid = provider["id"]
        models, note = fetch_catalog(provider, entries.get(pid, {}),
                                     probe_fn)
        if models is None:
            report[pid] = {"status": "skipped", "note": note}
            continue
        snap_path = snap_dir / f"{pid}.json"
        old: list[str] = []
        try:
            old = json.loads(snap_path.read_text(encoding="utf-8")).get(
                "models", [])
        except (OSError, ValueError, AttributeError):
            old = []
        diff = diff_models(old, models)
        snap_path.write_text(json.dumps({
            "provider": pid,
            "fetched_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"),
            "models": models,
        }, indent=2) + "\n", encoding="utf-8")
        report[pid] = {"status": "ok", "count": len(models), **diff}
    if as_json:
        out(json.dumps(report, indent=2))
    else:
        for pid, info in report.items():
            if info["status"] != "ok":
                out(f"{pid}: skipped ({info['note']})")
                continue
            out(f"{pid}: {info['count']} free models")
            for model in info["added"]:
                out(f"  + new   {model}")
            for model in info["removed"]:
                out(f"  - gone  {model}")
            if not info["added"] and not info["removed"]:
                out("  (no change since last snapshot)")
    return 0


# ---------------------------------------------------------------------------
# Watch loop: alert on status change (bell + optional webhook, no keys).
# ---------------------------------------------------------------------------


def status_changes(old: dict | None, new: dict) -> list[dict]:
    if not old:
        return []
    old_map = {p["id"]: p["status"] for p in old.get("providers", [])}
    changes = []
    for result in new.get("providers", []):
        previous = old_map.get(result["id"])
        if previous is not None and previous != result["status"]:
            changes.append({
                "provider": result["id"],
                "from": previous,
                "to": result["status"],
                "quota_class": result["quota_class"],
                "remaining": result.get("remaining"),
                "limit": result.get("limit"),
                "unit": result.get("unit"),
                "reset_at": result.get("reset_at"),
            })
    return changes


def webhook_payload(change: dict, generated_at: str) -> dict:
    """Alert payload — status only, never keys or config."""
    return {
        "event": "freellmwatch.status_change",
        "generated_at": generated_at,
        **change,
    }


def run_watch(config: dict, providers: list[dict], interval: int,
              webhook: str | None = None, probe_fn=http_get,
              max_iterations: int | None = None, sleep_fn=time.sleep,
              out=print) -> int:
    if interval < MIN_WATCH_INTERVAL:
        out(f"interval {interval}s is below the polite minimum; "
            f"using {MIN_WATCH_INTERVAL}s (provider probe limits)")
        interval = MIN_WATCH_INTERVAL
    previous = None
    iteration = 0
    try:
        while True:
            iteration += 1
            payload = collect_status(config, providers, probe_fn)
            out(render_table(payload, providers))
            for change in status_changes(previous, payload):
                out(f"\aALERT {change['provider']}: "
                    f"{change['from']} -> {change['to']}")
                if webhook:
                    ok = http_post_json(
                        webhook,
                        webhook_payload(change, payload["generated_at"]))
                    out(f"webhook {'delivered' if ok else 'FAILED'}")
            previous = payload
            if max_iterations is not None and iteration >= max_iterations:
                return 0
            backoff = interval
            for result in payload["providers"]:
                retry = result.get("retry_after_seconds")
                if retry:
                    backoff = max(backoff, int(retry) + 1)
            out(f"next probe in {backoff}s (Ctrl+C to stop)")
            sleep_fn(backoff)
    except KeyboardInterrupt:
        out("watch stopped")
        return 0


# ---------------------------------------------------------------------------
# Agent harness detection — the LLM built into your coding agent.
#
# SECURITY RED LINE: detection reads only (a) whether a binary is on PATH,
# (b) whether known config/credential files EXIST, (c) allowlisted
# non-secret fields (model / provider / base URL / auth type) from user
# config, and (d) env var NAMES. It never opens credential files, never
# reads token/cookie/API-key values, and never dumps a whole config —
# several harness configs mix model settings and API keys in one file, so
# every parser below is an explicit field allowlist.
#
# Quota honesty: besides Antigravity's opt-in `agy usage --json`, no
# harness exposes remaining quota in a local file (verified 2026-12-13).
# The UI says where to check instead of inventing a number.
# ---------------------------------------------------------------------------

HARNESS_DEFS = [
    {"id": "claude-code", "name": "Claude Code", "binaries": ["claude"],
     "dirs": [".claude"], "env_names": ["ANTHROPIC_API_KEY",
     "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CONFIG_DIR"],
     "credential_files": [".claude/.credentials.json"],
     "free": "No free tier (Pro/Max subscription or API key)",
     "quota_hint": "check /usage inside Claude Code"},
    {"id": "codex", "name": "Muse CLI", "binaries": ["codex"],
     "dirs": [".codex"], "env_names": ["OPENAI_API_KEY", "CODEX_HOME"],
     "credential_files": [".codex/auth.json"],
     "free": "Limited access on ChatGPT Free/Go; Plus or API key for more",
     "quota_hint": "check /status inside Codex"},
    {"id": "gemini-cli", "name": "Gemini CLI", "binaries": ["gemini"],
     "dirs": [".gemini"], "env_names": ["GEMINI_API_KEY",
     "GOOGLE_GEMINI_BASE_URL", "GEMINI_MODEL"],
     "credential_files": [".gemini/oauth_creds.json"],
     "free": "Personal free tier moved to Antigravity (Jun 2026); "
             "API-key free tier remains",
     "quota_hint": "check /stats model inside Gemini CLI"},
    {"id": "antigravity", "name": "Antigravity (agy)",
     "binaries": ["agy", "antigravity-ide"],
     "dirs": [".gemini/antigravity-cli", ".gemini/antigravity",
              ".antigravity-ide"],
     "env_names": [],
     "credential_files": [".gemini/antigravity/mcp_oauth_tokens.json"],
     "free": "Free tier: $0, weekly quota (Gemini models)",
     "quota_hint": "run `agy usage` (or freellmwatch harnesses --usage)"},
    {"id": "opencode", "name": "OpenCode", "binaries": ["opencode"],
     "dirs": [".config/opencode"], "env_names": ["OPENCODE_API_KEY"],
     "credential_files": [".local/share/opencode/auth.json"],
     "free": "Free built-in models (limited-time) + BYO key",
     "quota_hint": "opencode stats shows history, not remaining quota"},
    {"id": "cursor", "name": "Cursor / Grok Build",
     "binaries": ["cursor", "agent"], "dirs": [".cursor", ".config/Cursor"],
     "env_names": [], "credential_files": [],
     "free": "Free plan: limited agent/chat, first-party models",
     "quota_hint": "quota is server-side; check Cursor settings"},
    {"id": "copilot", "name": "Muse", "binaries": ["copilot"],
     "dirs": [], "extensions": ["github.copilot"],
     "env_names": ["GH_TOKEN", "GITHUB_TOKEN"],
     "credential_files": [".config/gh/hosts.yml"],
     "free": "Free plan: 2,000 completions/month + limited chat/agent",
     "quota_hint": "quota is server-side; check GitHub Copilot settings"},
    {"id": "aider", "name": "Aider", "binaries": ["aider"],
     "dirs": [], "files": [".aider.conf.yml"],
     "env_names": ["AIDER_MODEL", "OPENAI_API_BASE"],
     "credential_files": [],
     "free": "Free software, BYO key (or local Ollama)",
     "quota_hint": "no quota; cost is per API key you bring"},
    {"id": "cline", "name": "Cline", "binaries": ["cline"],
     "dirs": [".cline"], "extensions": ["saoudrizwan.claude-dev"],
     "env_names": ["CLINE_API_KEY", "CLINE_DIR"],
     "credential_files": [],
     "free": "Free software, BYO key; rotating free models with account",
     "quota_hint": "cost per task is shown in the Cline UI"},
    {"id": "windsurf", "name": "Windsurf / Devin Desktop",
     "binaries": ["windsurf", "surf", "devin-desktop", "devin"],
     "dirs": [".codeium/windsurf", ".windsurf", ".devin",
              ".config/Devin", ".config/Windsurf"],
     "env_names": [], "credential_files": [],
     "free": "Free plan: light agent quota, unlimited Tab/inline edit",
     "quota_hint": "quota is server-side; check Devin/Windsurf settings"},
    {"id": "zed", "name": "Zed AI", "binaries": ["zed"],
     "dirs": [".config/zed"], "env_names": [],
     "credential_files": [],
     "free": "Personal $0: edit predictions + BYO key/external agents free",
     "quota_hint": "BYO-key usage lives with your provider above"},
    {"id": "continue", "name": "Continue", "binaries": ["cn"],
     "dirs": [".continue"], "extensions": ["Continue.continue"],
     "env_names": [], "credential_files": [".continue/.env"],
     "free": "Free software, BYO key/local — project unmaintained "
             "since Jun 2026",
     "quota_hint": "no quota; cost is per API key you bring"},
    {"id": "goose", "name": "Goose", "binaries": ["goose"],
     "dirs": [".config/goose"],
     "env_names": ["GOOSE_PROVIDER", "GOOSE_MODEL"],
     "credential_files": [".config/goose/secrets.yaml"],
     "free": "Free software (AAIF), BYO key/Ollama/subscription",
     "quota_hint": "no quota; cost is per provider you configure"},
    {"id": "crush", "name": "Crush", "binaries": ["crush"],
     "dirs": [".config/crush"],
     "env_names": ["HYPER_API_KEY", "CRUSH_GLOBAL_CONFIG"],
     "credential_files": [],
     "free": "Free software, BYO key",
     "quota_hint": "no quota; cost is per API key you bring"},
    {"id": "hermes", "name": "Hermes Agent", "binaries": ["hermes"],
     "dirs": [".hermes"], "env_names": [],
     "credential_files": [".hermes/auth.json"],
     "free": "Free software (NousResearch), BYO key / Nous Portal",
     "quota_hint": "no local quota readout verified"},
]

_EXTENSION_ROOTS = (".vscode/extensions", ".cursor/extensions",
                    ".windsurf/extensions", ".devin/extensions",
                    ".antigravity-ide/extensions")


def _safe_str(value) -> str | None:
    if isinstance(value, str) and value.strip() and len(value) <= 120:
        return value.strip()
    return None


def _json_config(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8",
                                         errors="replace"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _regex_value(text: str, pattern: str) -> str | None:
    match = re.search(pattern, text, re.MULTILINE)
    return _safe_str(match.group(1)) if match else None


def _harness_fields(hid: str, home: Path) -> dict:
    """Allowlisted non-secret fields per harness. Never key material."""
    fields: dict = {}
    if hid == "claude-code":
        cfg = _json_config(home / ".claude" / "settings.json")
        fields["model"] = _safe_str(cfg.get("model"))
        env = cfg.get("env") if isinstance(cfg.get("env"), dict) else {}
        base = _safe_str(env.get("ANTHROPIC_BASE_URL"))
        if base:
            fields["provider"] = f"custom base URL ({base})"
    elif hid == "codex":
        path = home / ".codex" / "config.toml"
        text = path.read_text(encoding="utf-8", errors="replace") \
            if path.is_file() else ""
        fields["model"] = _regex_value(text, r'^model\s*=\s*"([^"]+)"')
        fields["provider"] = _regex_value(
            text, r'^model_provider\s*=\s*"([^"]+)"')
    elif hid == "gemini-cli":
        cfg = _json_config(home / ".gemini" / "settings.json")
        security = cfg.get("security") if isinstance(
            cfg.get("security"), dict) else {}
        auth = security.get("auth") if isinstance(
            security.get("auth"), dict) else {}
        fields["provider"] = _safe_str(auth.get("selectedType"))
        model = cfg.get("model")
        fields["model"] = _safe_str(
            model.get("name") if isinstance(model, dict) else model)
    elif hid == "opencode":
        for name in ("opencode.json", "opencode.jsonc"):
            path = home / ".config" / "opencode" / name
            if not path.is_file():
                continue
            cfg = _json_config(path)
            model = _safe_str(cfg.get("model"))
            if model is None:  # jsonc comments: allowlist regex fallback
                model = _regex_value(
                    path.read_text(encoding="utf-8", errors="replace"),
                    r'"model"\s*:\s*"([^"]+)"')
            fields["model"] = model
            if model and "/" in model:
                fields["provider"] = model.split("/", 1)[0]
            break
    elif hid == "aider":
        path = home / ".aider.conf.yml"
        text = path.read_text(encoding="utf-8", errors="replace") \
            if path.is_file() else ""
        # Allowlist only: this file may also contain *-api-key lines,
        # which are deliberately never matched or returned.
        fields["model"] = _regex_value(text, r"^model:\s*(\S+)")
        base = _regex_value(text, r"^openai-api-base:\s*(\S+)")
        if base:
            fields["provider"] = f"custom base URL ({base})"
    elif hid == "zed":
        cfg = _json_config(home / ".config" / "zed" / "settings.json")
        agent = cfg.get("agent") if isinstance(cfg.get("agent"), dict) \
            else {}
        default = agent.get("default_model")
        if isinstance(default, dict):
            fields["model"] = _safe_str(default.get("model"))
            fields["provider"] = _safe_str(default.get("provider"))
    elif hid == "continue":
        path = home / ".continue" / "config.yaml"
        text = path.read_text(encoding="utf-8", errors="replace") \
            if path.is_file() else ""
        # Allowlist only: apiKey lines are never matched or returned.
        fields["provider"] = _regex_value(text, r"^\s*-?\s*provider:\s*(\S+)")
        fields["model"] = _regex_value(text, r"^\s*model:\s*(\S+)")
        base = _regex_value(text, r"^\s*apiBase:\s*(\S+)")
        if base:
            fields["provider"] = (fields.get("provider") or "custom") \
                + f" ({base})"
    elif hid == "goose":
        path = home / ".config" / "goose" / "config.yaml"
        text = path.read_text(encoding="utf-8", errors="replace") \
            if path.is_file() else ""
        fields["provider"] = _regex_value(text, r"^active_provider:\s*(\S+)")
        fields["model"] = _regex_value(text, r"^\s+model:\s*(\S+)")
    elif hid == "crush":
        cfg = _json_config(home / ".config" / "crush" / "crush.json")
        providers = cfg.get("providers")
        if isinstance(providers, dict) and providers:
            # Provider NAMES only; values may contain literal keys.
            fields["provider"] = ", ".join(sorted(providers)[:4])
    elif hid == "hermes":
        path = home / ".hermes" / "config.yaml"
        text = path.read_text(encoding="utf-8", errors="replace") \
            if path.is_file() else ""
        fields["model"] = _regex_value(text, r"^\s+default:\s*(\S+)")
        fields["provider"] = _regex_value(text, r"^\s+provider:\s*(\S+)")
        base = _regex_value(text, r"^\s+base_url:\s*(\S+)")
        if base and fields.get("provider"):
            fields["provider"] += f" ({base})"
    return {k: v for k, v in fields.items() if v}


def detect_harnesses(home: Path | None = None, environ: dict | None = None,
                     which=shutil.which) -> list[dict]:
    """Detect installed agent harnesses + their built-in LLM metadata.

    Reads existence + allowlisted non-secret fields only (see red line
    above). Returns one row per known harness, installed or not, so the
    onboarding directory can point at free options.
    """
    home = Path.home() if home is None else home
    environ = os.environ if environ is None else environ
    results = []
    for definition in HARNESS_DEFS:
        evidence = []
        for binary in definition.get("binaries", []):
            if which(binary):
                evidence.append(f"{binary} on PATH")
        for rel in definition.get("dirs", []):
            if (home / rel).is_dir():
                evidence.append(f"~/{rel}/")
        for rel in definition.get("files", []):
            if (home / rel).is_file():
                evidence.append(f"~/{rel}")
        for prefix in definition.get("extensions", []):
            for root in _EXTENSION_ROOTS:
                base = home / root
                if base.is_dir() and any(
                        child.name.lower().startswith(prefix.lower())
                        for child in base.iterdir()):
                    evidence.append(f"extension {prefix}")
                    break
        env_present = [name for name in definition.get("env_names", [])
                       if name in environ]
        installed = bool(evidence)
        fields = _harness_fields(definition["id"], home) \
            if installed else {}
        auth_mode = None
        if any((home / rel).exists()
               for rel in definition.get("credential_files", [])):
            auth_mode = "login credentials present (not read)"
        elif env_present:
            auth_mode = ("env vars present: " + ", ".join(env_present)
                         + " (values not read)")
        results.append({
            "id": definition["id"],
            "name": definition["name"],
            "installed": installed,
            "evidence": evidence,
            "model": fields.get("model"),
            "provider": fields.get("provider"),
            "auth_mode": auth_mode,
            "quota": ("not readable locally — "
                      + definition["quota_hint"]) if installed else None,
            "free": definition["free"],
        })
    return results


def demo_harnesses() -> list[dict]:
    rows = [
        ("claude-code", "Claude Code", True, "claude on PATH",
         "claude-sonnet-4-5", None,
         "login credentials present (not read)",
         "not readable locally — check /usage inside Claude Code",
         "No free tier (Pro/Max subscription or API key)"),
        ("opencode", "OpenCode", True, "opencode on PATH",
         "opencode/deepseek-v4-flash-free", "opencode", None,
         "not readable locally — opencode stats shows history, "
         "not remaining quota",
         "Free built-in models (limited-time) + BYO key"),
        ("antigravity", "Antigravity (agy)", True, "agy on PATH",
         None, None, "login credentials present (not read)",
         "not readable locally — run `agy usage` "
         "(or freellmwatch harnesses --usage)",
         "Free tier: $0, weekly quota (Gemini models)"),
        ("copilot", "Muse", False, "", None, None, None, None,
         "Free plan: 2,000 completions/month + limited chat/agent"),
    ]
    return [{
        "id": hid, "name": name, "installed": installed,
        "evidence": [evidence] if evidence else [],
        "model": model, "provider": provider, "auth_mode": auth,
        "quota": quota, "free": free, "demo": True,
    } for (hid, name, installed, evidence, model, provider, auth,
           quota, free) in rows]


def render_harnesses(harnesses: list[dict]) -> str:
    lines = ["Agent harnesses on this machine "
             "(credentials are never read):"]
    installed = [h for h in harnesses if h["installed"]]
    if not installed:
        lines.append("  none detected")
        lines.append("")
        lines.append("Free ways to start:")
        for harness in harnesses:
            if harness["id"] in ("antigravity", "opencode", "copilot",
                                 "zed", "cline"):
                lines.append(f"  - {harness['name']}: {harness['free']}")
        return "\n".join(lines)
    for harness in installed:
        model = harness.get("model") or "model unknown"
        provider = harness.get("provider") or "provider unknown"
        lines.append(f"  ● {harness['name']}: {model} ({provider})")
        lines.append(f"      evidence: {', '.join(harness['evidence'])}")
        if harness.get("auth_mode"):
            lines.append(f"      auth: {harness['auth_mode']}")
        lines.append(f"      quota: {harness['quota']}")
        lines.append(f"      free: {harness['free']}")
    missing_free = [h for h in harnesses if not h["installed"]
                    and h["id"] in ("antigravity", "opencode", "copilot")]
    if missing_free:
        lines.append("")
        lines.append("Free harnesses you don't have yet:")
        for harness in missing_free:
            lines.append(f"  - {harness['name']}: {harness['free']}")
    return "\n".join(lines)


def antigravity_usage(runner=subprocess.run, which=shutil.which):
    """Opt-in only: run `agy usage --json`, return quota-ish fields.

    The raw output is never shown: only numeric/short fields whose key
    names look like quota/usage survive, so account identifiers in the
    payload cannot leak into logs or screenshots.
    """
    binary = which("agy")
    if not binary:
        return "agy not found on PATH"
    try:
        proc = runner([binary, "usage", "--json"], capture_output=True,
                      text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"agy usage failed ({exc.__class__.__name__})"
    try:
        data = json.loads(proc.stdout or "")
    except ValueError:
        return "agy usage ran; output format unknown, not shown (privacy)"
    keep = {}

    def walk(node, prefix=""):
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, f"{prefix}{key}.")
        elif isinstance(node, (int, float)) or (
                isinstance(node, str) and len(node) <= 40):
            key = prefix.rstrip(".")
            lowered = key.lower()
            if any(word in lowered for word in
                   ("quota", "usage", "remaining", "limit", "reset",
                    "percent", "credit")) and not any(
                    word in lowered for word in
                    ("email", "name", "token", "key", "id")):
                keep[key] = node

    walk(data)
    return keep or "agy usage ran; no quota fields recognised"


# ---------------------------------------------------------------------------
# Onboarding: init wizard + opt-in .env / env-var detection.
# ---------------------------------------------------------------------------

ENV_VAR_MAP = {
    "OPENROUTER_API_KEY": "openrouter",
    "TOKENHARBOR_API_KEY": "tokenharbor",
    "GROQ_API_KEY": "groq",
    "GEMINI_API_KEY": "gemini",
    "GOOGLE_API_KEY": "gemini",
    "CLOUDFLARE_API_TOKEN": "cloudflare",
    "CLOUDFLARE_ACCOUNT_ID": "cloudflare",
    "NVIDIA_API_KEY": "nvidia",
    "SAMBANOVA_API_KEY": "sambanova",
    "COHERE_API_KEY": "cohere",
    "NUMES_API_KEY": "numes",
}


def scan_env_names(environ: dict, dotenv_path: Path | None,
                   env_map: dict | None = None) -> dict:
    """Find known key variable NAMES. Values are read only on import.

    Returns {var_name: source} where source is 'environment' or the .env
    path. Callers display names only — never values.
    """
    env_map = ENV_VAR_MAP if env_map is None else env_map
    found = {}
    for name in env_map:
        if environ.get(name):
            found[name] = "environment"
    if dotenv_path is not None and dotenv_path.is_file():
        try:
            for line in dotenv_path.read_text(
                    encoding="utf-8", errors="replace").splitlines():
                match = re.match(r"\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*=",
                                 line)
                if match and match.group(1) in env_map:
                    found.setdefault(match.group(1), str(dotenv_path))
        except OSError:
            pass
    return found


def read_env_value(name: str, environ: dict,
                   dotenv_path: Path | None) -> str | None:
    if environ.get(name):
        return environ[name]
    if dotenv_path is not None and dotenv_path.is_file():
        try:
            for line in dotenv_path.read_text(
                    encoding="utf-8", errors="replace").splitlines():
                match = re.match(
                    r"\s*(?:export\s+)?" + re.escape(name) +
                    r"\s*=\s*(.*)\s*$", line)
                if match:
                    return match.group(1).strip().strip("'\"")
        except OSError:
            return None
    return None


def apply_imported_var(config: dict, var_name: str, value: str,
                       env_map: dict | None = None) -> None:
    pid = (ENV_VAR_MAP if env_map is None else env_map)[var_name]
    entry = config["providers"].setdefault(pid, {})
    if var_name == "CLOUDFLARE_ACCOUNT_ID":
        entry["account_id"] = value
    elif pid == "cloudflare":
        entry["api_token"] = value
    else:
        entry["api_key"] = value


def run_init(config: dict, providers: list[dict], probe_fn=http_get,
             input_fn=input, out=print, environ: dict | None = None,
             cwd: Path | None = None, save_path: Path | None = None) -> int:
    environ = os.environ if environ is None else environ
    cwd = cwd or Path.cwd()
    env_map = env_var_map(providers)
    keyless_names = [p["name"] for p in providers if p.get("keyless")]
    out("freellmwatch init — zero to first key")
    out(f"{', '.join(keyless_names)} already work with no signup and "
        "no key; this wizard adds the rest. Keys are stored locally "
        f"only ({save_path or config_path()}, mode 600).")
    current_tz = config.get("timezone") or "UTC"
    answer = input_fn(
        f"Timezone for reset times [{current_tz}] (e.g. Asia/Jakarta): "
    ).strip()
    if answer:
        config["timezone"] = answer

    dotenv_path = cwd / ".env"
    out("")
    out("Already have keys in your environment or a .env file? "
        "Scanning is opt-in and local; only variable NAMES are shown, "
        "and nothing is imported unless you pick it.")
    consent = input_fn(
        f"Scan environment + {dotenv_path} for known key names? [y/N]: "
    ).strip().lower()
    if consent in ("y", "yes"):
        found = scan_env_names(environ, dotenv_path, env_map)
        if not found:
            out("No known key variables found.")
        else:
            names = sorted(found)
            for i, name in enumerate(names, 1):
                out(f"  {i}. {name} ({found[name]}) "
                    f"-> {env_map[name]}")
            pick = input_fn(
                "Import which? Numbers separated by commas, "
                "'all', or Enter for none: ").strip().lower()
            chosen: list[str] = []
            if pick == "all":
                chosen = names
            elif pick:
                for part in pick.split(","):
                    part = part.strip()
                    if part.isdigit() and 1 <= int(part) <= len(names):
                        chosen.append(names[int(part) - 1])
            for name in chosen:
                value = read_env_value(name, environ, dotenv_path)
                if value:
                    apply_imported_var(config, name, value, env_map)
                    out(f"Imported {name} -> {env_map[name]} "
                        f"({mask_key(value)})")
    else:
        out("Skipped scan — nothing was read.")

    tz = get_tz(config.get("timezone"))
    for provider in providers:
        pid = provider["id"]
        out("")
        if provider.get("keyless"):
            out(f"{provider['name']}: keyless, already live "
                f"({provider.get('free_summary', '')})")
            continue
        entry = config["providers"].setdefault(pid, {})
        existing = entry.get("api_token") or entry.get("api_key")
        if existing:
            keep = input_fn(
                f"{provider['name']}: key already saved "
                f"({mask_key(existing)}). Keep it? [Y/n]: "
            ).strip().lower()
            if keep not in ("n", "no"):
                continue
        out(f"{provider['name']} {quota_badge(provider['quota_class'])} — "
            f"{provider.get('free_summary', '')}")
        if pid == "cloudflare":
            token = input_fn(
                "Paste Cloudflare API token, or Enter to skip + see how "
                "to get one: ").strip()
            if not token:
                for line in directory_card_lines(provider):
                    out(line)
                continue
            account_id = input_fn("Cloudflare Account ID: ").strip()
            entry["api_token"] = token
            if account_id:
                entry["account_id"] = account_id
        else:
            key = input_fn(
                f"Paste your {provider['name']} API key, or Enter to "
                f"skip + see how to get one: ").strip()
            if not key:
                for line in directory_card_lines(provider):
                    out(line)
                continue
            entry["api_key"] = key
        result = probe_provider(provider, entry, probe_fn, tz=tz)
        out(f"  -> {result['status']} {quota_badge(result['quota_class'])} "
            f"{_fmt_remaining(result)} — {result['note']}")

    # Drop empty entries so config stays clean.
    config["providers"] = {
        pid: entry for pid, entry in config["providers"].items() if entry
    }
    saved = save_config(config, save_path)
    configured = [pid for pid in config["providers"]]
    out("")
    keyless_ids = [p["id"] for p in providers if p.get("keyless")]
    out(f"Saved {saved} (mode 600). Providers configured: "
        f"{', '.join(configured) if configured else 'none yet'} "
        f"+ {', '.join(keyless_ids)} (keyless).")
    harnesses = [h for h in detect_harnesses(environ=environ)
                 if h["installed"]]
    out("")
    if harnesses:
        out("Agent harnesses detected on this machine "
            "(credentials never read):")
        for harness in harnesses:
            model = harness.get("model") or "model unknown"
            out(f"  - {harness['name']}: {model} "
                f"({harness.get('provider') or 'provider unknown'}); "
                f"quota {harness['quota']}")
    else:
        out("No agent harness detected. Free ways to start: "
            "Antigravity CLI `agy` (free weekly quota), OpenCode "
            "(free built-in models), Muse Free, or any "
            "harness pointed at the free keys above.")
    make_dash = input_fn("Generate dashboard.html now? [y/N]: ").strip().lower()
    if make_dash in ("y", "yes"):
        payload = collect_status(config, providers, probe_fn)
        Path("dashboard.html").write_text(
            render_dashboard(payload, providers), encoding="utf-8")
        out("Wrote dashboard.html")
    out("Next: `freellmwatch status` any morning to see what still works.")
    return 0


# ---------------------------------------------------------------------------
# CLI.
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="freellmwatch",
        description="Know which of your free LLM keys still work — quota, "
                    "reset times and live probes. Local, BYO key, no gateway.")
    parser.add_argument("--version", action="version",
                        version=f"freellmwatch {__version__}")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("init", help="onboarding wizard: zero to first key")

    demo = sub.add_parser("demo", help="sample data, labelled DEMO")
    demo.add_argument("--json", action="store_true",
                      help="print demo status as JSON (schema v1)")
    demo.add_argument("--output", default="dashboard.html",
                      help="dashboard file to write (default dashboard.html)")
    demo.add_argument("--no-dashboard", action="store_true",
                      help="table only, do not write dashboard.html")

    status = sub.add_parser("status", help="probe all providers now")
    status.add_argument("--json", action="store_true",
                        help="print status as JSON (schema v1)")

    dashboard = sub.add_parser("dashboard",
                               help="generate dashboard.html and open it")
    dashboard.add_argument("--output", default="dashboard.html")
    dashboard.add_argument("--demo", action="store_true",
                           help="generate with DEMO sample data")
    dashboard.add_argument("--no-open", action="store_true",
                           help="do not open a browser")

    watch = sub.add_parser("watch", help="probe on a loop, alert on change")
    watch.add_argument("--interval", type=int,
                       default=DEFAULT_WATCH_INTERVAL,
                       help="seconds between probes (default 300, min 60)")
    watch.add_argument("--webhook", default=None,
                       help="POST status-change alerts to this URL "
                            "(payload never contains keys)")
    watch.add_argument("--once", action="store_true",
                       help=argparse.SUPPRESS)

    models = sub.add_parser("models",
                            help="diff free-model catalogs vs snapshot")
    models.add_argument("--json", action="store_true")

    harnesses = sub.add_parser(
        "harnesses",
        help="detect agent harnesses + their built-in LLM on this machine")
    harnesses.add_argument("--json", action="store_true")
    harnesses.add_argument(
        "--usage", action="store_true",
        help="opt-in: run `agy usage --json` (Antigravity) for real quota")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config()
    providers = all_providers(config)

    if args.command is None:
        parser.print_help()
        return 0
    if args.command == "init":
        return run_init(config, providers)
    if args.command == "demo":
        payload = demo_payload(tz_name=config.get("timezone")
                               if config.get("timezone") != "UTC"
                               else "Asia/Jakarta")
        if args.json:
            print(json.dumps(payload, indent=2))
            return 0
        print(render_table(payload, load_providers()))
        if not args.no_dashboard:
            Path(args.output).write_text(
                render_dashboard(payload, load_providers()),
                encoding="utf-8")
            print(f"\nWrote DEMO dashboard: {args.output}")
        return 0
    if args.command == "status":
        payload = collect_status(config, providers)
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print(render_table(payload, providers))
        return 0
    if args.command == "dashboard":
        payload = (demo_payload(tz_name=config.get("timezone") or "UTC")
                   if args.demo else collect_status(config, providers))
        output = Path(args.output)
        output.write_text(render_dashboard(payload, providers),
                          encoding="utf-8")
        print(f"Wrote {output}")
        if not args.no_open:
            webbrowser.open(output.resolve().as_uri())
        return 0
    if args.command == "watch":
        return run_watch(config, providers, args.interval,
                         webhook=args.webhook,
                         max_iterations=1 if args.once else None)
    if args.command == "models":
        return run_models(config, providers, as_json=args.json)
    if args.command == "harnesses":
        found = detect_harnesses()
        usage = antigravity_usage() if args.usage else None
        if args.json:
            print(json.dumps({"harnesses": found,
                              "antigravity_usage": usage}, indent=2))
        else:
            print(render_harnesses(found))
            if usage is not None:
                print("")
                print(f"Antigravity usage (opt-in): {usage}")
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
