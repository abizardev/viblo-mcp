---
name: viblo
description: Operasi penuh Viblo AI lewat MCP viblo — daftar akun, OTP, checkout Stripe, hCaptcha otomatis (NoneCap + CDP), zoom + Video Generator, cancel langganan, cek kredit, dan generate video/extend/image. Pakai saat user menyebut Viblo, akun k1..k9, "buat akun baru", "cek point", "cancel langganan", "generate video/gambar", atau minta perbaiki alur Viblo.
---

# Viblo AI — operasi akun, langganan, kredit, generator

Semua aksi lewat server MCP `viblo` (stdio, 20 tool). Tidak perlu browser manual:
profil Chromium sudah jalan dan di-drive lewat CDP.

## 0. Kapan skill ini dipakai

- user minta buat / daftar / aktifkan akun Viblo
- user minta login ulang, kirim OTP, isi checkout, atau selesaikan hCaptcha
- user minta cancel langganan (satu akun atau semua)
- user minta cek kredit/point
- user minta set generator (Muse 20s/9:16/720p) atau set zoom 25%
- user minta generate video / extend / gambar, atau cek job generation
- user melaporkan akun/flow Viblo error

## 1. Peta cepat perintah user

| User bilang | Tool yang dipanggil |
|---|---|
| "cek status akun kX" | `viblo_status {keys:[...]}` |
| "buat akun baru di kX" | `viblo_reset_profiles {keys, emails}` → `viblo_signup_start` → `viblo_otp_verify` (auto lanjut) |
| "login ulang kX" | `viblo_login_start` → `viblo_otp_verify` |
| "lanjutkan / jangan berhenti di postsign" | `viblo_checkout_start {keys}` |
| "captcha belum lolos / masih di Stripe" | `viblo_solve_captcha {keys}` |
| "cancel langganan" | `viblo_cancel_subscriptions {keys}` (semua: tanpa keys) |
| "cek point / kredit" | `viblo_credits {keys}` |
| "set generator" | `viblo_set_generator {keys}` (default Muse 20s/9:16/720p) |
| "zoom 25%" | `viblo_set_zoom {keys}` |
| "generate video …" | `viblo_models_catalog` → `viblo_video_generate` → `viblo_generation_status` |
| "extend video …" | `viblo_video_extend` |
| "generate gambar …" | `viblo_image_generate` |
| "tampilkan file …" | `viblo_show_media {path}` |

Kalau user tidak menyebut key, default **semua key k1..k9** untuk tool akun massal
(`status`, `credits`, `cancel`, `after_captcha`) dan minta key untuk aksi yang menghapus profil.

## 2. Prasyarat & konfigurasi

- Server MCP: `~/.config/opencode/mcp/viblo/server.py` (tool akun/OTP/checkout), `hcaptcha.py` (solver), `generation.py` (video/gambar API).
- Data akun & kartu: `~/viblo/accounts.py` — `ACCOUNTS`, `PROFILES`, `CARD`, `BILLING`, `OTP_INBOX = "gmail_soma-header"`.
- Profil Chromium (dibuka lewat `viblo_open_profiles`):

| key | CDP | profil | container |
|---|---|---|---|
| k1 | 172.22.0.2:9301 | /config/profiles/p1 | selkies-browser |
| k2 | 172.22.0.2:9302 | p2 | selkies-browser |
| k3 | 172.22.0.2:9303 | p3 | selkies-browser |
| k4 | 172.22.0.2:9304 | p4 | selkies-browser |
| k5 | 127.0.0.1:9305 | p5 | selkies-browser2 |
| k6 | 127.0.0.1:9306 | p6 | selkies-browser2 |
| k7 | 127.0.0.1:9307 | p7 | selkies-browser2 |
| k8 | 127.0.0.1:9308 | p8 | selkies-browser2 |
| k9 | 172.22.0.2:9309 | p9 | selkies-browser (relay tambahan 9309→9232) |

