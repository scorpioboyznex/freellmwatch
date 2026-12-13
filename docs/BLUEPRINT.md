# BLUEPRINT — freellmwatch

> Status: **SHIPPED v0.1.0** (13 Des 2026). Dony memilih nama `freellmwatch` dan
> perintah "langsung build MVP". Dokumen ini blueprint aslinya, disimpan sebagai
> catatan desain; nama awal quotawatch/freekeywatch diganti freellmwatch.
> Riset dasar: `~/workspace/proactivity/trending-repo-paling-dicari-2026-12-13.md` +
> `~/workspace/proactivity/ide-repo-open-source-ai-2026-12-13.md`.
> Verifikasi provider: docs publik resmi diakses **13 Des 2026** (sumber per provider di §3).
> Update 13 Des 2026: bab onboarding "zero-to-first-key" (§5) ditambahkan atas persetujuan
> Dony — user yang belum punya free LLM sama sekali harus tetap dapat nilai dan dipandu
> sampai key pertama.

---

## 1. Ide, hero sentence, target, kenapa sekarang

**Satu ide kuat:** dashboard observability personal untuk free LLM API key — key mana
yang masih hidup, sisa kuotanya berapa, reset jam berapa di timezone lo, dan model
gratis mana yang barusan mati/diganti diam-diam. Lokal, BYO key, **tanpa gateway**
(request user tidak pernah diteruskan lewat tool ini), bukan token ledger, bukan
direktori statis.

**Hero sentence (tagline):**
> "Know which of your free LLM keys still work — quota, reset times and live probes
> for every free AI API. Local, BYO key, no gateway."

**Target user:** developer/indie hacker/builder agent yang menumpuk free tier dari
banyak provider (OpenRouter, Groq, Gemini, Cloudflare, dll) dan tiap hari bertanya
"key gue yang mana yang masih hidup?" — persis profil audiens awesome-free-llm-apis
(15.171★) dan awesome-free-ai-apis. **Plus segmen kedua yang sama pentingnya: yang
belum punya free LLM sama sekali** — penasaran tapi belum daftar di mana pun.
Untuk mereka tool ini bukan dashboard kosong, tapi jalur "zero-to-first-key" (§5):
nilai instan dari provider keyless, lalu dipandu daftar sampai key pertama nempel.
Funnel: penasaran free LLM → 2 provider keyless instan → dipandu daftar
OpenRouter/Groq → key nempel → dashboard berguna harian.

**Kenapa sekarang (bukti, akses 13 Des 2026):**
- Demand pengguna terkuat minggu ini = kuota/limit: merger allowance ChatGPT+Codex
  memicu pushback terbesar bulan ini; keluhan limit Claude/ChatGPT/Gemini/Cursor
  11–12 Des 2026 (Reddit via mirror — sinyal lemah, label jujur).
- Direktori free API umur 3 hari (RitOnchain/awesome-free-ai-apis) dapat **+973★/24 jam**;
  freellmapi **65.029★** (terverifikasi gh api 13 Des 2026) membuktikan pasar free-LLM
  raksasa — tapi dia gateway, kita observability. Beda kategori, audiens sama.
- GitHub Trending Daily 13 Des 2026: 9/12 repo soal agent; #1 context-mode (+1.274/hari,
  ekonomi token); router hemat biaya masuk daftar. Ekonomi kuota = tema hari ini.
- Product Hunt Week 50: #1 Buffy menjual "100% free, unlimited" (481 upvotes).
- Domain Dony sendiri: ensemble free LLM harian (roster: OpenRouter, BlockRun, Kilo,
  Groq, Cloudflare, NVIDIA NIM, TokenHarbor, Yeta, Gemini) = dogfooding nyata hari pertama.

**Pembeda vs yang sudah ada:** freellmapi (gateway 1 endpoint — kita tidak meneruskan
request), direktori awesome-* (statis — kita live probe), dashboard kuota subscription
(Claude Code/Codex — kita free API key lintas provider), token ledger (hitung biaya —
kita status + reset calendar).

---

## 2. Nama — HASIL CEK AKTUAL (gh api, 13 Des 2026)

