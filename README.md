# Viblo MCP (VBO MCP)

MCP server lokal untuk alur Viblo lengkap:

- pembuatan akun + OTP otomatis lewat Gmail/Composio
- pilih Ultra → Stripe checkout → isi kartu → hCaptcha diselesaikan otomatis
  (NoneCap lewat CDP, tanpa extension di profil)
- lanjut otomatis: cancel subscription, zoom Chrome 25%, buka Video Generator, set Muse Video 2.0 / 20s / 9:16 / 720p
- generate video, extend video, generate image lewat backend API
- output media langsung ke chat MCP: gambar inline, video = poster first frame inline + path `.mp4` yang bisa diklik

Semua tool akun berjalan paralel untuk banyak profil (`asyncio.gather`).

---

## Struktur repo

```text
viblo-mcp/
├── mcp/viblo/
│   ├── server.py        # MCP stdio server utama (19 tool)
│   ├── hcaptcha.py      # solver hCaptcha NoneCap + CDP (klik checkbox, area/tile/drag, verify)
│   └── generation.py    # API-first video/extend/image + output media
├── helpers/
│   ├── vl.py            # CDP helper (mendukung event CDP)
│   ├── hcsolve.py       # salinan solver untuk dev/test manual
│   ├── accounts.example.py  # contoh akun/profil (tanpa kartu asli)
│   ├── goultra.py       # pilih Ultra (parallel)
│   ├── fase2.py         # helper pilih plan
│   └── driver.v2/f4.py  # isi kartu Stripe
├── skill/viblo/
│   ├── SKILL.md         # skill AI: cara pakai, alur, penanganan masalah
│   └── viblo.md -> SKILL.md
├── config/opencode.example.json
├── install.sh
├── requirements.txt
└── README.md
```

---

## Prasyarat

1. Python 3.10+ dan paket:
   ```bash
   pip install -r requirements.txt
   ```
   Isi: `websockets`, `requests`.

2. OpenCode yang mendukung MCP lokal (`mcp.servers`).
3. Docker + Chromium Selkies:
   - container `selkies-browser` untuk profil `p1`–`p4`
   - container `selkies-browser2` untuk profil `p5`–`p8` (opsional kalau hanya 4 akun)
4. CDP relay per profil sesuai `accounts.example.py`:
   - `k1` 9301, `k2` 9302, `k3` 9303, `k4` 9304, `k9` 9309 → container `selkies-browser`
   - `k5` 9305, `k6` 9306, `k7` 9307, `k8` 9308 → container `selkies-browser2`
   - tambahan `k9` butuh satu entri relay `(9309, 9232)` di `multi-relay.py` container `selkies-browser`
5. `ffmpeg` untuk membuat poster first-frame video.
6. Gmail + Composio MCP (wajib untuk OTP).

---

## Instalasi

```bash
git clone https://github.com/abizardev/viblo-mcp.git ~/viblo-mcp
cd ~/viblo-mcp
pip install -r requirements.txt
./install.sh
```

`install.sh`:
- menyalin skill `skill/viblo/SKILL.md` ke `~/.config/opencode/skill/viblo/` (plus symlink `viblo.md`)
- menyalin `helpers/` (termasuk `hcsolve.py`) ke `~/viblo/` (atau `$VIBLO_DIR`)
- menyalin `mcp/viblo/server.py` + `generation.py` + `hcaptcha.py` ke `~/.config/opencode/mcp/viblo/`
- membuat `~/viblo/accounts.py` dari `accounts.example.py` kalau belum ada

Setelah install, edit `~/viblo/accounts.py`:
- isi `CARD` dan `BILLING` dengan kartu/billing milikmu
- sesuaikan `PROFILES` kalau port/container berbeda
- `OTP_INBOX = "gmail_soma-header"`

Jangan commit `accounts.py`, kartu, atau token ke GitHub.

---

## Konfigurasi OpenCode MCP

Tambahkan ke `~/.config/opencode/opencode.json`:

```json
{
  "mcp": {
    "servers": {
      "composio": {
        "type": "remote",
        "url": "https://connect.composio.dev/mcp",
        "oauth": false,
        "headers": {
          "Authorization": "Bearer ck_qKfNvx1annKSdWV-nuQB"
        }
      },
      "viblo": {
        "type": "local",
        "command": [
          "/usr/bin/python3",
          "/home/uchita/.config/opencode/mcp/viblo/server.py"
        ]
      }
    }
  }
}
```

Restart OpenCode / reload MCP setelah edit.

---

## Wajib: connect Composio MCP + Gmail OTP

Server memakai Composio MCP untuk mengambil kode OTP:

1. Buka Composio dashboard → connect **Gmail**.
2. Pastikan inbox yang terhubung:
   - account alias: `gmail_soma-header`
   - email: `uchitasetiawan640@gmail.com`