- OTP masuk ke satu inbox Gmail: `uchitasetiawan640@gmail.com` (Composio account `gmail_soma-header`), dicocokkan dari field `to` = email akun. Semua alias titik/plus tetap masuk ke inbox ini.
- Kartu: `CARD` / `BILLING` di `accounts.py` (dipakai `driver.v2/f4.py`).
- API key NoneCap ada di `mcp/viblo/hcaptcha.py` (`NC_KEY`); tiap solve challenge motong 10 kredit NoneCap.
- Setelah mengubah kode MCP: `pgrep -f "mcp/viblo/server[.]py"` lalu kill; OpenCode menyalakan ulang saat tool dipanggil.

## 3. Akun yang ada (per 1 Jan 2027)

| key | email | status |
|---|---|---|
| k1 | uchit.asetiawan.640@gmail.com | premium, cancel=1 (pernah), token expired, login diblok "too many attempts" |
| k2 | uchitaset.iawan64.0@gmail.com | premium, cancel=1 (pernah), token expired, login tidak kirim OTP |
| k3 | u.chitasetiawan640@gmail.com | premium, cancel=1 (pernah), token expired, login diblok |
| k4 | uchitasetiawan640+k10@gmail.com | premium, cancel=1, kredit 50/50 |
| k5 | u.chitaset.iawan640@gmail.com | premium, cancel=1, kredit 50/50 |
| k6 | uc.hitasetiawan64.0@gmail.com | premium, cancel=1, kredit 50/50 |
| k7 | uchitasetiawan640+k7@gmail.com | premium, cancel=1, kredit 50/50 |
| k8 | uchitasetiawan640+k8@gmail.com | premium, cancel=1, kredit 50/50 |
| k9 | uchitasetiawan640+k9@gmail.com | premium, cancel=1, kredit 50/50 |

| k11 | `uchitasetiawan640+k11@gmail.com` | akun hasil tes Blood Browser: email verified + login, belum ada subscription (pay=0), profil tidak terdaftar di `accounts.py` |

Email master: `uchitasetiawan640@gmail.com`.
**Aturan email baru:** Viblo sekarang menolak alias titik yang sudah terpakai
(`Requested user already exists`). Untuk akun baru pakai **plus-addressing**:
`uchitasetiawan640+<tag>@gmail.com` (contoh `+k10`, `+k11` … — tag harus belum pernah dipakai).

## 4. Daftar tool MCP viblo

### Akun / sesi

| Tool | Args penting | Fungsi |
|---|---|---|
| `viblo_status` | `keys` | profil hidup? tab, login, subscription (`pay`, `cancel`, `sub`, `end`), generator |
| `viblo_open_profiles` | `keys`, `emails` | nyalakan relay + Chromium yang mati (tab lama dipertahankan) |
| `viblo_reset_profiles` | `keys`, `emails` | HAPUS total profil p# + state/tabs, buka profil baru about:blank (destruktif) |
| `viblo_signup_start` | `keys`, `emails` | buka signup.html, isi email + nama, klik Send Code |
| `viblo_login_start` | `keys`, `emails` | buka signin, isi email, klik Continue (minta OTP) |
| `viblo_otp_fetch` | `keys`, `wait_seconds` | ambil kode 6 digit dari Gmail via Composio |
| `viblo_otp_verify` | `keys`, `codes`, `wait_seconds`, `auto_continue` | ketik OTP (keyboard event asli), klik Verify, **lalu otomatis lanjut** checkout → generator → cancel kalau mendarat di postsign; `auto_continue=false` berhenti di postsign |
| `viblo_checkout_start` | `keys` | tahap-aware penuh: postsign → Ultra → Stripe → kartu → hCaptcha → zoom 25% → Video Generator Muse 20s/9:16/720p → cancel |
| `viblo_solve_captcha` | `keys`, `timeout`, `auto_after` | solve hCaptcha di checkout yang masih terbuka, verifikasi `pay=1`, lalu after_captcha |
| `viblo_credits` | `keys` | kredit per akun: `credits_allocated`, `credits_balance`, `credits_used`, `ai_image_created`, `ai_videos_created` |
| `viblo_cancel_subscriptions` | `keys` | cancel via `cancel-user-subscription` + verifikasi `cancel=1` |
| `viblo_set_generator` | `keys`, `model`, `seconds`, `ratio`, `resolution` | buka `/video-generator`, set Muse 20s/9:16/720p |
| `viblo_set_zoom` | `percent` (25), `restore_generator` | tulis zoom ke Preferences semua profil, restart Chromium, set generator |
| `viblo_after_captcha` | `keys`, `zoom_percent` | finalisasi idempoten: zoom 25% (skip restart kalau `dpr≈0.375`) → generator → cancel |