**`freellmwatch` BENTROK BERAT.** Search `freellmwatch in:name` menemukan ≥18 repo, termasuk
beberapa dashboard kuota AI sejenis yang aktif:
- avianage/freellmwatch (0★, self-hosted dashboard AI quotas, MIT, dibuat Mar 2026)
- wm0104/QuotaWatch (1★, iOS quota monitor Codex + DeepSeek, push Nov 2026)
- fabien-h/QuotaWatch (0★, macOS widget kuota Claude Code/Codex, push 2 Des 2026)
- gonewx/QuotaWatcher (dashboard kuota Antigravity/Claude Code/Codex, push 12 Des 2026)
- Produk mobile "QuotaWatch" + SDK resmi (uareurapid/freellmwatch_node_sdk, _python_sdk,
  juanfieldai/freellmwatch-privacy) — ada brand produk dengan nama ini.
- `bangdodonbotak-art/freellmwatch` sendiri kosong (404) — repo bisa dibuat, tapi
  discoverability kalah: search "freellmwatch" = belasan hasil, bukan kita.

**Nama cadangan tercek bersih:**
| Nama | Repo se-nama (gh search in:name) | Catatan |
|---|---|---|
| **freellmwatch** | **0** | Bersih total. Deskriptif: free key + watch. Rekomendasi utama. |
| **freellmwatch** | **0** | Bersih total. Keyword "free llm" persis di nama (SEO GitHub). |
| keyalive | 2 (0★, tak relevan) | Pendek, meme-able ("is my key alive?"). |
| quotapulse | 20 | Ramai, skip. |
| keypulse | 107 | Sangat ramai, skip. |
| quotaclock / quotaradar | 6 / 6 | Ada yang aktif Des 2026, skip. |

**Rekomendasi: `freellmwatch`** (atau `freellmwatch` kalau mau keyword di nama).
Keputusan nama = Dony (§12). Blueprint ini memakai "freellmwatch/freellmwatch" sampai dipilih.
Cek domain/trademark formal = NEEDS-CONFIRMATION (belum dicek; risiko rendah untuk OSS gratis).

---

## 3. Provider MVP — terverifikasi dari docs publik (akses 13 Des 2026)

Dipilih **8 provider**: yang free tier-nya nyata + dipakai Dony + audiens global.
**Cerebras & Mistral DICORET dari MVP free**: Cerebras hanya Free Trial $5 sekali
(wajib payment method, expire 30 hari — inference-docs.cerebras.ai/support/rate-limits);
Mistral free mode tidak termasuk API (chat gagal 402 code 2314 — docs.mistral.ai).
Keduanya masuk v1.1 sebagai "paid key monitoring" bila demand ada.

Kelas keterbacaan sisa kuota (jujur, ini poros desain):
**AKURAT** (endpoint resmi) > **SEBAGIAN** (header) > **ESTIMASI** (hitung lokal + 429).

### 3.1 OpenRouter — AKURAT ⭐
- Probe: `GET https://openrouter.ai/api/v1/key` (Bearer). Tidak makan kuota free-model;
  docs: "Reading keys, usage, or credits doesn't count." Waspada burst limit per-IP
  khusus endpoint ini, nilai tak dipublish, 429 tanpa header → poll ≥60 dtk.
- Sisa akurat: `data.free_model_daily_requests {used, limit, remaining}` + `is_free_tier`.
- Free: model `:free` 20 req/mnt; 50 req/hari (kredit lifetime <10) / 1.000/hari (≥10).
  Reset harian **00:00 UTC**. Tambah akun/key tidak menambah kuota (global per akun).
- Header hanya di 429 platform: `X-RateLimit-Limit/Remaining/Reset`; sukses tanpa header.
- Error: 429 `error.metadata.error_type=rate_limit_exceeded`; saldo negatif → 402
  bahkan untuk model free.
- Sumber: openrouter.ai/docs/api/reference/limits.md

### 3.2 TokenHarbor — AKURAT ⭐
- Probe ideal: `GET https://tokenharbor.ai/api/cli/free-tier` (Bearer) — read-only,
  **eksplisit tidak memakan rate limit/allowance**, cache 15 dtk, maks 1×/mnt saran docs.
- Sisa akurat persen: `used_pct`, `exhausted`, `reset_at`, `period_started_at`,
  `models` (`:free` aktif), `models_enabled`, `free_unavailable`.
- Allowance = nilai list-price (nominal $ tak dipublish), window **personal rolling
  7×24 jam** dari request free pertama — bukan kalender. Rate limit akun free
  60/mnt + 1.800/jam. Free wajib diaktifkan dulu (403 bila belum).
