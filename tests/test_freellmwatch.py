"""Unit tests for freellmwatch. Stdlib unittest, mocked network, no real keys."""

import http.client
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import freellmwatch as fw  # noqa: E402

NOW = datetime(2026, 12, 13, 8, 0, tzinfo=timezone.utc)
TZ = fw.get_tz("Asia/Jakarta")
PROVIDERS = fw.load_providers()


def provider(pid):
    return fw.provider_by_id(PROVIDERS, pid)


def body(obj):
    return json.dumps(obj).encode()


def parse(pid, status, headers=None, payload=None, error=None):
    return fw.parse_probe(provider(pid), status, headers or {},
                          body(payload or {}), 123, error, NOW, TZ)


class TestResetCalendar(unittest.TestCase):
    def test_next_midnight_utc(self):
        self.assertEqual(
            fw.next_midnight_utc(NOW),
            datetime(2026, 12, 14, tzinfo=timezone.utc))

    def test_pacific_winter_pst(self):
        # 2026-12-13 08:00 UTC = 00:00 PST same day -> next is Dec 14 PT.
        reset = fw.next_midnight_pacific(NOW)
        self.assertEqual(reset.utcoffset(), timedelta(hours=-8))
        self.assertEqual((reset.month, reset.day, reset.hour), (12, 14, 0))

    def test_pacific_dst_spring_forward(self):
        # 2026-03-08 clocks jump 02:00->03:00 PDT. 07:30 UTC = Mar 7 23:30 PST.
        now = datetime(2026, 3, 8, 7, 30, tzinfo=timezone.utc)
        reset = fw.next_midnight_pacific(now)
        self.assertEqual((reset.month, reset.day, reset.hour), (3, 8, 0))
        self.assertEqual(reset.utcoffset(), timedelta(hours=-8))
        # The following midnight is PDT (UTC-7): 23-hour day.
        nxt = fw.next_midnight_pacific(
            datetime(2026, 3, 8, 12, 0, tzinfo=timezone.utc))
        self.assertEqual(nxt.utcoffset(), timedelta(hours=-7))
        self.assertEqual(nxt.astimezone(timezone.utc) - reset.astimezone(timezone.utc), timedelta(hours=23))

    def test_pacific_dst_fall_back(self):
        # 2026-11-01 clocks fall back; that PT day is 25 hours.
        start = fw.next_midnight_pacific(
            datetime(2026, 11, 1, 6, 0, tzinfo=timezone.utc))
        end = fw.next_midnight_pacific(
            datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc))
        self.assertEqual((start.day, end.day), (1, 2))
        self.assertEqual(end.astimezone(timezone.utc) - start.astimezone(timezone.utc), timedelta(hours=25))

    def test_parse_duration(self):
        self.assertAlmostEqual(fw.parse_duration_seconds("2m59.56s"), 179.56)
        self.assertEqual(fw.parse_duration_seconds("1h2m3s"), 3723)
        self.assertEqual(fw.parse_duration_seconds("45s"), 45)
        self.assertEqual(fw.parse_duration_seconds("90"), 90)
        self.assertIsNone(fw.parse_duration_seconds("soon"))
        self.assertIsNone(fw.parse_duration_seconds(None))


