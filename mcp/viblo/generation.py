#!/usr/bin/env python3
"""Viblo generation helpers: video, extend video, image, download + inline MCP media.

API-first: token dibaca dari localStorage profil via CDP, lalu request ke
backend.viblo.ai dari Python. Browser hanya dipakai untuk login/profil/token.
"""
import asyncio
import base64
import json
import mimetypes
import os
import re
import subprocess
import sys
import time
import urllib.parse

import requests

VIBLO_DIR = os.environ.get("VIBLO_DIR", os.path.expanduser("~/viblo"))
sys.path.insert(0, VIBLO_DIR)
import vl  # noqa: E402
import accounts as ac  # noqa: E402

API_BASE = "https://backend.viblo.ai/api"
OUT_DIR = os.path.expanduser("~/Downloads/viblo")
JOB_FILE = os.path.join(VIBLO_DIR, "generations.json")
TOKENS_FILE = os.path.join(VIBLO_DIR, "tokens.json")

VIDEO_MODELS = {
    "muse-video-2": {
        "label": "Muse Video 2.0",
        "aliases": ["muse video 2.0", "muse video 2", "muse-video-2"],
        "refs": {"image": 20, "video": 5, "audio": 5},
        "aspects": ["16:9", "9:16", "4:3", "3:4", "1:1", "21:9"],
        "resolutions": ["720p"],
        "min_s": 4, "max_s": 30,
        "bitrates": ["High", "Standard"],
    },
}

EXTEND_MODELS = {
    "seedance-2-5-flash": {
        "label": "Seedance 2.5 Flash",
        "aliases": ["seedance 2.5 flash", "seedance-2-5-flash"],
        "aspects": ["adaptive", "16:9", "4:3", "1:1", "3:4", "9:16", "21:9"],
        "resolutions": ["480p", "720p"],
        "min_s": 4, "max_s": 30,
        "directions": ["forward", "backward"],
        "default_aspect": "adaptive", "default_res": "720p", "default_s": 4,
    },
    "seedance-2-5": {
        "label": "Seedance 2.5",
        "aliases": ["seedance 2.5", "seedance-2-5"],
        "aspects": ["auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"],
        "resolutions": ["480p", "720p", "1080p"],
        "min_s": 4, "max_s": 30,
        "directions": ["forward", "backward"],
        "default_aspect": "16:9", "default_res": "720p", "default_s": 4,
    },
    "minimax-h3-max": {
        "label": "MiniMax H3 Max",
        "aliases": ["minimax h3 max", "minimax-h3-max"],
        "aspects": ["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"],
        "resolutions": ["480P", "768P", "1080P"],
        "min_s": 5, "max_s": 15,
        "directions": ["forward"],  # UI tidak menawarkan backward untuk MiniMax
        "default_aspect": "16:9", "default_res": "768P", "default_s": 6,
    },
}

IMAGE_MODELS = {
    "seedream-5-5": {
        "label": "Seedream 5.5",
        "aliases": ["seedream 5.5", "sDream 5.5", "sdream 5.5", "seedream-5-5"],
        "refs": {"image": 10},
        "qualities": ["1K", "2K", "4K"],
        "aspects": ["1:1", "4:3", "3:4", "16:9", "9:16", "2:3", "3:2", "21:9"],
        "default_quality": "1K", "default_aspect": "1:1",
    },
    "gpt-image-2-6-sunburst": {
        "label": "GPT Image 2.6 Sunburst",
        "aliases": ["gpt image 2.6 sunburst", "gpt-image-2-6-sunburst", "gpt image sunburst"],
        "refs": {"image": 4},
        "qualities": ["1K", "2K"],
        "aspects": ["auto", "21:9", "16:9", "3:2", "4:3", "5:4", "1:1", "4:5", "3:4", "2:3", "9:16"],
        "default_quality": "1K", "default_aspect": "1:1",
    },
    "gpt-image-2-6-flare": {
        "label": "GPT Image 2.6 Flare",
        "aliases": ["gpt image 2.6 flare", "gpt-image-2-6-flare", "gpt image flare"],
        "refs": {"image": 4},
        "qualities": ["1K", "2K"],
        "aspects": ["auto", "21:9", "16:9", "3:2", "4:3", "5:4", "1:1", "4:5", "3:4", "2:3", "9:16"],
        "default_quality": "1K", "default_aspect": "1:1",
    },
}


