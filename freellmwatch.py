#!/usr/bin/env python3
"""freellmwatch — know which of your free LLM keys still work.

Personal observability dashboard for free LLM API keys: quota, reset times
and live metadata probes for 8 free providers. Local only, BYO key, no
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

__version__ = "0.1.0"
USER_AGENT = (
    "freellmwatch/0.1.0 "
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
        "free_summary": "Models tagged :free — 20 req/min, 50 req/day "
        "(1,000/day if lifetime credits >= $10). Resets 00:00 UTC.",
        "signup_url": "https://openrouter.ai/settings/keys",
        "credit_card": False,
        "env_vars": ["OPENROUTER_API_KEY"],
        "steps": [
            "Create an account on OpenRouter's official site.",
            "Create an API key in your account settings.",
            "Run `freellmwatch init` and paste the key.",
        ],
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
        "free_summary": "Free allowance as a percentage, rolling 7-day "
        "personal window. Free tier must be activated on the account first.",
        "signup_url": "https://tokenharbor.ai/dashboard/api-keys",
        "credit_card": False,
        "env_vars": ["TOKENHARBOR_API_KEY"],
        "steps": [
            "Create an account on TokenHarbor's official site.",
            "Activate the free tier on your account (required, else 403).",
            "Create an API key, then run `freellmwatch init` and paste it.",
        ],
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
        "free_summary": "Free tier per model per organization. Exact limits "
        "change and are read live from rate-limit headers, never hardcoded.",
        "signup_url": "https://console.groq.com/keys",
        "credit_card": "unknown",
        "env_vars": ["GROQ_API_KEY"],
        "steps": [
            "Create an account on Groq's official console.",
            "Create an API key in the console.",
            "Run `freellmwatch init` and paste the key.",
        ],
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
        "free_summary": "Free RPM/TPM/RPD per project per model; daily "
        "quota resets at midnight Pacific. No quota endpoint exists, so "
        "remaining quota is an estimate.",
        "signup_url": "https://aistudio.google.com/apikey",
        "credit_card": False,
        "env_vars": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
        "steps": [
            "Create a Google AI Studio / Gemini API key on Google's "
            "official site.",
            "Run `freellmwatch init` and paste the key.",
        ],
    },
    {
        "id": "cloudflare",
        "name": "Cloudflare Workers AI",
        "quota_class": "estimate",
        "keyless": False,
        "probe_url": "https://api.cloudflare.com/client/v4/accounts/"
        "{account_id}/ai/models/search",
        "models_url": "https://api.cloudflare.com/client/v4/accounts/"
        "{account_id}/ai/models/search",
        "auth": "bearer+account_id",
        "reset_rule": "daily 00:00 UTC",
        "free_summary": "10,000 Neurons/day per account across all models, "
        "resets 00:00 UTC. Needs an API token (Workers AI Read) + Account ID.",
        "signup_url": "https://dash.cloudflare.com/sign-up",
        "credit_card": False,
        "env_vars": ["CLOUDFLARE_API_TOKEN"],
        "steps": [
            "Create a Cloudflare account on the official site.",
            "Create an API token with Workers AI Read permission and note "
            "your Account ID.",
            "Run `freellmwatch init` and paste token + Account ID.",
        ],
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
        "free_summary": "No signup, no key: 10 req/min + 100 req/hour per "
        "IP on free models. Works right now.",
        "signup_url": "none needed",
        "credit_card": False,
        "env_vars": [],
        "steps": ["Nothing to do — keyless. It is probed automatically."],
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
        "free_summary": "No signup, no key: 200 req/hour per IP on :free "
        "models. Works right now.",
        "signup_url": "none needed",
        "credit_card": False,
        "env_vars": [],
        "steps": ["Nothing to do — keyless. It is probed automatically."],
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
        "free_summary": "About 40 RPM on most models, prototyping only — "
        "prompts may be logged for improvement. No per-token billing.",
        "signup_url": "https://build.nvidia.com/settings/api-keys",
        "credit_card": "unknown",
        "env_vars": ["NVIDIA_API_KEY"],
        "steps": [
            "Create an NVIDIA developer account on the official site.",
            "Generate an nvapi- key for NIM.",
            "Run `freellmwatch init` and paste the key.",
        ],
    },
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
    config: dict = {"timezone": default_timezone_name(), "providers": {}}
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
            else:  # groq, nvidia: whole catalog is the free/prototyping set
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

    if status in (401,):
        result["status"] = "dead"
        result["note"] = "key rejected (401) — revoked, wrong, or expired"
        return result
    if status == 403:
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
    if provider.get("keyless"):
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
    if status == 200 and body and not _json_body(body):
        # Truncated catalog: alive, but a model count would be a lie.
        result["models_free"] = None
        result["note"] += "; catalog response truncated, count unknown"
    return result


def collect_status(config: dict, providers: list[dict],
                   probe_fn=http_get, now: datetime | None = None) -> dict:
    """Probe every provider (keyless always; keyed only if configured)."""
    now = now or datetime.now(timezone.utc)
    tz = get_tz(config.get("timezone"))
    entries = config.get("providers", {})
    results = [
        probe_provider(p, entries.get(p["id"], {}), probe_fn, now, tz)
        for p in providers
    ]
    return {
        "generated_at": iso_in_tz(now, tz),
        "timezone": config.get("timezone") or "UTC",
        "providers": results,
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
.grid{max-width:1100px;margin:0 auto;display:grid;gap:16px;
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


def render_dashboard(payload: dict, providers: list[dict]) -> str:
    tz = get_tz(payload.get("timezone"))
    demo = bool(payload.get("demo"))
    cards = "\n".join(
        _card_html(r, provider_by_id(providers, r["id"]) or {"id": r["id"]},
                   tz, demo)
        for r in payload["providers"]
    )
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
<main id="main" class="grid">
{cards}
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
    if body and not _json_body(body):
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
}


def scan_env_names(environ: dict, dotenv_path: Path | None) -> dict:
    """Find known key variable NAMES. Values are read only on import.

    Returns {var_name: source} where source is 'environment' or the .env
    path. Callers display names only — never values.
    """
    found = {}
    for name in ENV_VAR_MAP:
        if environ.get(name):
            found[name] = "environment"
    if dotenv_path is not None and dotenv_path.is_file():
        try:
            for line in dotenv_path.read_text(
                    encoding="utf-8", errors="replace").splitlines():
                match = re.match(r"\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*=",
                                 line)
                if match and match.group(1) in ENV_VAR_MAP:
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


def apply_imported_var(config: dict, var_name: str, value: str) -> None:
    pid = ENV_VAR_MAP[var_name]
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
    out("freellmwatch init — zero to first key")
    out("BlockRun and Kilo already work with no signup and no key; "
        "this wizard adds the rest. Keys are stored locally only "
        f"({save_path or config_path()}, mode 600).")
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
        found = scan_env_names(environ, dotenv_path)
        if not found:
            out("No known key variables found.")
        else:
            names = sorted(found)
            for i, name in enumerate(names, 1):
                out(f"  {i}. {name} ({found[name]}) "
                    f"-> {ENV_VAR_MAP[name]}")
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
                    apply_imported_var(config, name, value)
                    out(f"Imported {name} -> {ENV_VAR_MAP[name]} "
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
    out(f"Saved {saved} (mode 600). Providers configured: "
        f"{', '.join(configured) if configured else 'none yet'} "
        f"+ blockrun, kilo (keyless).")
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
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    providers = load_providers()
    config = load_config()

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
        print(render_table(payload, providers))
        if not args.no_dashboard:
            Path(args.output).write_text(
                render_dashboard(payload, providers), encoding="utf-8")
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
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