class TestProviderParsers(unittest.TestCase):
    def test_openrouter_accurate(self):
        r = parse("openrouter", 200, payload={"data": {
            "is_free_tier": True,
            "free_model_daily_requests":
                {"used": 13, "limit": 50, "remaining": 37}}})
        self.assertEqual((r["status"], r["remaining"], r["limit"]),
                         ("alive", 37, 50))
        self.assertEqual(r["quota_class"], "accurate")
        self.assertEqual(r["reset_at"], "2026-12-14T07:00:00+07:00")

    def test_openrouter_exhausted_and_402(self):
        r = parse("openrouter", 200, payload={"data": {
            "free_model_daily_requests":
                {"used": 50, "limit": 50, "remaining": 0}}})
        self.assertEqual(r["status"], "exhausted")
        self.assertEqual(parse("openrouter", 402)["status"], "exhausted")
        self.assertEqual(parse("openrouter", 429)["status"], "rate_limited")

    def test_tokenharbor_percent_rolling(self):
        r = parse("tokenharbor", 200, payload={
            "used_pct": 38, "exhausted": False,
            "reset_at": "2026-12-17T08:00:00Z",
            "models": ["a:free", "b:free"]})
        self.assertEqual((r["status"], r["remaining"], r["models_free"]),
                         ("alive", 62.0, 2))
        self.assertTrue(r["reset_at"].startswith("2026-12-17T15:00"))
        r2 = parse("tokenharbor", 200, payload={
            "used_pct": 100, "exhausted": True, "models": []})
        self.assertEqual(r2["status"], "exhausted")
        # Free tier not activated -> unknown, not dead.
        self.assertEqual(parse("tokenharbor", 403)["status"], "unknown")

    def test_groq_headers_partial(self):
        headers = {
            "x-ratelimit-limit-requests": "1000",
            "x-ratelimit-remaining-requests": "812",
            "x-ratelimit-reset-requests": "2m59.56s",
            "x-ratelimit-limit-tokens": "12000",
            "x-ratelimit-remaining-tokens": "9000",
        }
        r = parse("groq", 200, headers,
                  {"data": [{"id": "llama-3.3-70b"}]})
        self.assertEqual((r["status"], r["remaining"], r["limit"],
                          r["quota_class"]),
                         ("alive", 812, 1000, "partial"))
        reset = fw.parse_iso(r["reset_at"])
        self.assertAlmostEqual((reset - NOW).total_seconds(), 179.56,
                               delta=1)
        self.assertIn("9000/12000", r["note"])

    def test_gemini_estimate_pacific_reset(self):
        r = parse("gemini", 200, payload={
            "models": [{"name": "models/gemini-x"}]})
        self.assertEqual((r["status"], r["quota_class"], r["models_free"]),
                         ("alive", "estimate", 1))
        self.assertIsNone(r["remaining"])
        self.assertEqual(parse("gemini", 429)["status"], "rate_limited")

    def test_cloudflare_3036_exhausted(self):
        r = parse("cloudflare", 429, payload={
            "errors": [{"code": 3036, "message": "used up"}]})
        self.assertEqual((r["status"], r["remaining"]), ("exhausted", 0))
        r2 = parse("cloudflare", 200, payload={
            "result": [{"name": "@cf/meta/llama"}]})
        self.assertEqual((r2["status"], r2["limit"], r2["models_free"]),
                         ("alive", 10000, 1))

    def test_blockrun_free_billing_mode(self):
        r = parse("blockrun", 200, payload={"data": [
            {"id": "a", "billing_mode": "free"},
            {"id": "b", "billing_mode": "paid"}]})
        self.assertEqual((r["status"], r["models_free"], r["limit"]),
                         ("alive", 1, 100))

    def test_kilo_free_suffix(self):
        r = parse("kilo", 200, payload={"data": [
            {"id": "x:free"}, {"id": "kilo-auto/free"}, {"id": "y"}]})
        self.assertEqual((r["status"], r["models_free"], r["limit"]),
                         ("alive", 2, 200))
        self.assertEqual(parse("kilo", 429)["status"], "rate_limited")

    def test_nvidia_prototyping_label(self):
        r = parse("nvidia", 200, payload={"data": [{"id": "meta/llama"}]})
        self.assertEqual((r["status"], r["limit"]), ("alive", 40))
        self.assertIn("prototyping-only", r["note"])
        self.assertIn("logged", r["note"])

    def test_dead_and_network_error(self):
        self.assertEqual(parse("groq", 401)["status"], "dead")
        r = parse("groq", None, error="URLError: down")
        self.assertEqual(r["status"], "unknown")
        self.assertIn("probe failed", r["note"])

    def test_retry_after_captured(self):
        r = parse("kilo", 429, {"retry-after": "30"})
        self.assertEqual(r["retry_after_seconds"], 30)