class GenError(Exception):
    def __init__(self, code, message, details=None, retryable=False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.retryable = retryable


def error_result(code, message, details=None, retryable=False):
    payload = {"ok": False, "error": {"code": code, "message": message,
                                      "details": details or {},
                                      "retryable": retryable}}
    return {"_mcp_content": [{"type": "text",
                              "text": json.dumps(payload, ensure_ascii=False)}],
            "_mcp_is_error": True}


def text_result(obj):
    return {"_mcp_content": [{"type": "text",
                              "text": json.dumps(obj, ensure_ascii=False)}],
            "_mcp_is_error": False}


# ---------------------------------------------------------------------------
# auth from profile

READ_AUTH = """(()=>{
  try{
    let s={}; try{s=JSON.parse(localStorage.getItem('state')||'{}')}catch(e){}
    let a=s.auth||{}; let t=a.token; let u=a.user;
    const vt=localStorage.getItem('viblo_auth_token')||localStorage.getItem('viblo_token')||'';
    const vu=localStorage.getItem('viblo_user');
    if((!t||!u||!u.id)&&vt) t=vt;
    if((!u||!u.id)&&vu){try{u=JSON.parse(vu)}catch(e){}}
    if(typeof t!=='string') t='';
    return JSON.stringify({token:t||'',user:u||null,url:location.href});
  }catch(e){return JSON.stringify({token:'',user:null,url:location.href,err:String(e)});}
})()"""


async def _page(c):
    infos = (await c.call("Target.getTargets"))["targetInfos"]
    pages = [t for t in infos if t["type"] == "page"]
    if not pages:
        await c.call("Target.createTarget", url="about:blank")
        await asyncio.sleep(1)
        infos = (await c.call("Target.getTargets"))["targetInfos"]
        pages = [t for t in infos if t["type"] == "page"]
    for host in ("app.viblo.ai", "viblo.ai"):
        for p in pages:
            if host in p.get("url", ""):
                return p
    return pages[0]


# Token cache: access token Viblo (JWT tanpa refresh token) disimpan per key.
# Setelah token tersimpan, generate tetap jalan walau profil Chromium dimatikan/dihapus.

def load_tokens():
    try:
        with open(TOKENS_FILE) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_token(key, token, user=None):
    token = (token or "").strip()
    if not token:
        return
    user = user or {}
    data = load_tokens()
    data[key] = {"token": token, "email": user.get("email"),
                 "user_id": user.get("id")}
    tmp = TOKENS_FILE + ".tmp"
    os.makedirs(os.path.dirname(TOKENS_FILE), exist_ok=True)
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, TOKENS_FILE)


def cached_auth(key):
    entry = load_tokens().get(key)
    if isinstance(entry, dict):
        token = (entry.get("token") or "").strip()
        user = {"id": entry.get("user_id"), "email": entry.get("email")}
    elif isinstance(entry, str):
        token, user = entry.strip(), {}
    else:
        token, user = "", {}
    if not token:
        return None
    return {"key": key, "token": token, "user": user,
            "email": user.get("email"), "source": "cache"}


def has_token(key):
    return cached_auth(key) is not None


async def profile_auth(key):
    if key not in ac.PROFILES:
        raise GenError("unknown_profile", f"profil {key} tidak dikenal")
    err = None
    try:
        c = await vl.connect(ac.PROFILES[key]["cdp"])
    except Exception as e:
        c = None
        err = ("profile_offline", f"profil {key} belum nyala",
               {"key": key, "detail": str(e)})
    if c is not None:
        try:
            target = await _page(c)
            sid = await vl.attach(c, target["targetId"])
            js = vl.mk_js(c, sid)
            auth = json.loads(await js(READ_AUTH) or "{}")
            if not auth.get("token") or not (auth.get("user") or {}).get("id"):
                for url in ("https://viblo.ai/", "https://app.viblo.ai/"):
                    await c.call("Page.navigate", sid=sid, url=url)
                    await asyncio.sleep(6)
                    sid = await vl.attach(c, target["targetId"])
                    js = vl.mk_js(c, sid)
                    auth = json.loads(await js(READ_AUTH) or "{}")
                    if auth.get("token") and (auth.get("user") or {}).get("id"):
                        break
            token = (auth.get("token") or "").strip()
            if token.startswith('"') and token.endswith('"'):
                token = json.loads(token)
            user = auth.get("user") or {}
            if token and user.get("id"):
                save_token(key, token, user)
                return {"key": key, "token": token, "user": user,
                        "email": user.get("email"), "source": "profile"}
            err = ("not_logged_in",
                   f"profil {key} belum login ke Viblo; jalankan viblo_login_start/signup dulu",
                   {"key": key})
        finally:
            await c.ws.close()
    cached = cached_auth(key)
    if cached:
        return cached
    if err:
        raise GenError(*err)
    raise GenError("not_logged_in", f"profil {key} belum login ke Viblo", {"key": key})


# ---------------------------------------------------------------------------
# backend HTTP

def api_post(action, body, token, timeout=120):
    url = f"{API_BASE}/{action}"
    try:
        r = requests.post(url, json=body, timeout=timeout,
                          headers={"Content-Type": "application/json",
                                   "Authorization": token,
                                   "User-Agent": "Mozilla/5.0"})
    except Exception as e:
        raise GenError("network_error", f"request {action} gagal: {e}", retryable=True)
    try:
        data = r.json()
    except Exception:
        data = {"raw": r.text[:1000]}
    if r.status_code in (401, 403):
        raise GenError("not_logged_in", "token profil ditolak backend; login ulang",
                       {"action": action, "http": r.status_code, "response": data})
    if r.status_code >= 400:
        raise GenError("api_error", f"HTTP {r.status_code} dari {action}",
                       {"action": action, "http": r.status_code, "response": data},
                       retryable=r.status_code >= 500)
    if data.get("status") is False:
        msg = str(data.get("msg") or data.get("message") or "backend menolak request")
        lower = msg.lower()
        code = "generator_error"
        if "credit" in lower or "kredit" in lower or "insufficient" in lower or "balance" in lower:
            code = "insufficient_credits"
        elif "plan" in lower or "upgrade" in lower or "locked" in lower or "subscription" in lower:
            code = "plan_locked"
        raise GenError(code, msg, {"action": action, "response": data})
    return data