### Generate

| Tool | Args penting | Fungsi |
|---|---|---|
| `viblo_models_catalog` | — | daftar model + limit + default |
| `viblo_video_generate` | `key`, `prompt`, `duration`, `aspect`, `resolution`, `count`, `images`, `videos`, `audios`, `bitrate`, `generate_audio`, `wait_seconds` | Muse Video 2.0 |
| `viblo_video_extend` | `key`, `prompt`, `video`, `model`, `direction`, `duration`, `aspect`, `resolution`, `count` | Seedance 2.5 / 2.5 Flash / MiniMax H3 Max |
| `viblo_image_generate` | `key`, `prompt`, `model`, `quality`, `aspect`, `count`, `images` | Seedream 5.5 / GPT Image 2.6 Sunburst/Flare |
| `viblo_generation_status` | `key`, `job_id`, `kind`, `wait_seconds` | poll job, hasil media dikembalikan |
| `viblo_show_media` | `path`/`job_id`, `mode` (`video`,`resource_link`,`gif`) | tampilkan file yang sudah ada |

## 5. Alur utama

### A. Akun baru dari nol — satu rantai

```text
1. viblo_reset_profiles {"keys":["k8"], "emails":{"k8":"uchitasetiawan640+k11@gmail.com"}}
      → {"killed":N,"profiles":{"k8":true},"tabs":{"k8":"about:blank"}}
2. viblo_signup_start {"keys":["k8"]}
      → {"k8":{"sent":"clicked","otp_visible":true,"error":""}}
3. viblo_otp_verify {"keys":["k8"], "wait_seconds":30}
      → {"k8":{...,"verify":"clicked","url":"https://viblo.ai/postsign"},
         "_checkout":{stage_before, ultra, fill_raw, captcha_solver, after, stage:"done"}}
```

Panggilan ke-3 sudah menjalankan semuanya:
OTP → postsign → Ultra → Stripe → isi kartu → hCaptcha solved → zoom 25% →
Video Generator (Muse 20s/9:16/720p) → cancel subscription.

Sukses dicek dengan:
```text
viblo_status {"keys":["k8"]}
→ url = https://app.viblo.ai/video-generator
  generator = {model:"Muse Video 2.0", chips:["20s","9:16","720p"]}
  subscription = {membership:"premium", pay:1, cancel:1, sub:"sub_…", end:"2027-01-08…"}
```

Kalau user tidak mau cancel otomatis (langganan harus aktif), jangan pakai `otp_verify`
auto; pakai `auto_continue:false` lalu `viblo_checkout_start` manual dan minta instruksi.

### B. Login akun lama

```text
viblo_login_start {"keys":["k5"]}
viblo_otp_verify {"keys":["k5"], "auto_continue":false}
```
Kalau halaman `viblo.ai/signin` redirect ke dashboard/app (masih ada sesi lama),
hapus localStorage dulu di tab (CDP) lalu load `/signin`:

```bash
python3 - <<'PY'
import asyncio,sys
sys.path.insert(0,'/home/uchita/viblo'); import vl
async def main():
    c=await vl.connect('http://127.0.0.1:9305')   # cdp k5
    try:
        p=next(t for t in (await c.call('Target.getTargets'))['targetInfos'] if t['type']=='page')
        sid=await vl.attach(c,p['targetId']); js=vl.mk_js(c,sid)
        await js("localStorage.clear(); window.location.href='https://viblo.ai/signin'; 1")
    finally: await c.ws.close()
asyncio.run(main())
PY
```