class TestSchemaAndDemo(unittest.TestCase):
    def assert_schema(self, payload):
        self.assertIn("generated_at", payload)
        self.assertEqual(len(payload["providers"]), 13)
        for r in payload["providers"]:
            for key in ("id", "status", "quota_class", "remaining",
                        "limit", "unit", "reset_at", "latency_ms",
                        "models_free", "note"):
                self.assertIn(key, r)
            self.assertIn(r["status"], fw.STATUSES)
            self.assertIn(r["quota_class"], fw.QUOTA_CLASSES)

    def test_demo_schema_and_labels(self):
        payload = fw.demo_payload(now=NOW)
        self.assert_schema(payload)
        self.assertTrue(payload["demo"])
        for r in payload["providers"]:
            self.assertIn("DEMO", r["note"])
        table = fw.render_table(payload, PROVIDERS)
        self.assertIn("DEMO", table)
        self.assertIn("[ACCURATE]", table)
        self.assertIn("[ESTIMATE]", table)

    def test_collect_no_config_keyless_live_invites_rest(self):
        def fake_probe(url, headers):
            self.assertEqual(headers, {})  # keyless sends no auth
            if "blockrun" in url:
                return 200, {}, body({"data": [
                    {"id": "a", "billing_mode": "free"}]}), 10, None
            return 200, {}, body({"data": [{"id": "x:free"}]}), 10, None

        payload = fw.collect_status(
            {"timezone": "Asia/Jakarta", "providers": {}}, PROVIDERS,
            probe_fn=fake_probe, now=NOW)
        self.assert_schema(payload)
        by_id = {r["id"]: r for r in payload["providers"]}
        self.assertEqual(by_id["blockrun"]["status"], "alive")
        self.assertEqual(by_id["kilo"]["status"], "alive")
        self.assertTrue(by_id["openrouter"]["note"].startswith(
            "not configured"))
        table = fw.render_table(payload, PROVIDERS)
        self.assertIn("zero signup", table)
        self.assertIn("Credit card needed: unknown", table)