- Header resmi hanya `Retry-After` di 429. Header `x-th-*` = sekunder, jangan kontrak.
- NEEDS-CONFIRMATION: status/code persis saat allowance habis (docs: "rate-limit error").
- Sumber: tokenharbor.ai/docs/api/allowance · /rate-limits · /models

### 3.3 Groq — SEBAGIAN (header)
- Probe: `GET https://api.groq.com/openai/v1/models` (Bearer). Konsumsi kuota probe =
  NEEDS-CONFIRMATION (docs diam; uji empiris sekali saat build).
- Header selalu ada: `x-ratelimit-{limit,remaining,reset}-requests` (**selalu RPD**) +
  `*-tokens` (**selalu TPM**); reset = durasi string (`2m59.56s`). `retry-after` di 429.
  Tidak ada header RPM/TPD → dua dimensi itu estimasi.
- Free per model per organisasi. ⚠️ Angka jangan hardcode: tabel docs ambigu
  (Developer vs Free plan) + laporan sekunder free tier dipotong 10 RPM/100 RPD mulai
  **14 Des 2026** (NEEDS-CONFIRMATION — cek ulang docs setelah tanggal itu).
- Reset harian: docs resmi diam; sekunder 00:00 UTC = NEEDS-CONFIRMATION. Andalkan
  header reset, bukan jam asumsi.
- Sumber: console.groq.com/docs/rate-limits · /errors

### 3.4 Google Gemini API — ESTIMASI
- Probe: `GET https://generativelanguage.googleapis.com/v1beta/models` (`x-goog-api-key`).
  Tidak ada endpoint kuota untuk API key. Konsumsi probe = NEEDS-CONFIRMATION.
- Header rate-limit: **tidak ada** di docs resmi. Sinyal di body 429
  (`RESOURCE_EXHAUSTED`, `details[].quotaId`, `retryDelay` — detail field sekunder).
- Free: RPM/TPM/RPD per **project** per model; **RPD reset tengah malam Pacific**
  (DST-aware `America/Los_Angeles`). Angka model utama tidak lagi dipublish docs.
- Sisa: estimasi lokal murni (hitung request sendiri per model per hari PT).
- Sumber: ai.google.dev/gemini-api/docs/rate-limits · /troubleshooting

### 3.5 Cloudflare Workers AI — ESTIMASI
- Probe: `GET /accounts/{account_id}/ai/models/search` (token + Account ID, izin
  Workers AI Read). Bukan key tunggal — config simpan account_id juga.
- Free: **10.000 Neuron/hari** per akun, pool semua model, **reset 00:00 UTC**;
  lewat cap di Free = gagal (bukan ditagih). Rate limit 300 req/mnt text gen.
- Sisa akurat: tidak via endpoint biasa (GraphQL analytics butuh izin ekstra).
  Estimasi lokal: token usage × tarif Neuron model (tabel pricing resmi).
- Error kuota: 429 code **3036** "used up daily free allocation"; bedakan 3040
  (out of capacity, sementara) dan 5035/403 (model wajib Paid).
- Header rate-limit: tidak didokumentasikan.
- Sumber: developers.cloudflare.com/workers-ai/platform/pricing · /limits · errors

### 3.6 BlockRun — ESTIMASI per-IP (keyless)
- Probe: `GET /v1/models` tanpa key; model free = `"billing_mode":"free"`. Bucket
  metadata 100 req/jam/IP terpisah dari bucket chat. `GET /api/health` 60/mnt/IP.
- Free chat: **10 req/mnt + 100 req/jam per IP**. Tipe window = NEEDS-CONFIRMATION.
- Header di 429: `Retry-After`, `X-RateLimit-Limit/Remaining/Reset` (unix **ms**).
  Header di sukses tak didokumentasikan.
- **Substitution resmi diakui**: model free saturated diganti model free lain, tetap 200.
  Deteksi: field `model` response vs yang diminta. Ini fitur headline kita.
- Error: 429 code `FREE_TIER_RATE_LIMITED`; pool habis `FREE_MODEL_FAILED` +
  `Retry-After: 30` (bukan kuota user — dashboard harus bedakan).
- Sumber: blockrun.ai/docs/api-reference/rate-limits · blockrun.ai/free

### 3.7 Kilo AI Gateway — ESTIMASI per-IP (keyless)
- Probe: `GET https://ai-gateway.kilo.ai/api/v1/models` tanpa auth. Apakah makan
  bucket 200/jam = NEEDS-CONFIRMATION (verifikasi empiris sekali).