def api_upload(path_or_url, kind, token):
    if isinstance(path_or_url, str) and path_or_url.startswith(("http://", "https://")):
        return path_or_url
    path = path_or_url
    if isinstance(path, str) and path.startswith("file://"):
        path = urllib.parse.unquote(path[7:])
    path = os.path.expanduser(str(path))
    if not os.path.isfile(path):
        raise GenError("reference_not_found", f"file referensi tidak ada: {path}",
                       {"path": path})
    upload_type = {"image": "image", "video": "video", "audio": "music"}[kind]
    try:
        with open(path, "rb") as f:
            files = {"file": (os.path.basename(path), f,
                              mimetypes.guess_type(path)[0] or "application/octet-stream")}
            r = requests.post(f"{API_BASE}/upload-file", files=files,
                              data={"upload_type": upload_type},
                              headers={"Authorization": token,
                                       "User-Agent": "Mozilla/5.0"},
                              timeout=600)
    except Exception as e:
        raise GenError("upload_failed", f"upload referensi gagal: {e}",
                       {"path": path}, retryable=True)
    try:
        data = r.json()
    except Exception:
        data = {"raw": r.text[:1000]}
    if r.status_code >= 400 or data.get("status") is False:
        raise GenError("upload_failed",
                       str(data.get("msg") or f"upload HTTP {r.status_code}"),
                       {"path": path, "response": data}, retryable=r.status_code >= 500)
    d = data.get("data") or data
    url = (d.get("url") or d.get("fileUrl") or d.get("path")
           or d.get("mediaUrl") or d.get("location") or d.get("remoteUrl"))
    if not url and isinstance(d, dict):
        for k in ("file", "result"):
            v = d.get(k)
            if isinstance(v, dict):
                url = v.get("url") or v.get("path")
                if url:
                    break
    if not url:
        raise GenError("upload_failed", "upload tidak mengembalikan URL",
                       {"path": path, "response": data})
    if url.startswith("/"):
        url = "https://backend.viblo.ai" + url if not url.startswith("//") else "https:" + url
    return url


async def resolve_refs(items, kind, token):
    if not items:
        return []
    if isinstance(items, str):
        items = [items]
    if not isinstance(items, list):
        raise GenError("invalid_argument", f"referensi {kind} harus array path/URL")
    out = []
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise GenError("invalid_argument", f"referensi {kind} tidak valid")
        if item.startswith(("http://", "https://")):
            out.append(item)
        else:
            out.append(await asyncio.to_thread(api_upload, item, kind, token))
    return out


# ---------------------------------------------------------------------------
# validation

def pick_model(value, table, error_code="unsupported_model"):
    if value is None:
        value = next(iter(table))
    if value in table:
        return value, table[value]
    low = str(value).strip().lower()
    for code, cfg in table.items():
        if low == code.lower() or low == cfg["label"].lower() or low in [a.lower() for a in cfg.get("aliases", [])]:
            return code, cfg
    raise GenError(error_code,
                   f"model tidak didukung: {value}; pilihan: " +
                   ", ".join(f"{c['label']} ({k})" for k, c in table.items()),
                   {"allowed": list(table.keys())})


def norm_opt(value, allowed, name, code="invalid_argument", casefold=True):
    if value is None:
        return None
    s = str(value).strip()
    for a in allowed:
        if (s.lower() == str(a).lower()) if casefold else (s == str(a)):
            return a
    raise GenError(code, f"{name} tidak valid: {value}; pilihan: {allowed}",
                   {"allowed": allowed, "got": value})


def parse_duration(value, min_s, max_s, allow_auto=False):
    if value is None:
        raise GenError("invalid_argument", "duration wajib diisi")
    if isinstance(value, str) and value.strip().lower() == "auto" and allow_auto:
        return "auto"
    s = str(value).strip().lower()
    if s.endswith("s"):
        s = s[:-1]
    try:
        n = int(float(s))
    except Exception:
        raise GenError("invalid_argument", f"duration tidak valid: {value}")
    if n < min_s or n > max_s:
        raise GenError("invalid_argument", f"duration harus {min_s}-{max_s} detik",
                       {"min": min_s, "max": max_s, "got": value})
    return f"{n}s"


def validate_count(value, minimum=1, maximum=4):
    try:
        n = int(value)
    except Exception:
        raise GenError("invalid_argument", f"count tidak valid: {value}")
    if n < minimum or n > maximum:
        raise GenError("invalid_argument", f"count harus {minimum}-{maximum}",
                       {"min": minimum, "max": maximum, "got": value})
    return n


# ---------------------------------------------------------------------------
# job state / media

def load_jobs():
    try:
        return json.load(open(JOB_FILE))
    except Exception:
        return {}


def save_job(job_id, meta):
    jobs = load_jobs()
    jobs[str(job_id)] = meta
    tmp = JOB_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(jobs, f, indent=2)
    os.replace(tmp, JOB_FILE)


def get_job(job_id):
    return load_jobs().get(str(job_id))


def _uid_from_url(url):
    u = urllib.parse.urlparse(url)
    qs = urllib.parse.parse_qs(u.query)
    for k in ("id", "projectId"):
        if qs.get(k):
            return qs[k][0]
    m = re.search(r"/(\d+)(?:\.|$)", u.path)
    if m:
        return m.group(1)
    return None