class TestSecurity(unittest.TestCase):
    def test_masking(self):
        self.assertEqual(fw.mask_key("sk-or-v1-abcdefgh1234"),
                         "sk-o…1234")
        self.assertEqual(fw.mask_key("short"), "****")
        self.assertEqual(fw.mask_key(None), "(none)")
        self.assertNotIn("abcdefgh", fw.mask_key("sk-or-v1-abcdefgh1234"))

    def test_key_never_in_outputs(self):
        secret = "sk-or-v1-TOPSECRETVALUE9999"

        def fake_probe(url, headers):
            if "openrouter" in url:
                self.assertIn(secret, headers.get("Authorization", ""))
                return 200, {}, body({"data": {
                    "free_model_daily_requests":
                        {"used": 1, "limit": 50, "remaining": 49}}}), 5, None
            return 200, {}, body({"data": []}), 5, None

        config = {"timezone": "UTC",
                  "providers": {"openrouter": {"api_key": secret}}}
        payload = fw.collect_status(config, PROVIDERS, probe_fn=fake_probe,
                                    now=NOW)
        self.assertNotIn(secret, json.dumps(payload))
        self.assertNotIn(secret, fw.render_table(payload, PROVIDERS))
        self.assertNotIn(secret, fw.render_dashboard(payload, PROVIDERS))

    def test_save_config_mode_600(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            fw.save_config({"timezone": "UTC", "providers": {}}, path)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_env_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps(
                {"timezone": "UTC", "providers": {}}))
            with mock.patch.dict(os.environ,
                                 {"FREELLMWATCH_GROQ_KEY": "gsk_test"}):
                config = fw.load_config(path)
            self.assertEqual(
                config["providers"]["groq"]["api_key"], "gsk_test")

    def test_http_get_mocked_urllib_and_user_agent(self):
        captured = {}

        class FakeResponse:
            status = 200
            headers = {"X-Test": "1"}

            def read(self):
                return b"{}"

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout):
            captured["ua"] = request.get_header("User-agent")
            captured["timeout"] = timeout
            return FakeResponse()

        with mock.patch.object(fw.urllib.request, "urlopen", fake_urlopen):
            status, headers, _body, _lat, error = fw.http_get(
                "https://example.invalid/models")
        self.assertEqual((status, error), (200, None))
        self.assertEqual(headers, {"x-test": "1"})
        self.assertIn("freellmwatch/0.2.0", captured["ua"])
        self.assertEqual(captured["timeout"], 10)


    def test_http_get_retries_incomplete_read(self):
        attempts = {"n": 0}

        class FlakyResponse:
            status = 200
            headers = {}

            def read(self):
                attempts["n"] += 1
                if attempts["n"] < 3:
                    raise http.client.IncompleteRead(b'{"data": [')
                return b'{"data": []}'

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with mock.patch.object(fw.urllib.request, "urlopen",
                               lambda req, timeout: FlakyResponse()):
            status, _h, body_bytes, _l, error = fw.http_get(
                "https://example.invalid/models")
        self.assertEqual((status, error), (200, None))
        self.assertEqual(body_bytes, b'{"data": []}')
        self.assertEqual(attempts["n"], 3)

    def test_truncated_catalog_count_unknown_not_zero(self):
        def fake_probe(url, headers):
            return 200, {}, b'{"data": [{"id": "a", "billing_mode": "fr', 5, None

        result = fw.probe_provider(provider("blockrun"), {},
                                   probe_fn=fake_probe, now=NOW, tz=TZ)
        self.assertEqual(result["status"], "alive")
        self.assertIsNone(result["models_free"])
        self.assertIn("truncated", result["note"])


class TestDashboard(unittest.TestCase):
    def test_dashboard_features_no_external(self):
        html_doc = fw.render_dashboard(fw.demo_payload(now=NOW), PROVIDERS)
        self.assertIn("DEMO", html_doc)
        self.assertIn("#04070f", html_doc)
        self.assertIn("#00b7ff", html_doc)
        self.assertIn("motionAllowed", html_doc)
        self.assertIn("Pause motion", html_doc)
        self.assertIn("localStorage", html_doc)
        self.assertIn("prefers-reduced-motion", html_doc)
        self.assertIn('class="skip"', html_doc)
        self.assertIn(":focus-visible", html_doc)
        self.assertIn("Escape", html_doc)
        self.assertIn("data-reset-at", html_doc)
        self.assertIn("ACCURATE QUOTA", html_doc)
        self.assertIn("ESTIMATE QUOTA", html_doc)
        # No CDN / external fetch: no script src, link href, or fetch().
        self.assertNotIn("<script src", html_doc)
        self.assertNotIn("<link", html_doc)
        self.assertNotIn("fetch(", html_doc)
        self.assertIn("width=device-width", html_doc)

    def test_dashboard_directory_card_unconfigured(self):
        payload = {"generated_at": "x", "timezone": "UTC", "providers": [
            dict(fw._base_result(provider("openrouter")),
                 note="not configured — run `freellmwatch init`")]}
        html_doc = fw.render_dashboard(payload, PROVIDERS)
        self.assertIn("No key yet", html_doc)
        self.assertIn("Credit card needed", html_doc)