- Free: **200 req/jam per IP**, anonim maupun login. Tipe window tak dinyatakan.
- Header rate-limit: **tidak ada** di docs. Sisa kuota: estimasi lokal per IP.
- List `:free` berputar tanpa roster tetap → diff katalog = fitur. `kilo-auto/free`
  substitution by design; deteksi model aktual via field `model`/`provider`.
- Error: 429 `{"error":{"message":"Rate limit exceeded for free models…","code":429}}`.
- Sumber: kilo.ai/docs/gateway/usage-and-billing · /models-and-providers

### 3.8 NVIDIA NIM — ESTIMASI (prototyping only)
- Probe: `GET https://integrate.api.nvidia.com/v1/models` dilaporkan jawab tanpa key
  (sekunder; docs resmi diam = NEEDS-CONFIRMATION). Chat perlu Bearer `nvapi-…`.
- Free: FAQ resmi "up to 40 RPM most models, no per-token billing", prototyping saja,
  prompt dicatat untuk improvement — labeli jujur di dashboard.
- Header/sisa kuota: tidak ada. Estimasi RPM lokal + backoff buta.
- Error: 429; format body tak didokumentasikan (sekunder: `{"status":429,…}`);
  model retired 410 (sekunder).
- Sumber: build.nvidia.com/models (FAQ) · docs.api.nvidia.com/nim

### Ringkasan kelas monitoring
| Provider | Probe | Sisa kuota | Reset |
|---|---|---|---|
| OpenRouter | `GET /key` | **Akurat** (used/limit/remaining) | 00:00 UTC |
| TokenHarbor | `GET /api/cli/free-tier` | **Akurat %** + reset_at | Rolling 7×24 jam personal |
| Groq | `GET /models` | Sebagian (RPD+TPM header) | Header durasi; harian NEEDS-CONFIRMATION |
| Gemini | `GET /models` | Estimasi lokal | 00:00 Pacific (DST) |
| Cloudflare | `models/search` | Estimasi Neuron | 00:00 UTC |
| BlockRun | `GET /models` keyless | Estimasi per-IP | Window NEEDS-CONFIRMATION |
| Kilo | `GET /models` keyless | Estimasi per-IP | Window NEEDS-CONFIRMATION |
| NVIDIA NIM | `GET /models` (?) | Estimasi RPM | Rolling (sekunder) |

---

## 4. Arsitektur MVP (2–3,5 hari build; total §12)

**Stack keputusan:** Python 3 stdlib-only CLI + dashboard HTML single-file yang
di-generate lokal. Alasan: nol dependency = install 1 perintah, jalan di mana saja,
tidak ada server, key tidak pernah keluar mesin. (Node ditolak: dependency tree +
versi; Python stdlib `urllib` cukup untuk probe GET + 1 chat opsional.)

```
freellmwatch/
├── freellmwatch.py        # CLI + probe engine + dashboard generator (single file)
├── providers.json       # definisi provider: endpoint, reset rule, kelas kuota,
│                        # + data direktori onboarding (§5): signup_url, ringkasan
│                        #   free tier, perlu kartu kredit?, langkah ambil key
├── config.example.json  # contoh config (tanpa key asli)
├── dashboard.html       # hasil generate (di-gitignore, berisi status bukan key)
├── README.md
├── LICENSE              # MIT
└── tests/               # fixture response per provider (tanpa key asli)
```

**Config lokal** `~/.config/freellmwatch/config.json` (permission 600):
```json
{
  "timezone": "Asia/Jakarta",
  "providers": {
    "openrouter":  { "api_key": "sk-or-…" },
    "groq":        { "api_key": "gsk_…" },
    "gemini":      { "api_key": "AIza…" },
    "cloudflare":  { "api_token": "…", "account_id": "…" },
    "tokenharbor": { "api_key": "…" },
    "nvidia":      { "api_key": "nvapi-…" },
    "blockrun":    { "keyless": true },
    "kilo":        { "keyless": true }
  }
}
```
Env var override: `FREELLMWATCH_OPENROUTER_KEY` dst (untuk CI/secret manager).
Satu akun sah per provider — config sengaja **tidak** mendukung list multi-key
per provider (garis merah ToS, §11).

**CLI:**
- `freellmwatch init` — setup wizard onboarding (§5): deteksi key yang sudah ada
  (opt-in), tanya per provider, pandu daftar yang belum punya.