def download_file(url, kind, model, job_id, index, token=None):
    out_kind = "videos" if kind == "video" else "images"
    d = os.path.join(OUT_DIR, out_kind)
    os.makedirs(d, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    safe_model = re.sub(r"[^A-Za-z0-9._-]+", "-", str(model))[:40]
    safe_id = re.sub(r"[^A-Za-z0-9._-]+", "-", str(job_id))[:30]
    url_path = urllib.parse.urlparse(url).path
    ext = os.path.splitext(url_path)[1].lower()
    if not ext or len(ext) > 6:
        ext = ".mp4" if kind == "video" else ".png"
    path = os.path.join(d, f"{stamp}-{safe_model}-{safe_id}-{index+1}{ext}")
    headers = {"User-Agent": "Mozilla/5.0"}
    res = requests.get(url, stream=True, timeout=300, headers=headers)
    if res.status_code in (401, 403) and token:
        res = requests.get(url, stream=True, timeout=300,
                           headers={**headers, "Authorization": token})
    if res.status_code >= 400:
        raise GenError("download_failed", f"download hasil gagal HTTP {res.status_code}",
                       {"url": url, "http": res.status_code}, retryable=True)
    ctype = (res.headers.get("content-type") or "").split(";")[0].strip()
    if ctype.startswith("image/") and kind != "image":
        # video URL kadang mengembalikan poster; biarkan ekstensi sesuai content-type
        pass
    with open(path, "wb") as f:
        for chunk in res.iter_content(1024 * 256):
            if chunk:
                f.write(chunk)
    if os.path.getsize(path) == 0:
        os.remove(path)
        raise GenError("download_failed", "file hasil kosong", {"url": url})
    return {"path": path, "mime": ctype or ("video/mp4" if kind == "video" else "image/png"),
            "url": url, "size": os.path.getsize(path)}


def make_poster(video_path):
    out = os.path.splitext(video_path)[0] + "-poster.jpg"
    cmd = ["ffmpeg", "-y", "-i", video_path, "-frames:v", "1",
           "-vf", "scale=1280:-2", "-q:v", "3", out]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=60)
        if r.returncode == 0 and os.path.isfile(out) and os.path.getsize(out) > 0:
            return out
    except Exception:
        pass
    return None

def media_result(kind, model, job_id, files, extra=None, text_prefix=None):
    contents = []
    meta = {"ok": True, "kind": kind, "model": model, "job_id": job_id,
            "files": [f["path"] for f in files]}
    if extra:
        meta.update(extra)
    for i, f in enumerate(files):
        mime = f.get("mime") or ("video/mp4" if kind == "video" else "image/png")
        if not mime.startswith("image/"):
            continue
        try:
            if f["size"] > 25 * 1024 * 1024:
                meta.setdefault("warnings", []).append(
                    f"file {f['path']} >25MB, tidak di-inline")
                continue
            b = open(f["path"], "rb").read()
            contents.append({"type": "image", "data": base64.b64encode(b).decode(),
                             "mimeType": mime})
        except Exception as e:
            meta.setdefault("warnings", []).append(f"gagal inline image: {e}")
    if kind == "video":
        posters = []
        for f in files:
            p = make_poster(f["path"])
            if p:
                posters.append(p)
                try:
                    b = open(p, "rb").read()
                    contents.append({"type": "image",
                                     "data": base64.b64encode(b).decode(),
                                     "mimeType": "image/jpeg"})
                except Exception as e:
                    meta.setdefault("warnings", []).append(f"gagal poster: {e}")
        meta["posters"] = posters
        meta["paths_text"] = "\n".join(f["path"] for f in files)
    txt = json.dumps(meta, ensure_ascii=False)
    if text_prefix:
        txt = text_prefix + "\n" + txt
    contents.append({"type": "text", "text": txt})
    if kind == "video":
        paths_txt = "\n".join(f["path"] for f in files)
        if paths_txt:
            contents.append({"type": "text", "text": paths_txt})
    return {"_mcp_content": contents, "_mcp_is_error": False}


# ---------------------------------------------------------------------------
# output extraction / polling

def _dicts(x):
    if isinstance(x, dict):
        yield x
        for v in x.values():
            yield from _dicts(v)
    elif isinstance(x, list):
        for v in x:
            yield from _dicts(v)