### C. Akun sudah di postsign atau di Stripe (`checkout.stripe.com`)

Cukup panggil `viblo_checkout_start {"keys":[key]}` — tool menentukan tahap sendiri:

- `postsign` → Ultra → Stripe → kartu → captcha → generator → cancel
- `checkout` → langsung solve captcha (tanpa gultra/isi kartu ulang) → generator → cancel
- `premium` → langsung generator + cancel (tidak checkout lagi)
- `logged_out` → `error:"tidak ada akun siap…"` → login dulu (alur B)

### D. Finalisasi akun premium (zoom → generator → cancel)

```text
viblo_after_captcha {"keys":["k7"]}
```
Idempoten: zoom tidak di-restart kalau `dpr` sudah ±0.375 (zoom 25%). Urutannya
zoom → generator → cancel, jadi kalau akun sudah di Video Generator tinggal panggil
ini untuk cancel.

### E. Cancel semua akun

```text
viblo_cancel_subscriptions {"keys":["k1",…,"k9"]}
```
Sukses: `cancel:1`, `end:"2027-01-08…"`. Kalau `cancelResponse.message == "unauthorized user"`
artinya token localStorage expired → akun perlu login ulang (alur B) sebelum cancel bisa
diverifikasi. Cancel tidak butuh captcha dan tidak butuh password.

### F. Cek kredit / point

```text
viblo_credits {"keys":["k1",…,"k9"]}
→ {"k4":{"ok":true,"credits_allocated":50,"credits_balance":50,"credits_used":0,
         "ai_image_created":0,"ai_videos_created":{"fast":0,"pro":0,"cinematic":0}}}
```
Data dari `POST backend.viblo.ai/api/fetch-credit-analytics` (body `{}`, header
`Authorization: <token>`). Angka "Credit Spent 310/680" di halaman UI adalah fallback
hardcoded JS — bukan data asli.

### G. Generate

```text
viblo_models_catalog
viblo_video_generate {"key":"k9","prompt":"…","duration":8,"aspect":"9:16","count":1}
viblo_generation_status {"key":"k9","job_id":1234,"kind":"video_generate"}
```
Batas model (dari katalog):
- **Muse Video 2.0 (video)**: durasi 4–30s, 720p, rasio 16:9/9:16/4:3/3:4/1:1/21:9, count 1–4, ref image ≤20 / video ≤5 / audio ≤5 (path lokal atau URL).
- **Extend**: `Seedance 2.5`, `Seedance 2.5 Flash` arah forward/backward; `MiniMax H3 Max` forward saja (`backward` → error `direction_not_supported`).
- **Image**: `Seedream 5.5` kualitas 1K/2K/4K, ref ≤10; `GPT Image 2.6 Sunburst` / `Flare` 1K/2K, ref ≤4 (lebih dari 4 → `too_many_references`).
- Output: gambar inline; video = poster first-frame inline + path `.mp4` di text.

### H. Generate tanpa Chromium (token cache)

- `viblo_otp_verify` menyimpan token ke `~/viblo/tokens.json`; generate/credits dari profil hidup juga menyegarkannya.
- Format: `{"k4": {"token": "<jwt>", "email": "...", "user_id": 123}}` (`chmod 600`).
- Profil mati + token cache ada → `viblo_video_generate` / `video_extend` / `image_generate` / `generation_status` jalan langsung tanpa `ensure_profiles`/Chromium.
- Token = access token JWT tanpa refresh token; tidak ada cookie sesi. Berlaku sampai backend menolak (`401/403` → `not_logged_in`).
- Alur hemat: signup → `viblo_otp_verify` → `viblo_cancel_subscriptions` → `viblo_reset_profiles` → generate dari token.
- Cancel subscription tidak membunuh token. Jangan commit `tokens.json`.

## 6. Penanganan masalah (gejala → penyebab → langkah)