- `freellmwatch demo` — dashboard/tabel data contoh berlabel DEMO (§5), tanpa config.
- `freellmwatch status` — tabel terminal: provider, status, sisa, reset countdown.
- `freellmwatch status --json` — output JSON stabil (skema di bawah).
- `freellmwatch dashboard` — generate `dashboard.html` + buka browser.
- `freellmwatch watch --interval 300` — loop probe + alert saat status berubah.
- `freellmwatch models` — diff katalog model free vs snapshot terakhir
  (deteksi model mati/baru: BlockRun, Kilo, OpenRouter `:free`).

**Output JSON (skema v1):**
```json
{
  "generated_at": "2026-12-13T14:00:00+07:00",
  "providers": [{
    "id": "openrouter", "status": "alive|exhausted|rate_limited|dead|unknown",
    "quota_class": "accurate|partial|estimate",
    "remaining": 37, "limit": 50, "unit": "requests/day",
    "reset_at": "2026-12-14T07:00:00+07:00",
    "latency_ms": 412, "models_free": 24,
    "note": "remaining from provider API"
  }]
}
```
`quota_class` wajib tampil di UI — estimasi tidak pernah menyamar jadi akurat.

**Dashboard:** 1 halaman HTML statis hasil generate (data tertanam JSON, tanpa
fetch keluar, tanpa CDN). Kartu per provider: status dot, sisa kuota/bar,
countdown reset di timezone user, latensi, jumlah model free, badge kelas kuota.
Gaya neon blue cyberpunk konsisten MetaClean, screenshot-able untuk Threads.
Motion gate + `prefers-reduced-motion` + Pause/Resume (standar dept 5 Des 2026).

**Alert:** v1 = perubahan status di `watch` → bunyi terminal + webhook opsional
(user isi URL sendiri; payload tanpa key). Desktop notification = v1.1.

---

## 5. Onboarding "zero-to-first-key" — user belum punya free LLM

Prinsip: **dashboard tidak pernah kosong, dan tidak ada user yang mentok di config.**
Yang belum punya key sama sekali tetap dapat nilai di menit pertama, lalu dipandu
sampai key pertama nempel. Onboarding masuk **MVP v1** (bukan v1.1) — tanpa ini,
segmen penasaran-tapi-belum-daftar langsung mental.