def _urls_from(obj, kind):
    urls = []
    if not isinstance(obj, dict):
        return urls
    if kind == "image":
        for d in _dicts(obj):
            for k in ("imagesAi",):
                arr = d.get(k)
                if isinstance(arr, list):
                    for it in sorted(arr, key=lambda x: (x.get("slotIndex") if isinstance(x, dict) else 0)):
                        if isinstance(it, dict) and it.get("url") and not it.get("isDeleted"):
                            urls.append(it["url"])
            if "outputUrls" in d:
                urls.extend(u for u in _flatten_urls(d.get("outputUrls")))
            if "outputUrl" in d and isinstance(d.get("outputUrl"), str):
                urls.append(d["outputUrl"])
            for k in ("imageSrc", "thumbnail", "url", "r2Output"):
                v = d.get(k)
                if isinstance(v, str) and v and v not in urls:
                    urls.append(v)
    else:
        for d in _dicts(obj):
            if "outputUrl" in d and isinstance(d.get("outputUrl"), str):
                urls.append(d["outputUrl"])
            for k in ("outputUrls",):
                urls.extend(u for u in _flatten_urls(d.get(k)))
            st = d.get("settings")
            if isinstance(st, dict):
                if isinstance(st.get("outputUrl"), str) and st.get("outputUrl"):
                    urls.append(st["outputUrl"])
                urls.extend(u for u in _flatten_urls(st.get("outputUrls")))
    seen = set()
    out = []
    for u in urls:
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def _flatten_urls(x):
    if isinstance(x, str):
        return [x] if x.startswith(("http://", "https://")) else []
    if isinstance(x, list):
        out = []
        for v in x:
            out.extend(_flatten_urls(v))
        return out
    if isinstance(x, dict):
        out = []
        for k in ("url", "outputUrl", "path"):
            if isinstance(x.get(k), str):
                out.append(x[k])
        return out
    return []


async def poll_video(token, job_id, wait_seconds=300, interval=5):
    deadline = time.time() + max(0, float(wait_seconds))
    last = None
    while True:
        data = api_post("fetch-video-extension-reference-by-id",
                        {"id": int(job_id) if str(job_id).isdigit() else job_id}, token)
        d = data.get("data")
        if isinstance(d, list):
            d = d[0] if d else {}
        if isinstance(d, dict):
            last = d
            status = str(d.get("status", "")).lower()
            urls = _urls_from(d, "video")
            err = d.get("errorMessage") or d.get("error")
            if status in ("2", "error", "failed") or (err and status not in ("0", "1", "generating", "done")):
                raise GenError("generator_error", str(err or "video generation failed"),
                               {"job_id": job_id, "item": d})
            if status in ("1", "done", "completed", "success", "ready") or urls:
                if urls:
                    return urls, d
                raise GenError("generator_error",
                               "video selesai tapi file hasil tidak tersedia",
                               {"job_id": job_id, "item": d})
        if time.time() >= deadline:
            raise GenError("generation_timeout",
                           f"video masih diproses setelah {wait_seconds}s; cek lagi nanti",
                           {"job_id": job_id, "status": "pending", "last": last},
                           retryable=True)
        await asyncio.sleep(interval)


async def poll_image(token, job_id, wait_seconds=180, interval=4):
    deadline = time.time() + max(0, float(wait_seconds))
    last = None
    while True:
        data = api_post("fetch-image-generator-by-id",
                        {"id": int(job_id) if str(job_id).isdigit() else job_id}, token)
        d = data.get("data")
        if isinstance(d, list):
            d = d[0] if d else {}
        if isinstance(d, dict):
            last = d
            status = str(d.get("status", "")).lower()
            urls = _urls_from(d, "image")
            err = d.get("errorMessage") or d.get("error")
            if status in ("2", "error", "failed") or err:
                raise GenError("generator_error", str(err or "image generation failed"),
                               {"job_id": job_id, "item": d})
            if status in ("1", "done", "completed", "success", "ready") or urls:
                if urls:
                    return urls, d
                if status in ("1", "done", "completed"):
                    raise GenError("generator_error",
                                   "image selesai tapi file hasil tidak tersedia",
                                   {"job_id": job_id, "item": d})
        if time.time() >= deadline:
            raise GenError("generation_timeout",
                           f"image masih diproses setelah {wait_seconds}s",
                           {"job_id": job_id, "status": "pending", "last": last},
                           retryable=True)
        await asyncio.sleep(interval)


# ---------------------------------------------------------------------------
# generation work

async def _prepare_refs(args, model_cfg, kind, token):
    # Terima images/videos/audios atau references {images,videos,audios}
    refs = args.get("references") if isinstance(args.get("references"), dict) else {}
    image_items = args.get("images") if "images" in args else refs.get("images")
    video_items = args.get("videos") if "videos" in args else refs.get("videos")
    audio_items = args.get("audios") if "audios" in args else refs.get("audios")
    out = {"images": [], "videos": [], "audios": []}
    limits = model_cfg.get("refs", {})
    for slot, items, key in (("images", image_items, "image"),
                             ("videos", video_items, "video"),
                             ("audios", audio_items, "audio")):
        n = len(items) if isinstance(items, list) else (0 if not items else 1)
        limit = limits.get(key, 0)
        if n > limit:
            raise GenError("too_many_references",
                           f"{key} referensi maks {limit}, diberi {n}",
                           {"type": key, "max": limit, "got": n})
        out[slot] = await resolve_refs(items, key, token) if items else []
    return out