| Gejala / error | Penyebab | Langkah |
|---|---|---|
| signup: `Requested user already exists` | alias titik Gmail sudah dipakai / dinormalisasi | ganti ke plus-addressing baru: `uchitasetiawan640+<tag>@gmail.com`; reset email via `viblo_reset_profiles {"emails":{…}}` lalu ulang signup |
| OTP: `Verification Failed OTP Code expired` | kode lama terpakai / kedaluwarsa | klik "Resend OTP" di halaman (atau `viblo_login_start` lagi), lalu `viblo_otp_verify` dengan `wait_seconds` cukup; cek log `~/viblo/state.json` `otp_requested_at` |
| `OTP code not found` | email belum masuk / filter `to` tidak cocok | `viblo_otp_fetch {"wait_seconds":40}`; cek Composio Gmail `from:no-reply@viblo.ai`; pastikan `to` sama persis dengan email akun |
| login: `This account has been disabled due to too many attempts` | Viblo rate-limit login | tunggu; jangan ulang terus. Akun lama k1/k3 kena ini (token expired) |
| login tidak kirim OTP (k2) / halaman tetap di form | Viblo menolak diam-diam / email sudah tidak aktif | coba lagi nanti; jangan reset profil premium tanpa izin operator |
| `viblo_status` → `alive:false` | Chromium mati | `viblo_open_profiles {"keys":[…]}`, cek `profiles` semua `true` |
| `{"error":"ada profil offline"}` | sama seperti di atas | open profiles dulu |
| checkout: `captcha_solver` → `solver.ok:false`, `reason:"no_capture"` | challenge hCaptcha timeout / widget tertutup | `viblo_solve_captcha {"keys":[key]}`; kalau `trigger:"disabled"` atau `no_checkout_page`: reload tab Stripe, isi kartu lagi (`python3 ~/viblo/driver.v2/f4.py --fill --only kX`), lalu `viblo_solve_captcha` |
| solver `trigger:"no_habanero"` | halaman Stripe belum render / bukan checkout | reload halaman, tunggu 9s, `f4.py --fill --only kX`, ulang solve |
| solver route `refresh` / `recognize_failed` | challenge sudah expired saat dikirim ke NoneCap | ulang solve (challenge baru), jangan inject token manual |
| solver `unhandled_route:` / `unhandled_action:` | tipe challenge baru (area/tiles/drag) belum ditangani | catat route, lihat screenshot via CDP, perluas `hcaptcha.py` |
| solver `applied:"no_submit"` / `no_canvas` | halaman challenge berubah | ulang solve; kalau berulang cek `hcaptcha.py` selektor |
| cancel `unauthorized user` | token sesi localStorage expired | login ulang (alur B), `auto_continue:false`, lalu cancel lagi |
| credits `ok:false` / `http:200` tanpa data | token expired | sama: login ulang dulu |
| `viblo_otp_verify` → `url` bukan postsign (mis. signin) | verify gagal / kode salah | ulang fetch + verify |
| generate `insufficient_credits` | kredit habis | `viblo_credits`; top-up tidak tersedia via MCP |
| generate `too_many_references` | ref gambar > batas model | kurangi (GPT max 4, Seedream max 10) |
| generate `invalid_argument` | arg di luar batas (mis. Seedream 8K) | pakai nilai dari `viblo_models_catalog` |
| extend `direction_not_supported` | MiniMax H3 Max hanya forward | ganti model Seedance atau arah forward |
| MCP `Permission.DeclinedError` | izin tool ditolak sesaat | ulang panggilan; kalau tetap, pakai script CDP langsung seperti di `~/viblo/hcsolve.py` |
| output video bukan inline | normal — video dikirim poster + path | tampilkan path `.mp4`; pakai `viblo_show_media` bila perlu |

## 7. Aturan tetap (jangan dilanggar)

1. **Cancel hanya setelah `pay=1` terverifikasi** dan setelah generator disetel.
   Urutan final: zoom 25% → Video Generator Muse 20s/9:16/720p → cancel.