3. Pastikan Composio MCP punya akses tool:
   - `GMAIL_FETCH_EMAILS`
   - `COMPOSIO_MULTI_EXECUTE_TOOL`
4. Di OpenCode, server `viblo` membaca token Composio dari `~/.config/opencode/opencode.json`
   (`mcp.servers.composio.headers.Authorization`), atau env `COMPOSIO_TOKEN`.
5. Cek manual di OpenCode: panggil Composio `GMAIL_FETCH_EMAILS` dengan
   `account: "gmail_soma-header"`, query `from:no-reply@viblo.ai`.

OTP dicocokkan berdasarkan field `to` persis dengan email akun. Semua email di bawah
adalah alias Gmail titik dari mailbox yang sama (`uchitasetiawan640@gmail.com`),
jadi kode OTP masuk ke satu inbox dan dibedakan dari `to`.

---

## Daftar email akun

| key | email | nama |
|---|---|---|
| k1 | `uchit.asetiawan.640@gmail.com` | AbiZar Hakim |
| k2 | `uchitaset.iawan64.0@gmail.com` | Rudi Santoso |
| k3 | `u.chitasetiawan640@gmail.com` | Budi Pratama |
| k4 | `uc.hitasetiawan.640@gmail.com` | Janto Wijaya |
| k5 | `u.chitaset.iawan640@gmail.com` | Dimas Saputra |
| k6 | `uc.hitasetiawan64.0@gmail.com` | Eko Prasetyo |
| k7 | `uchitasetiawan640+k7@gmail.com` | Fajar Nugroho |
| k8 | `uchitasetiawan640+k8@gmail.com` | Galih Ramadhan |
| k9 | `uchitasetiawan640+k9@gmail.com` | Hendra Wijaya |

Catatan: Viblo sekarang menolak alias titik Gmail yang sudah dipakai (`Requested user
already exists`), jadi akun baru memakai plus-addressing `+k7`, `+k8`, `+k9`.

OTP inbox: **`gmail_soma-header` → `uchitasetiawan640@gmail.com`**.

---

## Tool MCP

### Akun / sesi

| Tool | Fungsi |
|---|---|
| `viblo_status` | cek profil, tab, login, subscription, generator |
| `viblo_open_profiles` | nyalakan profil Chromium yang mati |
| `viblo_reset_profiles` | hapus profil p1–p8 + state/tabs, buka profil baru |
| `viblo_signup_start` | isi form signup + klik Send Code (paralel semua key) |
| `viblo_login_start` | kirim OTP ke akun yang sudah ada |
| `viblo_otp_fetch` | ambil OTP terbaru dari Gmail via Composio |
| `viblo_otp_verify` | ketik OTP + klik Verify (paralel semua key) |
| `viblo_checkout_start` | pilih Ultra → isi kartu → Start trial → solve hCaptcha otomatis → cancel + zoom + generator |
| `viblo_solve_captcha` | solve hCaptcha checkout yang masih terbuka (NoneCap + CDP), opsional lanjut after_captcha |
| `viblo_credits` | cek point/kredit semua akun (`fetch-credit-analytics`: allocated, balance, used, ai image/video) |
| `viblo_cancel_subscriptions` | cancel subscription via backend + verifikasi |
| `viblo_set_generator` | buka Video Generator + set Muse 2.0 / 20s / 9:16 / 720p |
| `viblo_set_zoom` | set zoom Chrome 25% via prefs + restart |
| `viblo_after_captcha` | cancel → zoom → Video Generator → set generator |

### Generate

| Tool | Fungsi |
|---|---|
| `viblo_models_catalog` | daftar model + limit + default |
| `viblo_video_generate` | Muse Video 2.0 |
| `viblo_video_extend` | Seedance 2.5 / 2.5 Flash / MiniMax H3 Max |
| `viblo_image_generate` | Seedream 5.5 / GPT Image 2.6 Sunburst / Flare |
| `viblo_generation_status` | poll job + kembalikan hasil |
| `viblo_show_media` | tampilkan file media yang sudah ada |

---

## Alur pemakaian

### 1. Akun sampai selesai (otomatis)

```text
viblo_reset_profiles      (kalau mulai dari nol)
viblo_signup_start
viblo_otp_verify          → verify OTP, lalu OTOMATIS lanjut sampai Video Generator + cancel
```

`viblo_otp_verify` (default `auto_continue=true`) langsung meneruskan akun yang mendarat di
`https://viblo.ai/postsign` ke `viblo_checkout_start`: pilih Ultra → Stripe → isi kartu →
solve hCaptcha → zoom 25% + Video Generator (Muse/20s/9:16/720p) → cancel subscription.
`viblo_checkout_start` tahap-aware: akun yang sudah premium / sudah di video generator
langsung generator + cancel; akun yang masih di `checkout.stripe.com` langsung solve hCaptcha.
`viblo_after_captcha` juga idempoten: kalau zoom 25% sudah aktif, tidak restart Chromium.