async def video_generate(args):
    try:
        key = args.get("key") or args.get("profile")
        if not key:
            raise GenError("invalid_argument", "key profil wajib (mis. k1)")
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            raise GenError("invalid_argument", "prompt wajib diisi")
        model_code, cfg = pick_model(args.get("model"), VIDEO_MODELS)
        auth = await profile_auth(key)
        token = auth["token"]
        refs = await _prepare_refs(args, cfg, "video", token)
        duration = args.get("duration", 20)
        if isinstance(duration, (int, float)) or str(duration).isdigit():
            duration = parse_duration(duration, cfg["min_s"], cfg["max_s"])
        elif isinstance(duration, str) and duration.lower().endswith("s"):
            duration = parse_duration(duration, cfg["min_s"], cfg["max_s"])
        else:
            raise GenError("invalid_argument", f"duration tidak valid: {duration}")
        aspect = norm_opt(args.get("aspect") or "9:16", cfg["aspects"], "aspect")
        resolution = norm_opt(args.get("resolution") or "720p", cfg["resolutions"], "resolution")
        bitrate = norm_opt(args.get("bitrate") or "High", cfg["bitrates"], "bitrate")
        count = validate_count(args.get("count") or args.get("numberofvideo") or 1, 1, 4)

        payload = {
            "mode": "reference",
            "prompt": prompt,
            "model": model_code,
            "aspectRatio": aspect,
            "resolution": resolution,
            "duration": duration,
            "bitrate": bitrate,
            "name": prompt[:80],
            "numberofvideo": count,
        }
        if refs["images"]:
            payload["imageUrls"] = refs["images"]
        if refs["videos"]:
            payload["videoUrls"] = refs["videos"]
        if refs["audios"]:
            payload["audioUrls"] = refs["audios"]
        if isinstance(args.get("generate_audio"), bool):
            payload["generateAudio"] = args["generate_audio"]

        res = api_post("video-extension-reference-generate", payload, token)
        data = res.get("data") or {}
        job_id = data.get("id") or data.get("_id") or data.get("projectId")
        if not job_id:
            raise GenError("generator_error", "backend tidak mengembalikan job id",
                           {"response": res})
        save_job(job_id, {"kind": "video_generate", "key": key, "model": model_code,
                          "prompt": prompt, "duration": duration, "aspect": aspect,
                          "resolution": resolution, "count": count})
        wait = float(args.get("wait_seconds", 300))
        if wait <= 0:
            return text_result({"ok": True, "status": "pending", "job_id": job_id,
                                "key": key, "model": cfg["label"]})
        try:
            urls, item = await poll_video(token, job_id, wait)
        except GenError as e:
            if e.code == "generation_timeout":
                return text_result({"ok": True, "status": "pending", "job_id": job_id,
                                    "key": key, "model": cfg["label"],
                                    "message": e.message})
            raise
        files = []
        for i, url in enumerate(urls[:4]):
            files.append(await asyncio.to_thread(download_file, url, "video",
                                                 model_code, job_id, i, token))
        return media_result("video", cfg["label"], job_id, files,
                            extra={"key": key, "prompt": prompt, "duration": duration,
                                   "aspect": aspect, "resolution": resolution,
                                   "count": count,
                                   "credits": "estimate 2.5 cr/detik × duration × count"})
    except GenError as e:
        return error_result(e.code, e.message, e.details, e.retryable)
    except Exception as e:
        return error_result("generator_error", f"{type(e).__name__}: {e}")


async def video_extend(args):
    try:
        key = args.get("key") or args.get("profile")
        if not key:
            raise GenError("invalid_argument", "key profil wajib (mis. k1)")
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            raise GenError("invalid_argument", "prompt wajib diisi")
        model_code, cfg = pick_model(args.get("model"), EXTEND_MODELS)
        direction = norm_opt(args.get("direction") or "forward",
                             ["forward", "backward"], "direction")
        if direction not in cfg["directions"]:
            raise GenError("direction_not_supported",
                           f"model {cfg['label']} hanya mendukung direction: {cfg['directions']}",
                           {"model": cfg["label"], "direction": direction,
                            "allowed": cfg["directions"]})
        video = args.get("video") or args.get("video_url") or args.get("extend_from_video")
        if not video:
            raise GenError("invalid_argument", "video sumber extend wajib diisi")
        auth = await profile_auth(key)
        token = auth["token"]
        video_url = await asyncio.to_thread(api_upload, video, "video", token)
        duration = args.get("duration", cfg["default_s"])
        duration = parse_duration(duration, cfg["min_s"], cfg["max_s"])
        aspect = norm_opt(args.get("aspect") or cfg["default_aspect"], cfg["aspects"], "aspect")
        resolution = norm_opt(args.get("resolution") or cfg["default_res"],
                              cfg["resolutions"], "resolution")
        bitrate = norm_opt(args.get("bitrate") or "High", ["High", "Standard"], "bitrate")
        count = validate_count(args.get("count") or args.get("numberofvideo") or 1, 1, 4)
        payload = {
            "mode": "extend",
            "prompt": prompt,
            "model": model_code,
            "aspectRatio": aspect,
            "resolution": resolution,
            "duration": duration,
            "bitrate": bitrate,
            "name": prompt[:80],
            "videoUrl": video_url,
            "extendDirection": direction,
            "numberofvideo": count,
        }
        res = api_post("video-extension-reference-generate", payload, token)
        data = res.get("data") or {}
        job_id = data.get("id") or data.get("_id") or data.get("projectId")
        if not job_id:
            raise GenError("generator_error", "backend tidak mengembalikan job id",
                           {"response": res})
        save_job(job_id, {"kind": "video_extend", "key": key, "model": model_code,
                          "prompt": prompt, "direction": direction,
                          "duration": duration, "aspect": aspect,
                          "resolution": resolution, "count": count})
        wait = float(args.get("wait_seconds", 300))
        if wait <= 0:
            return text_result({"ok": True, "status": "pending", "job_id": job_id,
                                "key": key, "model": cfg["label"]})
        try:
            urls, item = await poll_video(token, job_id, wait)
        except GenError as e:
            if e.code == "generation_timeout":
                return text_result({"ok": True, "status": "pending", "job_id": job_id,
                                    "key": key, "model": cfg["label"],
                                    "message": e.message})
            raise
        files = []
        for i, url in enumerate(urls[:4]):
            files.append(await asyncio.to_thread(download_file, url, "video",
                                                 model_code, job_id, i, token))
        return media_result("video", cfg["label"], job_id, files,
                            extra={"key": key, "prompt": prompt, "direction": direction,
                                   "duration": duration, "aspect": aspect,
                                   "resolution": resolution, "count": count})
    except GenError as e:
        return error_result(e.code, e.message, e.details, e.retryable)
    except Exception as e:
        return error_result("generator_error", f"{type(e).__name__}: {e}")


