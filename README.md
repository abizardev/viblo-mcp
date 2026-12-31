# Viblo MCP (VBO MCP)

MCP server lokal untuk alur Viblo lengkap:

- pembuatan akun + OTP otomatis lewat Gmail/Composio
- pilih Ultra → Stripe checkout → berhenti di hCaptcha
- lanjut setelah hCaptcha: cancel subscription, zoom Chrome 25%, buka Video Generator, set Muse Video 2.0 / 20s / 9:16 / 720p
- generate video, extend video, generate image lewat backend API
- output media langsung ke chat MCP: gambar inline, video = poster first frame inline + path `.mp4` yang bisa diklik

Semua tool akun berjalan paralel untuk banyak profil (`asyncio.gather`).

---

## Struktur repo

```text
viblo-mcp/
├── mcp/viblo/
│   ├── server.py        # MCP stdio server utama (18 tool)
│   └── generation.py    # API-first video/extend/image + output media
├── helpers/
│   ├── vl.py            # CDP helper
│   ├── accounts.example.py  # contoh akun/profil (tanpa kartu asli)
│   ├── goultra.py       # pilih Ultra (parallel)
│   ├── fase2.py         # helper pilih plan
│   └── driver.v2/f4.py  # isi kartu Stripe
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
   - `k1` 9301, `k2` 9302, `k3` 9303, `k4` 9304 → container `selkies-browser`
   - `k5` 9305, `k6` 9306, `k7` 9307, `k8` 9308 → container `selkies-browser2`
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
- menyalin `helpers/` ke `~/viblo/` (atau `$VIBLO_DIR`)
- menyalin `mcp/viblo/server.py` + `generation.py` ke `~/.config/opencode/mcp/viblo/`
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
          "Authorization": "Bearer YOUR_COMPOSIO_API_KEY"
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
| k5 | `uchit.asetiawan.6.4.0@gmail.com` | Dimas Saputra |
| k6 | `uchit.asetiawan64.0@gmail.com` | Eko Prasetyo |
| k7 | `uchita.setiawan6.4.0@gmail.com` | Fajar Nugroho |
| k8 | `uc.hitasetiawan.6.40@gmail.com` | Galih Ramadhan |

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
| `viblo_checkout_start` | pilih Ultra → isi kartu → Start trial → STOP di hCaptcha |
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

### 1. Akun sampai hCaptcha

```text
viblo_reset_profiles      (kalau mulai dari nol)
viblo_signup_start
viblo_otp_fetch
viblo_otp_verify
viblo_checkout_start      → BERHENTI di hCaptcha
```

Operator menyelesaikan hCaptcha di tab Stripe, lalu:

```text
viblo_after_captcha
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

## Catatan keamanan

- Jangan commit `~/viblo/accounts.py` asli (kartu, billing, token).
- Jangan commit API key Composio; simpan di config OpenCode lokal atau env.
- Repo ini hanya berisi kode + contoh akun dengan kartu placeholder.
- Stripe checkout memakai kartu yang kamu isi sendiri di `accounts.py`.