**5.1 Nilai instan tanpa setup.** BlockRun + Kilo itu keyless (§3.6–3.7): tanpa
daftar, tanpa key, probe katalog jalan sejak pertama buka. User baru langsung lihat
2 provider hidup + model gratis yang tersedia hari ini. Kartu provider ber-key yang
belum diisi tampil sebagai undangan ("Belum punya? Gratisnya segini — daftar di
sini"), bukan kartu error/kosong.

**5.2 Direktori provider bawaan.** Tiap provider punya kartu direktori (di dashboard
+ `freellmwatch init`): gratisnya berapa, perlu kartu kredit atau tidak, link daftar
resmi, langkah ambil API key 1-2-3. Isi kartu dari fakta §3 yang sudah terverifikasi
13 Des 2026, contoh: BlockRun 10 req/mnt + 100/jam per IP tanpa daftar; Kilo
200 req/jam per IP tanpa daftar; OpenRouter model `:free` 50 req/hari (1.000 bila
kredit lifetime ≥$10), reset 00:00 UTC; Cloudflare 10.000 Neuron/hari reset 00:00
UTC; Gemini RPD reset tengah malam Pacific; NVIDIA NIM ±40 RPM prototyping-only
(prompt dicatat — labeli jujur). Yang **belum terverifikasi** dan wajib dicek dari
docs resmi saat build sebelum ditulis di kartu (NEEDS-CONFIRMATION): URL daftar/key
persis tiap provider ber-key (OpenRouter, TokenHarbor, Groq, Gemini, Cloudflare,
NVIDIA), perlu-tidaknya kartu kredit untuk free tier masing-masing, dan angka free
Groq (jangan hardcode — §3.3). TokenHarbor: free wajib diaktifkan dulu di akun
(§3.2) — langkah aktivasi masuk kartu. Data direktori hidup di `providers.json`
(§4) supaya link/fakta yang berubah cukup diedit satu file, tanpa rilis kode.

**5.3 Setup wizard `freellmwatch init`.** Alur per provider: "Punya OpenRouter?
Tempel key-nya — atau Enter buat skip + lihat cara daftarnya." Skip menampilkan
kartu direktori 5.2 (link + langkah), bukan jalan buntu. Key yang ditempel langsung
di-probe sekali (metadata saja, §6) dan hasilnya ditampilkan ("hidup, 37/50 sisa")
sebelum lanjut — user merasakan nilai di tempat. Selesai wizard → ringkasan +
tawaran generate dashboard. Wizard bisa diulang kapan saja untuk nambah provider;
config lama tidak ditimpa tanpa konfirmasi.

**5.4 Deteksi key yang sudah ada (opt-in eksplisit).** Banyak dev sebenarnya sudah
punya key di `.env` / environment variable tapi lupa. `init` menawarkan scan —
**hanya setelah user setuju eksplisit**, tidak pernah otomatis, tidak pernah
auto-impor. Yang discan: nama variabel umum (`OPENROUTER_API_KEY`, `GROQ_API_KEY`,
`GEMINI_API_KEY`/`GOOGLE_API_KEY`, `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID`,
`NVIDIA_API_KEY`, `TOKENHARBOR_API_KEY` — nama persis per provider
NEEDS-CONFIRMATION dari docs masing-masing) di environment proses + file `.env`
di direktori kerja saat ini (path ditampilkan sebelum dibaca). Alur: tampilkan
**nama variabel + provider yang cocok saja** (nilai tidak ditampilkan, masking
§6), user pilih mana yang diimpor satu-satu, baru nilai dibaca dan ditulis ke
config lokal. Tidak ada yang dikirim ke mana pun; scan murni lokal.

**5.5 Mode demo.** `freellmwatch demo` menampilkan dashboard/tabel dengan data
contoh, berlabel **DEMO** mencolok di tiap kartu + banner — user lihat bentuk
akhirnya sebelum setup apa pun, dan ini bahan screenshot README/validasi (§8, §10).
Data demo tidak pernah tercampur config/status asli.

**Funnel utuh:** penasaran free LLM → buka tool, 2 provider keyless langsung hidup
(5.1) → lihat kartu "gratisnya segini" provider lain (5.2) → `init` memandu daftar
OpenRouter/Groq + tempel key (5.3) atau impor key lama yang terlupakan (5.4) →
dashboard berguna harian → balik tiap pagi cek kuota. Ini juga yang membuat repo
dicari orang yang *belum* punya free LLM, bukan cuma yang sudah menumpuk key.

---

## 6. Keamanan & privasi

- **Key tidak pernah keluar mesin**: tidak ada server kita, tidak ada telemetri,
  tidak ada analytics. Probe hanya ke domain resmi provider.
- Config permission `600`, di luar repo; `config.json` + `dashboard.html` +
  snapshot masuk `.gitignore` template. Key tidak pernah ditulis ke log/JSON/dashboard
  (masking `sk-or-…1234` bila perlu tampil).
- **Probe hemat kuota** (jangan bakar limit buat ngecek limit):
  - Default probe = endpoint metadata/allowance saja (nol chat completion).
  - Chat probe 1-token = opt-in `--deep`, default mati, per provider maks 1×/jam.
  - Interval default `watch` 5 menit; OpenRouter `/key` ≥60 dtk; TokenHarbor ≤1×/mnt
    (saran docs); katalog model di-cache 1 jam (BlockRun docs menyarankan cache).
  - Backoff eksponensial saat 429 probe; hormati `Retry-After`.
- **Deteksi `.env`/env var (§5.4) opt-in eksplisit**: tidak pernah scan otomatis,
  tidak pernah auto-impor. Path file ditampilkan sebelum dibaca; yang ditampilkan
  ke user hanya nama variabel (nilai tetap termasking); nilai dibaca hanya untuk
  variabel yang user pilih sendiri, lalu ditulis ke config lokal — tidak dikirim
  ke mana pun.
- Response provider = data, bukan instruksi; parser defensif, timeout 10 dtk.
- README security section: cara revoke key, anjuran key khusus read-only bila provider
  mendukung, peringatan jangan commit config.

---

## 7. Fitur MVP vs nanti

**MVP v1.0 (2–3,5 hari build; onboarding §5 masuk v1, bukan v1.1):**
1. 8 provider §3 dengan probe metadata + kelas kuota jujur.
2. Kalender reset + countdown timezone user (UTC, Pacific DST, rolling 7 hari,
   window per-jam/menit).
3. Status alive/exhausted/rate_limited/dead/unknown + latensi probe.
4. Deteksi katalog berubah (model free mati/baru) via snapshot diff.
5. Dashboard HTML 1 halaman + CLI tabel + JSON.
6. `watch` + alert webhook/status-change.
7. **Onboarding zero-to-first-key (§5)**: BlockRun + Kilo keyless hidup sejak
   pertama buka; kartu direktori provider (gratis berapa, kartu kredit?, link
   daftar, langkah ambil key); wizard `init`; deteksi `.env`/env var opt-in;
   mode `demo` berlabel DEMO.
8. README viral + demo GIF + FAQ + honest limitations.

**v1.1+ (setelah validasi):** provider tambahan (Cerebras/Mistral paid monitoring,
Yeta, Apinex, Numes — cek free tier resmi dulu), deteksi substitution live dari log
chat user (opt-in), desktop notification, menu-bar/tray app, riwayat grafik kuota,
GitHub Action "cek key tiap pagi", ekspor Prometheus.

**Sengaja TIDAK dibuat:** gateway/router/failover request, rotasi multi-key,
farming key, bypass limit, scraping dashboard provider pakai password.

---

## 8. README viral plan (pola MetaClean/gittrend)

- Header: banner neon 1280×640 + nama + hero sentence + baris zero-to-first-key:
  "No keys yet? Two providers work with zero signup — we'll walk you to your first key."
- Section **"No keys yet? Start here"** tepat setelah quickstart: BlockRun + Kilo
  jalan tanpa daftar; tabel direktori provider (gratis berapa, kartu kredit?,
  link daftar resmi) versi README dari kartu §5.2; perintah `init` sebagai jalan
  terpandu. Ini section yang menangkap pencari "free llm api" yang belum punya key.
- Badge: Free · MIT · No signup · Local-only · Python stdlib · 8 providers.
- Demo GIF 10–15 dtk: `freellmwatch status` → dashboard → satu key merah "resets 07:00".
- "The problem" 3 baris: 8 free tier, 8 timezone reset, 0 cara tahu mana yang hidup.
- Tabel provider: free tier, sisa terbaca akurat/estimasi, reset — kejujuran sebagai fitur.
- Install 1 perintah (`curl … | sh` + `pipx`/clone), quickstart config 60 detik.
- FAQ: "Does it send my keys anywhere?" (No — buktikan: stdlib, audit sendiri),
  "Does probing burn quota?" (metadata only), "Why is Gemini an estimate?",
  "Is this against ToS?" (observability, satu akun sah).
- Honest limitations: estimasi per-IP meleset di IP bersama; angka free tier berubah;
  NVIDIA prototyping-only.
- CTA: star + "comment KEY" untuk Threads (pola MetaClean).

## 9. SEO / discoverability

- Keyword: free llm api, free llm api keys, api quota checker, rate limit tracker,
  llm quota dashboard, free ai api, openrouter quota, groq rate limit, gemini quota
  reset, "which free llm key still works" + sudut onboarding: free llm api no signup,
  free ai api without credit card, get free llm api key, no signup llm api.
- GitHub description: "🔑 Know which of your free LLM keys still work — quota, reset
  times & live probes for OpenRouter, Groq, Gemini, Cloudflare + more. Local, BYO key, no gateway."
- Topics (≤20): free-llm, llm-api, api-keys, quota, rate-limit, openrouter, groq,
  gemini, cloudflare-workers-ai, dashboard, cli, python, ai-tools, developer-tools,
  monitoring, byok, local-first, open-source, free-tier, llm.
- Landing: cukup README + GitHub Pages dashboard demo (data dummy) di v1.1;
  website SEO penuh hanya bila bintang bergerak (pelajaran MetaClean: repo dulu).

## 10. Validasi 48 jam sebelum build penuh

**Draft post AI Threads/X (Inggris, audiens global):**
> I have 8 free LLM API keys. Every morning I have no idea which ones still work,
> how much quota is left, or when they reset (UTC? Pacific? rolling 7 days?).
>
> So I'm building a tiny local dashboard: BYO key, no gateway, keys never leave
> your machine. It probes OpenRouter, Groq, Gemini, Cloudflare… and tells you
> "alive, 37/50 left, resets 07:00 your time."
>
> Which free provider do you burn through first? 👇
>
> (Varian sudut onboarding bila mau tes segmen belum-punya-key: "No free LLM keys
> yet? Two providers need zero signup — the tool shows them live, then walks you
> to your first key.")

**Mock screenshot concept:** dashboard neon 8 kartu, 2 hijau (OpenRouter 37/50,
TokenHarbor 62%), 1 merah (Gemini exhausted, "resets 15:00 WIB"), 1 kuning
(BlockRun substitution warning), countdown besar. Dibuat dari HTML statis dummy —
bukan janji fitur di luar MVP.

**Metrik keputusan (48 jam):** lanjut build penuh bila ≥30 reply/bookmark bermakna
ATAU ≥10 orang minta link/repo; pivot provider/urutan bila reply dominan minta
provider lain; batal/tunda bila <10 interaksi total (demand tidak terbukti).
Show HN teaser hanya bila Threads kuat. Posting butuh OK Dony (akunnya).

## 11. Risiko

| Risiko | Mitigasi |
|---|---|
| ToS provider (multi-akun/rotasi) | Satu akun sah per provider by design; config tanpa multi-key; README eksplisit; observability saja. |
| False status (estimasi meleset, IP bersama) | Badge kelas kuota; `unknown` lebih baik dari tebakan; timestamp probe selalu tampil. |
| Provider berubah (angka free tier, endpoint) | Definisi provider di `providers.json` terpisah; jangan hardcode angka Groq/Gemini; changelog + issue template "provider changed". |
| Saturasi cepat (freellmapi 65k★, direktori +973★/hari) | Beda kategori (observability, bukan gateway); ship cepat; validasi 48 jam sebelum investasi besar. |
| Nama bentrok (freellmwatch) | Pakai freellmwatch/freellmwatch (§2). |
| Probe dianggap abuse | Interval sopan, cache katalog, hormati Retry-After, User-Agent jujur berisi nama+repo. |
| Key bocor via user commit config | .gitignore template, masking, peringatan README, config di luar repo. |
| Link daftar / fakta free tier di kartu direktori (§5.2) berubah | Data direktori di `providers.json` (edit tanpa rilis kode); verifikasi URL + kartu kredit dari docs resmi saat build; issue template "provider changed" mencakup link mati. |
| Deteksi `.env` (§5.4) terasa invasif / disalahpahami sebagai pencurian key | Opt-in eksplisit, tidak pernah scan/impor otomatis; path ditampilkan sebelum dibaca; hanya nama variabel yang ditampilkan; kode stdlib terbuka untuk diaudit; README security section menjelaskan alurnya. |
| Kartu direktori menjanjikan free tier yang ternyata berubah/dicabut | Tanggal "terverifikasi" tampil di kartu; angka Groq tidak di-hardcode (§3.3); yang belum terverifikasi tidak ditulis sebagai fakta. |

## 12. Task list build (setelah OK Dony) + keputusan yang dibutuhkan

**Fase 0 — Validasi (0,5 hari):** mock dashboard dummy → post Threads (OK Dony) →
ukur 48 jam → keputusan lanjut/pivot/batal.
**Fase 1 — Core probe (1 hari):** skeleton CLI + config + 4 provider akurat/sebagian
(OpenRouter, TokenHarbor, Groq, Cloudflare) + JSON + tabel terminal + tests fixture.
**Fase 2 — Provider estimasi (0,5–1 hari):** Gemini, BlockRun, Kilo, NVIDIA +
snapshot diff katalog + reset calendar/countdown timezone.
**Fase 3 — Dashboard + watch + onboarding (1–1,5 hari):** HTML generator neon +
motion gate + `watch` + webhook alert; onboarding §5: kartu direktori dari
`providers.json` (verifikasi URL daftar + kartu kredit tiap provider dari docs
resmi — tutup NEEDS-CONFIRMATION §5.2), wizard `init`, deteksi `.env`/env var
opt-in, mode `demo`; uji alur user nol-key dari config kosong sampai key pertama.
**Fase 4 — Ship (0,5 hari):** README viral (termasuk "No keys yet? Start here") +
GIF + repo publik + topics/description + post launch AI Threads (OK Dony) +
IndexNow bila ada landing.
Total MVP: **3–4,5 hari kerja** termasuk validasi (onboarding menambah
**+0,5–1 hari** dari estimasi awal 2,5–3,5 hari).

**Keputusan Dony:**
1. Nama: `freellmwatch` (rekomendasi) / `freellmwatch` / tetap `freellmwatch`.
2. Validasi dulu (post mock 48 jam) atau langsung build MVP.
3. Provider MVP 8 ini cukup, atau tambah Yeta/Apinex/Numes sejak v1
   (perlu cek docs free tier resminya dulu — belum terverifikasi).