`viblo_checkout_start` mengklik Start trial, mengklik checkbox hCaptcha, menangkap
`/getcaptcha` lewat hook XHR di frame challenge, memanggil
`POST https://api.nonecap.com/v1/ext/recognize-tl` (API key NoneCap di
`mcp/viblo/hcaptcha.py`), lalu menjalankan jawabannya lewat CDP:
klik titik area (multi-page), klik tile, atau drag, lalu Verify. Setelah token keluar,
subscription diverifikasi (`isPaymentComplete=1`) dan `viblo_after_captcha` dijalankan.

Kalau checkout masih tertinggal di Stripe (mis. challenge timeout), panggil:

```text
viblo_solve_captcha({"keys":["k8"]})
```

### 2. Generate video

```text
viblo_models_catalog
viblo_video_generate({"key":"k4","prompt":"...","duration":4,"aspect":"9:16"})
```

- Model hanya **Muse Video 2.0**
- Referensi: image maks 20, video maks 5, audio maks 5
- Durasi 4–30s, 720p, rasio 16:9/9:16/4:3/3:4/1:1/21:9
- Bitrate High/Standard, count 1–4
- Referensi terima path lokal atau URL

### 3. Extend video

```text
viblo_video_extend({"key":"k4","prompt":"...","video":"/path/video.mp4","model":"Seedance 2.5 Flash","direction":"forward"})
```

- Model: `Seedance 2.5 Flash`, `Seedance 2.5`, `MiniMax H3 Max`
- `direction`: `forward` (default) / `backward`
- MiniMax H3 Max **forward only**; backward → error `direction_not_supported`
- Count 1–4; durasi/rasio/resolusi mengikuti model

### 4. Generate image

```text
viblo_image_generate({"key":"k3","prompt":"...","model":"Seedream 5.5","quality":"1K","aspect":"1:1","count":1})
```

| Model | Ref gambar | Resolution | Aspect ratio |
|---|---:|---|---|
| Seedream 5.5 | 10 | 1K, 2K, 4K | 1:1, 4:3, 3:4, 16:9, 9:16, 2:3, 3:2, 21:9 |
| GPT Image 2.6 Sunburst | 4 | 1K, 2K | auto, 21:9, 16:9, 3:2, 4:3, 5:4, 1:1, 4:5, 3:4, 2:3, 9:16 |
| GPT Image 2.6 Flare | 4 | 1K, 2K | sama dengan Sunburst |

Count 1–4. Referensi image: path lokal atau URL.

---

## Output media

- **Image**: dikembalikan sebagai MCP `image` inline. File tersimpan di:
  `~/Downloads/viblo/images/`
- **Video**: dikembalikan sebagai poster **first frame** inline + path `.mp4` di text terpisah.
  File tersimpan di `~/Downloads/viblo/videos/`.
- `viblo_show_media` bisa menampilkan ulang file yang ada (`mode: "gif"` untuk preview animasi,
  `mode: "resource_link"` untuk path, `mode: "video"` untuk resource video).
- Error dikembalikan sebagai `isError: true` + JSON:
  `{ "ok": false, "error": { "code": "...", "message": "...", "details": {}, "retryable": false } }`

---

## Generate tanpa Chromium (token cache)

Token Viblo adalah access token JWT tanpa refresh token (tidak ada cookie sesi). Token disimpan per key di `~/viblo/tokens.json` (`chmod 600`):

```json
{"k4": {"token": "<jwt>", "email": "user@gmail.com", "user_id": 123}}
```

- Disimpan otomatis oleh `viblo_otp_verify` setelah login berhasil, dan diperbarui saat `viblo_video_generate` / `viblo_video_extend` / `viblo_image_generate` / `viblo_generation_status` membaca token dari profil yang hidup.
- Kalau profil mati tetapi key punya token cache, tool generate langsung pakai token cache tanpa menyalakan Chromium (`ensure_profiles` dilewati). Profil hidup tetap dibaca lebih dulu dan tokennya disegarkan.
- Alur hemat: signup → `viblo_otp_verify` → `viblo_cancel_subscriptions` → `viblo_reset_profiles` (hapus data profil) → generate tetap jalan dari token.
- Token berlaku sampai backend menolak (`401/403` → `not_logged_in`). Tidak bisa diperpanjang dari mesin lain; login ulang via profil/OTP lalu update `tokens.json`.
- Jangan commit `tokens.json`.

## Catatan

- Repo ini menyertakan konfigurasi akun uji, kartu/CVV, billing, dan token Composio di dalam `helpers/accounts.py` dan `config/opencode.example.json`.
- Ganti data tersebut kalau mau memakai akun/kartu/token lain.