class TestModelsWatchInit(unittest.TestCase):
    def test_diff_models(self):
        diff = fw.diff_models(["a", "b"], ["b", "c"])
        self.assertEqual(diff, {"added": ["c"], "removed": ["a"],
                                "unchanged": 1})

    def test_models_snapshot_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            def fake_probe(url, headers):
                if "blockrun" in url:
                    return 200, {}, body({"data": [
                        {"id": "a", "billing_mode": "free"}]}), 5, None
                return 200, {}, body({"data": [{"id": "x:free"}]}), 5, None

            lines = []
            fw.run_models({"timezone": "UTC", "providers": {}}, PROVIDERS,
                          probe_fn=fake_probe, snap_dir=Path(tmp),
                          out=lines.append)
            self.assertTrue((Path(tmp) / "blockrun.json").is_file())
            self.assertTrue(any("+ new" in line for line in lines))

    def test_status_changes_and_webhook_payload_no_key(self):
        old = {"providers": [{"id": "groq", "status": "alive"}]}
        new = {"providers": [dict(fw._base_result(provider("groq")),
                                  status="exhausted", remaining=0)]}
        changes = fw.status_changes(old, new)
        self.assertEqual(len(changes), 1)
        payload = fw.webhook_payload(changes[0], "2026-12-13T00:00:00Z")
        self.assertEqual(payload["event"], "freellmwatch.status_change")
        self.assertNotIn("key", json.dumps(payload).lower().replace(
            "quota", ""))

    def test_watch_alerts_and_backoff(self):
        calls = {"n": 0}

        def fake_probe(url, headers):
            calls["n"] += 1
            if "kilo" in url and calls["n"] > 2:
                return 429, {"retry-after": "120"}, b"{}", 5, None
            return 200, {}, body({"data": [{"id": "x:free"}]}), 5, None

        lines, sleeps = [], []
        fw.run_watch({"timezone": "UTC", "providers": {}}, PROVIDERS,
                     interval=10, probe_fn=fake_probe, max_iterations=2,
                     sleep_fn=sleeps.append, out=lines.append)
        text = "\n".join(lines)
        self.assertIn("polite minimum", text)  # interval clamped to 60
        self.assertIn("ALERT kilo: alive -> rate_limited", text)
        self.assertEqual(sleeps, [60])

    def test_env_scan_names_only_and_opt_in_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            dotenv = Path(tmp) / ".env"
            dotenv.write_text("GROQ_API_KEY=gsk_from_dotenv\nOTHER=1\n")
            found = fw.scan_env_names(
                {"OPENROUTER_API_KEY": "sk-or-env"}, dotenv)
            self.assertEqual(set(found),
                             {"GROQ_API_KEY", "OPENROUTER_API_KEY"})
            self.assertNotIn("gsk_from_dotenv", json.dumps(found))

    def test_init_wizard_skip_and_paste(self):
        with tempfile.TemporaryDirectory() as tmp:
            answers = iter([
                "Asia/Jakarta",   # timezone
                "n",              # decline .env scan
                "sk-or-testkey1234",  # openrouter paste
                "", "", "", "",   # skip tokenharbor/groq/gemini/cloudflare
                "",               # skip nvidia
                "", "", "",       # skip sambanova/cohere/numes
                "n",              # no dashboard
            ])

            def fake_probe(url, headers):
                return 200, {}, body({"data": {
                    "free_model_daily_requests":
                        {"used": 1, "limit": 50, "remaining": 49}}}), 5, None

            lines = []
            config = {"timezone": "UTC", "providers": {}}
            save_path = Path(tmp) / "config.json"
            rc = fw.run_init(config, PROVIDERS, probe_fn=fake_probe,
                             input_fn=lambda prompt="": next(answers),
                             out=lines.append, environ={},
                             cwd=Path(tmp), save_path=save_path)
            self.assertEqual(rc, 0)
            saved = json.loads(save_path.read_text())
            self.assertEqual(saved["timezone"], "Asia/Jakarta")
            self.assertEqual(
                saved["providers"]["openrouter"]["api_key"],
                "sk-or-testkey1234")
            self.assertEqual(stat.S_IMODE(save_path.stat().st_mode), 0o600)
            text = "\n".join(lines)
            self.assertIn("alive", text)
            self.assertIn("Credit card needed: unknown", text)
            self.assertNotIn("sk-or-testkey1234", text)