async def image_generate(args):
    try:
        key = args.get("key") or args.get("profile")
        if not key:
            raise GenError("invalid_argument", "key profil wajib (mis. k1)")
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            raise GenError("invalid_argument", "prompt wajib diisi")
        model_code, cfg = pick_model(args.get("model"), IMAGE_MODELS)
        auth = await profile_auth(key)
        token = auth["token"]
        refs = await _prepare_refs(args, cfg, "image", token)
        if refs["videos"] or refs["audios"]:
            raise GenError("unsupported_reference_type",
                           "image generator model ini hanya menerima referensi gambar")
        quality = norm_opt(args.get("quality") or args.get("resolution") or cfg["default_quality"],
                           cfg["qualities"], "quality")
        aspect = norm_opt(args.get("aspect") or cfg["default_aspect"], cfg["aspects"], "aspect")
        count = validate_count(args.get("count") or args.get("numImages") or 1, 1, 4)
        payload = {
            "prompt": prompt,
            "model": model_code,
            "aspectRatio": aspect,
            "resolution": quality,
            "quality": "High",
            "numImages": count,
            "name": prompt[:80],
        }
        if refs["images"]:
            payload["image_urls"] = refs["images"]
        if args.get("output_format"):
            payload["output_format"] = str(args["output_format"]).lower()
        res = api_post("image-generator-ai-generate", payload, token)
        data = res.get("data") or {}
        job_id = data.get("id") or data.get("_id") or data.get("projectId")
        if not job_id and isinstance(data, str):
            job_id = data
        if not job_id:
            raise GenError("generator_error", "backend tidak mengembalikan job id",
                           {"response": res})
        save_job(job_id, {"kind": "image_generate", "key": key, "model": model_code,
                          "prompt": prompt, "quality": quality, "aspect": aspect,
                          "count": count})
        wait = float(args.get("wait_seconds", 180))
        if wait <= 0:
            return text_result({"ok": True, "status": "pending", "job_id": job_id,
                                "key": key, "model": cfg["label"]})
        urls, item = None, None
        # response kadang langsung selesai
        direct = _urls_from(data, "image") if isinstance(data, dict) else []
        if direct:
            urls = direct
        else:
            try:
                urls, item = await poll_image(token, job_id, wait)
            except GenError as e:
                if e.code == "generation_timeout":
                    return text_result({"ok": True, "status": "pending", "job_id": job_id,
                                        "key": key, "model": cfg["label"],
                                        "message": e.message})
                raise
        files = []
        for i, url in enumerate(urls[:count]):
            files.append(await asyncio.to_thread(download_file, url, "image",
                                                 model_code, job_id, i, token))
        return media_result("image", cfg["label"], job_id, files,
                            extra={"key": key, "prompt": prompt, "quality": quality,
                                   "aspect": aspect, "count": count})
    except GenError as e:
        return error_result(e.code, e.message, e.details, e.retryable)
    except Exception as e:
        return error_result("generator_error", f"{type(e).__name__}: {e}")


async def generation_status(args):
    try:
        job_id = args.get("job_id")
        key = args.get("key") or args.get("profile")
        if not job_id or not key:
            raise GenError("invalid_argument", "job_id dan key wajib diisi")
        job = get_job(job_id) or {}
        kind = job.get("kind") or args.get("kind")
        if not kind:
            raise GenError("invalid_argument",
                           "job tidak ada di cache; kirim kind (video_generate/video_extend/image_generate)")
        model = job.get("model")
        model_label = (VIDEO_MODELS.get(model) or EXTEND_MODELS.get(model) or
                       IMAGE_MODELS.get(model) or {}).get("label", model)
        # kalau hasil sudah pernah diunduh, tampilkan lagi
        files = []
        for p in job.get("files", []) if isinstance(job.get("files"), list) else []:
            if os.path.isfile(p):
                files.append({"path": p, "size": os.path.getsize(p),
                              "mime": "image/png" if kind == "image_generate" else "video/mp4"})
        if files and args.get("redisplay", True):
            return media_result("image" if kind == "image_generate" else "video",
                                model_label, job_id, files)
        auth = await profile_auth(key)
        token = auth["token"]
        wait = float(args.get("wait_seconds", 30))
        if kind == "image_generate":
            urls, item = await poll_image(token, job_id, wait)
            kind_out = "image"
        else:
            urls, item = await poll_video(token, job_id, wait)
            kind_out = "video"
        files = []
        for i, url in enumerate(urls[:4]):
            files.append(await asyncio.to_thread(download_file, url, kind_out,
                                                 model or kind_out, job_id, i, token))
        job["files"] = [f["path"] for f in files]
        save_job(job_id, job)
        return media_result(kind_out, model_label, job_id, files,
                            extra={"key": key, "status": "done"})
    except GenError as e:
        return error_result(e.code, e.message, e.details, e.retryable)
    except Exception as e:
        return error_result("generator_error", f"{type(e).__name__}: {e}")