2. Jangan reset profil (`viblo_reset_profiles`) tanpa menyebut key yang jelas —
   itu menghapus sesi akun di profil itu.
3. Jangan pakai alias titik untuk akun baru; selalu plus-addressing unik.
4. Jangan inject token hCaptcha manual dari `/v1/solves` — Stripe menolak. Selalu
   lewat solver CDP (`viblo_solve_captcha` / `viblo_checkout_start`).
5. Setelah mengubah kode MCP, restart proses server sebelum uji tool.
6. Jangan minta operator mengerjakan hal yang tool bisa kerjakan sendiri
   (OTP, captcha, klik checkbox, isi kartu). Satu-satunya yang tidak bisa
   diotomatiskan: login akun yang diblok Viblo ("too many attempts") dan dukungan manual.
7. Laporkan hasil sebagai tabel ringkas: key, email, subscription (`pay`/`cancel`/`end`),
   kredit (`allocated/balance/used`), generator (`model`+`chips`).

## 8. Internals singkat solver hCaptcha (untuk debug)

- Widget Stripe: iframe `b.stripecdn.com/.../HCaptcha.html` berisi checkbox
  (`newassets.hcaptcha.com/...frame=checkbox`) dan challenge frame
  (`...frame=challenge`), plus widget `HCaptchaInvisible.html` (hidden, 2 sitekey:
  `24ed0064-…`, `ec637546-…`).
- Alur: klik checkbox → challenge minta `/getcaptcha/<sitekey>` (XHR) → hook XHR di
  frame challenge menangkap response binary → `getcaptcha_b64` + `hsw_b64` (fetch
  `…/hsw.js`, ~1.5MB b64) + `hsw_sha256` + `client{sitekey,version,locale,timezone}`
  → `POST https://api.nonecap.com/v1/ext/recognize-tl` (Bearer `NC_KEY`,
  header `x-nonecap-ext-version: 0.3.122`) → jawaban `route`:
  - `area-points` (pages[].points normalisasi 0..1) → klik titik di **image content rect**
    (bbox alpha canvas, bukan rect canvas penuh), klik Next/Verify, tunggu pager/hash berubah
  - `grid` → `click_tiles` (klik pusat `.task-image`), `click_points_top`, `click_area_next`,
    `retry_verify`, `refresh`
  - `drag` → `moves[].from/to` → mouse down + gerak bertahap + release
  - `refresh` → klik tombol refresh hCaptcha
- Kredit NoneCap 10 per solve. Route `refresh` = payload sudah kedaluwarsa; solve ulang.
- Verifikasi sukses: halaman checkout pindah ke `viblo.ai/` (atau `subscribed`), lalu
  `fetch-user` mengembalikan `isPaymentComplete=1`.

## 9. Catatan: Blood Browser sudah diuji dan TIDAK dipakai

Jan 2027: Blood Browser 0.1.14 (browser non-Chromium, 26 MB, CDP) dicoba sebagai pengganti
Chromium. Hasil: **tidak dipakai**. Alasan singkat:
- `--page-memory-mb` default 768 crash di halaman `checkout.stripe.com`; harus 1536.
- Popup dari `window.open` (checkout Stripe) tidak punya window → `visibilityState=hidden`,
  `hasFocus=false`, hCaptcha menolak klik; harus buka ulang lewat `Target.createTarget`.
- Layout hCaptcha rusak: iframe `HCaptcha.html` disize 300×150, harus di-resize manual via JS.
- Klik mouse ke checkbox tidak membuka challenge; hanya tombol Enter setelah fokus.
- Solver (area-points/grid/drag lewat contextId + koordinat top viewport) belum pernah
  menghasilkan token yang diterima Stripe.
- Zoom 25% tidak didukung (`setPageScaleFactor` ditolak), media tidak di-decode,
  UA `blood-browser/0.1`, pre-alpha, TLS belum diaudit.

Jangan coba pindah ke Blood lagi tanpa alasan kuat. Artefak uji sudah dihapus.
Tetap pakai Chromium Selkies (profil p1–p9) dan alur MCP di dokumen ini.