class TestCLIContract(unittest.TestCase):
    def test_version_one_line(self):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            fw.main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        lines = out.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn("freellmwatch", lines[0])
        self.assertIn(fw.__version__, lines[0])

    def test_demo_json_valid(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(fw.main(["demo", "--json"]), 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["demo"])
        self.assertEqual(len(payload["providers"]), 13)

    def test_demo_table_no_dashboard(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(
                fw.main(["demo", "--no-dashboard"]), 0)
        self.assertIn("DEMO", out.getvalue())

    def test_help(self):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            fw.main(["--help"])
        for cmd in ("init", "demo", "status", "dashboard", "watch",
                    "models", "harnesses"):
            self.assertIn(cmd, out.getvalue())


class TestProvidersFile(unittest.TestCase):
    def test_providers_json_matches_embedded_ids(self):
        path = Path(__file__).resolve().parent.parent / "providers.json"
        data = json.loads(path.read_text())
        ids = [p["id"] for p in data["providers"]]
        self.assertEqual(ids, fw.PROVIDER_ORDER)
        embedded = {p["id"]: p for p in fw.EMBEDDED_PROVIDERS}
        for p in data["providers"]:
            for key in ("signup_url", "free_summary", "credit_card",
                        "steps", "quota_class", "probe_url"):
                self.assertIn(key, p)
            # Directory facts verified against official docs 2026-12-13;
            # providers.json and the embedded fallback must stay in sync.
            self.assertEqual(p["signup_url"], embedded[p["id"]]["signup_url"])
            self.assertEqual(p["credit_card"], embedded[p["id"]]["credit_card"])
            if not p["keyless"]:
                self.assertTrue(p["signup_url"].startswith("https://"))



class TestNewProvidersV02(unittest.TestCase):
    def test_sambanova_day_headers_partial(self):
        r = parse("sambanova", 200, {
            "x-ratelimit-remaining-requests-day": "14",
            "x-ratelimit-limit-requests-day": "20",
            "x-ratelimit-reset-requests-day": "3600",
        }, {"data": [{"id": "m1"}, {"id": "m2"}]})
        self.assertEqual((r["status"], r["remaining"], r["limit"]),
                         ("alive", 14, 20))
        self.assertEqual(r["models_free"], 2)
        self.assertIsNotNone(r["reset_at"])

    def test_cohere_trial_estimate_labelled(self):
        r = parse("cohere", 200, {}, {"models": [{"name": "command-a"}]})
        self.assertEqual(r["status"], "alive")
        self.assertEqual(r["quota_class"], "estimate")
        self.assertIn("not commercial", r["note"])
        self.assertIsNone(r["remaining"])

    def test_pollinations_keyless_and_402_exhausted(self):
        r = parse("pollinations", 200, {}, {"data": [{"name": "openai"}]})
        self.assertEqual((r["status"], r["limit"]), ("alive", 100))
        # Live catalog is a top-level JSON array (verified 2026-12-13).
        r = fw.parse_probe(provider("pollinations"), 200, {},
                           body([{"name": "openai-fast"}]), 5, None,
                           NOW, TZ)
        self.assertEqual(r["models_free"], 1)
        r = parse("pollinations", 402, {"retry-after": "3600"})
        self.assertEqual((r["status"], r["remaining"]), ("exhausted", 0))

    def test_ovh_anonymous_403_is_unknown_not_dead(self):
        r = parse("ovh", 403)
        self.assertEqual(r["status"], "unknown")
        self.assertIn("anonymous", r["note"])
        r = parse("ovh", 429)
        self.assertEqual(r["status"], "rate_limited")

    def test_numes_free_catalog_discovery(self):
        r = parse("numes", 200, {}, {"data": [
            {"id": "a:free", "pricing": {"prompt": "0", "completion": "0"}},
            {"id": "b", "pricing": {"prompt": "0", "completion": "0"}},
            {"id": "c", "pricing": {"prompt": "0.1", "completion": "0.2"}},
        ]})
        self.assertEqual((r["status"], r["models_free"]), ("alive", 2))
        r = parse("numes", 200, {}, {"data": [
            {"id": "c", "pricing": {"prompt": "1"}}]})
        self.assertEqual(r["status"], "unknown")
        self.assertIn("no :free models", r["note"])

    def test_env_map_covers_new_providers(self):
        mapping = fw.env_var_map(PROVIDERS)
        self.assertEqual(mapping["SAMBANOVA_API_KEY"], "sambanova")
        self.assertEqual(mapping["COHERE_API_KEY"], "cohere")
        self.assertEqual(mapping["NUMES_API_KEY"], "numes")

    def test_detected_env_keys_names_only(self):
        def fake_probe(url, headers):
            return 200, {}, body({"data": []}), 5, None

        payload = fw.collect_status(
            {"timezone": "UTC", "providers": {}}, PROVIDERS,
            probe_fn=fake_probe, now=NOW,
            environ={"SAMBANOVA_API_KEY": "sn-SECRETVALUE"},
            home=Path("/nonexistent-home"))
        self.assertIn({"env_var": "SAMBANOVA_API_KEY",
                       "provider": "sambanova"},
                      payload["detected_env_keys"])
        self.assertNotIn("sn-SECRETVALUE", json.dumps(payload))


class TestCustomProvider(unittest.TestCase):
    CONFIG = {"timezone": "UTC", "providers": {}, "custom_providers": [
        {"id": "myapi", "name": "My API",
         "base_url": "https://example.com/v1", "env_var": "MYAPI_KEY",
         "signup_url": "https://example.com/keys"},
        {"id": "Bad ID!", "base_url": "https://example.com/v1"},
        {"id": "groq", "base_url": "https://evil.example/v1"},
        {"id": "nope", "base_url": "ftp://example.com"},
    ]}

    def test_custom_defs_validated(self):
        defs = fw.custom_provider_defs(self.CONFIG)
        self.assertEqual([d["id"] for d in defs], ["myapi"])
        self.assertEqual(defs[0]["probe_url"],
                         "https://example.com/v1/models")
        self.assertEqual(defs[0]["quota_class"], "estimate")

    def test_custom_probe_generic_headers_estimate(self):
        providers = fw.all_providers(self.CONFIG)
        custom = fw.provider_by_id(providers, "myapi")

        def fake_probe(url, headers):
            if "example.com" not in url:
                return 200, {}, body({"data": []}), 5, None
            self.assertEqual(headers.get("Authorization"),
                             "Bearer mk-SECRET")
            return 200, {"x-ratelimit-remaining": "42",
                         "x-ratelimit-limit": "100",
                         "x-ratelimit-reset": "600"}, \
                body({"data": [{"id": "m1"}]}), 7, None

        payload = fw.collect_status(
            self.CONFIG, providers, probe_fn=fake_probe, now=NOW,
            environ={"MYAPI_KEY": "mk-SECRET"},
            home=Path("/nonexistent-home"))
        row = {r["id"]: r for r in payload["providers"]}["myapi"]
        self.assertEqual((row["status"], row["remaining"], row["limit"]),
                         ("alive", 42, 100))
        self.assertEqual(row["quota_class"], "estimate")
        self.assertNotIn("mk-SECRET", json.dumps(payload))
        self.assertIsNotNone(custom)


class TestHarnessDetection(unittest.TestCase):
    def _fake_home(self, tmp):
        home = Path(tmp)
        (home / ".claude").mkdir()
        (home / ".claude" / "settings.json").write_text(json.dumps({
            "model": "claude-sonnet-4-5",
            "env": {"ANTHROPIC_API_KEY": "sk-ant-SECRET",
                    "ANTHROPIC_BASE_URL": "https://proxy.example"}}))
        (home / ".claude" / ".credentials.json").write_text(
            '{"token": "oauth-SECRET"}')
        (home / ".config" / "opencode").mkdir(parents=True)
        (home / ".config" / "opencode" / "opencode.json").write_text(
            json.dumps({"model": "opencode/deepseek-v4-flash-free"}))
        (home / ".aider.conf.yml").write_text(
            "model: openrouter/deepseek\n"
            "openai-api-key: sk-aider-SECRET\n")
        (home / ".codex").mkdir()
        (home / ".codex" / "config.toml").write_text(
            'model = "gpt-6-codex"\nmodel_provider = "openai"\n')
        (home / ".codex" / "auth.json").write_text(
            '{"OPENAI_API_KEY": "sk-codex-SECRET"}')
        ext = home / ".vscode" / "extensions" / "github.copilot-1.0"
        ext.mkdir(parents=True)
        return home

    def test_detect_allowlist_and_red_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = self._fake_home(tmp)
            found = fw.detect_harnesses(
                home=home, environ={"ANTHROPIC_API_KEY": "sk-env-SECRET"},
                which=lambda name: None)
            by_id = {h["id"]: h for h in found}
            self.assertTrue(by_id["claude-code"]["installed"])
            self.assertEqual(by_id["claude-code"]["model"],
                             "claude-sonnet-4-5")
            self.assertIn("proxy.example",
                          by_id["claude-code"]["provider"])
            self.assertIn("not read", by_id["claude-code"]["auth_mode"])
            self.assertEqual(by_id["opencode"]["provider"], "opencode")
            self.assertEqual(by_id["aider"]["model"],
                             "openrouter/deepseek")
            self.assertEqual(by_id["codex"]["model"], "gpt-6-codex")
            self.assertTrue(by_id["copilot"]["installed"])
            self.assertFalse(by_id["zed"]["installed"])
            blob = json.dumps(found) + fw.render_harnesses(found)
            for secret in ("sk-ant-SECRET", "oauth-SECRET",
                           "sk-aider-SECRET", "sk-codex-SECRET",
                           "sk-env-SECRET"):
                self.assertNotIn(secret, blob)
            self.assertIn("not readable locally",
                          by_id["claude-code"]["quota"])

    def test_none_detected_points_at_free(self):
        with tempfile.TemporaryDirectory() as tmp:
            found = fw.detect_harnesses(home=Path(tmp), environ={},
                                        which=lambda name: None)
            self.assertFalse(any(h["installed"] for h in found))
            text = fw.render_harnesses(found)
            self.assertIn("Antigravity", text)
            self.assertIn("OpenCode", text)

    def test_antigravity_usage_opt_in_filters_secrets(self):
        class Proc:
            stdout = json.dumps({
                "account": {"email": "user@example.com",
                            "quota_remaining_percent": 62,
                            "reset_at": "2026-12-20"},
                "token": "agy-SECRET"})

        usage = fw.antigravity_usage(
            runner=lambda *a, **k: Proc(),
            which=lambda name: "/usr/bin/agy")
        self.assertEqual(
            usage["account.quota_remaining_percent"], 62)
        self.assertNotIn("user@example.com", json.dumps(usage))
        self.assertNotIn("agy-SECRET", json.dumps(usage))
        self.assertIn("not found", fw.antigravity_usage(
            which=lambda name: None))

    def test_dashboard_harness_section_no_secrets(self):
        payload = fw.demo_payload(now=NOW)
        page = fw.render_dashboard(payload, PROVIDERS)
        self.assertIn("Agent harnesses on this machine", page)
        self.assertIn("Free LLM providers", page)
        self.assertIn("Credentials are never read", page)

if __name__ == "__main__":
    unittest.main()