def models_catalog(args):
    def strip_model(c):
        return {k: v for k, v in c.items() if k != "aliases"}
    out = {
        "ok": True,
        "video_generate": {k: strip_model(v) for k, v in VIDEO_MODELS.items()},
        "video_extend": {k: strip_model(v) for k, v in EXTEND_MODELS.items()},
        "image_generate": {k: strip_model(v) for k, v in IMAGE_MODELS.items()},
        "notes": {
            "video": "Muse Video 2.0 only; refs image 20/video 5/audio 5; duration 4-30; resolution 720p; UI count 1-4",
            "extend": "direction default forward; MiniMax H3 Max forward only",
            "image": "Seedream 5.5 refs 10, quality 1K/2K/4K; GPT Sunburst/Flare refs 4, quality 1K/2K; count 1-4",
        },
    }
    return text_result(out)


# ---------------------------------------------------------------------------
# Show existing media in chat

def _gif_preview(video_path, width=420, fps=10):
    out = os.path.splitext(video_path)[0] + "-preview.gif"
    palette = "/tmp/viblo_palette.png"
    try:
        subprocess.run(["ffmpeg", "-y", "-i", video_path, "-vf",
                        f"fps={fps},scale={width}:-2:flags=lanczos,palettegen=stats_mode=diff",
                        palette], capture_output=True, timeout=120, check=True)
        subprocess.run(["ffmpeg", "-y", "-i", video_path, "-i", palette, "-lavfi",
                        f"fps={fps},scale={width}:-2:flags=lanczos[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=3",
                        out], capture_output=True, timeout=120, check=True)
        if os.path.isfile(out) and os.path.getsize(out) > 0:
            return out
    except Exception:
        pass
    return None


async def show_media(args):
    try:
        path = args.get("path")
        key = args.get("key") or args.get("profile")
        job_id = args.get("job_id")
        if not path and job_id:
            job = get_job(job_id) or {}
            files = job.get("files") or []
            if files:
                path = files[0]
            elif key:
                # poll sekali dengan tempo pendek untuk mendapatkan file
                res = await generation_status({"key": key, "job_id": job_id,
                                               "wait_seconds": args.get("wait_seconds", 5)})
                if isinstance(res, dict) and res.get("_mcp_content"):
                    txt = res["_mcp_content"][-1].get("text", "")
                    try:
                        d = json.loads(txt)
                        if d.get("files"):
                            path = d["files"][0]
                    except Exception:
                        pass
        if not path:
            raise GenError("invalid_argument", "path atau job_id wajib diisi")
        path = os.path.expanduser(str(path))
        if not os.path.isfile(path):
            raise GenError("media_not_found", f"file tidak ada: {path}")
        ext = os.path.splitext(path)[1].lower()
        is_video = ext in (".mp4", ".webm", ".mov", ".mkv")
        mode = str(args.get("mode") or "video").lower()
        contents = []
        meta = {"ok": True, "path": path, "size": os.path.getsize(path)}
        if not is_video:
            mime = mimetypes.guess_type(path)[0] or "image/png"
            b = open(path, "rb").read()
            if mime.startswith("image/"):
                contents.append({"type": "image", "data": base64.b64encode(b).decode(),
                                 "mimeType": mime})
                meta["shown_as"] = "inline_image"
            else:
                contents.append({"type": "resource_link", "uri": "file://" + path,
                                 "name": os.path.basename(path), "mimeType": mime})
                meta["shown_as"] = "resource_link"
        else:
            if mode in ("gif", "preview", "image"):
                gif = await asyncio.to_thread(_gif_preview, path)
                if not gif:
                    raise GenError("preview_failed", "gagal membuat preview GIF")
                b = open(gif, "rb").read()
                contents.append({"type": "image", "data": base64.b64encode(b).decode(),
                                 "mimeType": "image/gif"})
                meta["shown_as"] = "animated_gif"
                meta["preview_path"] = gif
                meta["video_path"] = path
            elif mode == "resource_link":
                contents.append({"type": "resource_link", "uri": "file://" + path,
                                 "name": os.path.basename(path), "mimeType": "video/mp4"})
                meta["shown_as"] = "resource_link"
            else:
                b = open(path, "rb").read()
                contents.append({"type": "resource", "resource": {
                    "uri": "file://" + path, "mimeType": "video/mp4",
                    "blob": base64.b64encode(b).decode()}})
                meta["shown_as"] = "embedded_resource"
        contents.append({"type": "text", "text": json.dumps(meta, ensure_ascii=False)})
        return {"_mcp_content": contents, "_mcp_is_error": False}
    except GenError as e:
        return error_result(e.code, e.message, e.details, e.retryable)
    except Exception as e:
        return error_result("show_media_error", f"{type(e).__name__}: {e}")
