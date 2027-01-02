#!/usr/bin/env python3
"""Viblo MCP server: signup, OTP, checkout-until-hCaptcha, cancel, generator, zoom.

Workflow:
  1. viblo_reset_profiles / viblo_open_profiles
  2. viblo_signup_start (or login_start) -> viblo_otp_fetch -> viblo_otp_verify
  3. viblo_checkout_start -> berhenti di hCaptcha (operator menyelesaikannya)
  4. viblo_after_captcha -> cancel, zoom Chrome, buka Video Generator, set Muse/20s/9:16

Server MCP stdio: JSON-RPC per baris (newline-delimited), tanpa dependency MCP SDK.
"""
import asyncio
import glob
import importlib
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

VIBLO_DIR = os.environ.get("VIBLO_DIR", os.path.expanduser("~/viblo"))
sys.path.insert(0, VIBLO_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vl  # noqa: E402
import accounts as ac  # noqa: E402
import generation as vgen  # noqa: E402
import hcaptcha as hcap  # noqa: E402

DOCKER = "selkies-browser"
PROFILE_DATA = {
    "k1": ("p1", 9222),
    "k2": ("p2", 9224),
    "k3": ("p3", 9225),
    "k4": ("p4", 9226),
    "k5": ("p5", 9228),
    "k6": ("p6", 9229),
    "k7": ("p7", 9230),
    "k8": ("p8", 9231),
    "k9": ("p9", 9232),
}
ALL_KEYS = ["k1", "k2", "k3", "k4", "k5", "k6", "k7", "k8", "k9"]
PROFILE_CONTAINER = {
    "k1": "selkies-browser", "k2": "selkies-browser", "k3": "selkies-browser", "k4": "selkies-browser",
    "k5": "selkies-browser2", "k6": "selkies-browser2", "k7": "selkies-browser2", "k8": "selkies-browser2",
    "k9": "selkies-browser",
}
CONTAINERS = ["selkies-browser", "selkies-browser2"]

SIGNUP_URL = "https://viblo.ai/signup.html"
SIGNIN_URL = "https://viblo.ai/signin"
APP_URL = "https://app.viblo.ai/"
VIBLO_URL = "https://viblo.ai/"
VIDEO_GEN_PATH = "/video-generator"

MODEL_DEFAULT = "Muse Video 2.0"
SECONDS_DEFAULT = 20
RATIO_DEFAULT = "9:16"
RESOLUTION_DEFAULT = "720p"
MUSE_MIN, MUSE_MAX = 4, 30
ZOOM_HOSTS = ["app.viblo.ai", "viblo.ai", "checkout.stripe.com", "hcaptcha.com"]
ZOOM_DEFAULT_PERCENT = 25

COMPOSIO_URL = "https://connect.composio.dev/mcp"
COMPOSIO_CONFIG = os.path.expanduser("~/.config/opencode/opencode.json")
COMPOSIO_ACCOUNT = ac.OTP_INBOX

STATE_FILE = os.path.join(VIBLO_DIR, "state.json")
TABS_FILE = os.path.join(VIBLO_DIR, "tabs.json")


# ---------------------------------------------------------------------------
# small sync helpers

def cdp_url(key):
    return ac.PROFILES[key]["cdp"]


def cdp_alive(key):
    try:
        urllib.request.urlopen(cdp_url(key) + "/json/version", timeout=3).read()
        return True
    except Exception:
        return False


def docker_exec(args, timeout=60, container=DOCKER):
    return subprocess.run(
        ["docker", "exec", container] + args,
        capture_output=True, text=True, timeout=timeout,
    )


def docker_ps_lines(container=DOCKER):
    r = docker_exec(["ps", "-eo", "pid,args"], container=container)
    return r.stdout.splitlines() if r.returncode == 0 else []


def ensure_relay(container=DOCKER):
    lines = docker_ps_lines(container)
    if any("python3 /config/multi-relay.py" in ln for ln in lines):
        return
    subprocess.run(
        ["docker", "exec", "-d", container, "bash", "-lc",
         "nohup python3 /config/multi-relay.py >/tmp/relay.log 2>&1 &"],
        check=False,
    )
    time.sleep(1.2)


def ensure_profiles(keys=None):
    keys = keys or ALL_KEYS
    for container in {PROFILE_CONTAINER[k] for k in keys}:
        ensure_relay(container)
    launched = []
    for key in keys:
        if cdp_alive(key):
            continue
        name, port = PROFILE_DATA[key]
        container = PROFILE_CONTAINER[key]
        subprocess.run(
            ["docker", "exec", "-d", container, "bash",
             "/config/launch-one.sh", f"/config/profiles/{name}", str(port)],
            check=False,
        )
        launched.append(key)
    if launched:
        deadline = time.time() + 30
        while time.time() < deadline:
            if all(cdp_alive(k) for k in keys):
                break
            time.sleep(1)
    return {k: cdp_alive(k) for k in keys}


def kill_profiles(keys=None):
    keys = keys or ALL_KEYS
    groups = {}
    for key in keys:
        groups.setdefault(PROFILE_CONTAINER[key], set()).add(PROFILE_DATA[key][0])
    total = 0
    for container, names in groups.items():
        pids = []
        for ln in docker_ps_lines(container):
            parts = ln.strip().split(None, 1)
            if len(parts) != 2:
                continue
            pid, args = parts
            if "chromium" not in args:
                continue
            if any(f"user-data-dir=/config/profiles/{n}" in args for n in names):
                pids.append(pid)
        if pids:
            docker_exec(["kill", "-9"] + pids, timeout=30, container=container)
            total += len(pids)
    if total:
        time.sleep(2)
    return total


def reset_tabs_state(keys=None):
    keys = keys or ALL_KEYS
    if set(keys) == set(ALL_KEYS):
        for p in (STATE_FILE, TABS_FILE):
            if os.path.exists(p):
                os.remove(p)
        return
    for p in (STATE_FILE, TABS_FILE):
        if not os.path.exists(p):
            continue
        try:
            d = json.load(open(p))
        except Exception:
            continue
        for k in keys:
            d.pop(k, None)
        with open(p, "w") as f:
            json.dump(d, f, indent=2)


def update_account_emails(emails):
    """Update ACCOUNTS[*].email di accounts.py supaya script lain ikut memakai."""
    if not emails:
        return
    if isinstance(emails, dict):
        mapping = {str(k): str(v) for k, v in emails.items() if str(k) in ALL_KEYS}
    elif isinstance(emails, list):
        mapping = {k: str(e) for k, e in zip(ALL_KEYS, emails) if e}
    else:
        return
    path = os.path.join(VIBLO_DIR, "accounts.py")
    src = open(path).read()
    for key, email in mapping.items():
        pat = re.compile(r'(\{"key":\s*"%s",\s*"email":\s*)"[^"]*"' % re.escape(key))
        src = pat.sub(lambda m: m.group(1) + json.dumps(email), src, count=1)
    open(path, "w").write(src)
    importlib.reload(ac)


def accounts_list():
    importlib.reload(ac)
    return [dict(a) for a in ac.ACCOUNTS]


async def gather_keys(keys, fn):
    async def one(k):
        try:
            return k, await fn(k)
        except Exception as e:
            return k, {"error": f"{type(e).__name__}: {e}"}
    results = await asyncio.gather(*(one(k) for k in keys))
    return {k: v for k, v in results}


def account_by_key(key):
    return next(a for a in accounts_list() if a["key"] == key)


def set_state(key, **fields):
    try:
        vl.patch_state(key, **fields)
    except Exception:
        pass


def iso_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_tab(key, target_id):
    try:
        tabs = json.load(open(TABS_FILE))
    except Exception:
        tabs = {}
    tabs[key] = {"email": account_by_key(key)["email"], "targetId": target_id,
                 "cdp": cdp_url(key)}
    with open(TABS_FILE, "w") as f:
        json.dump(tabs, f, indent=2)


# ---------------------------------------------------------------------------
# CDP helpers

async def page_session(c, prefer_hosts=("app.viblo.ai", "viblo.ai")):
    infos = (await c.call("Target.getTargets"))["targetInfos"]
    pages = [t for t in infos if t["type"] == "page"]
    if not pages:
        await c.call("Target.createTarget", url="about:blank")
        await asyncio.sleep(1)
        infos = (await c.call("Target.getTargets"))["targetInfos"]
        pages = [t for t in infos if t["type"] == "page"]
    target = None
    for host in prefer_hosts:
        for p in pages:
            if host in p.get("url", ""):
                target = p
                break
        if target:
            break
    if not target:
        target = pages[0]
    sid = await vl.attach(c, target["targetId"])
    js = vl.mk_js(c, sid)
    return target, sid, js


async def mouse_click(c, sid, x, y):
    for t in ("mouseMoved", "mousePressed", "mouseReleased"):
        await c.call("Input.dispatchMouseEvent", sid=sid, type=t, x=x, y=y,
                     button="left", clickCount=1)
        await asyncio.sleep(0.08)


async def navigate(c, target, sid, url, wait=8):
    await c.call("Page.navigate", sid=sid, url=url)
    await asyncio.sleep(wait)
    sid = await vl.attach(c, target["targetId"])
    js = vl.mk_js(c, sid)
    return sid, js


READ_AUTH = """(()=>{
  try{
    let s={}; try{s=JSON.parse(localStorage.getItem('state')||'{}')}catch(e){}
    let a=s.auth||{}; let t=a.token; let u=a.user;
    const vt=localStorage.getItem('viblo_auth_token')||localStorage.getItem('viblo_token')||'';
    const vu=localStorage.getItem('viblo_user');
    if((!t||!u||!u.id)&&vt) t=vt;
    if((!u||!u.id)&&vu){try{u=JSON.parse(vu)}catch(e){}}
    if(typeof t!=='string') t='';
    return JSON.stringify({token:t||'',user:u||null});
  }catch(e){return JSON.stringify({token:'',user:null,err:String(e)});}
})()"""

SET_APP_AUTH = """(()=>{
  const tok=%s, raw=%s;
  const u=JSON.parse(raw);
  let prev={}; try{prev=JSON.parse(localStorage.getItem('state')||'{}')}catch(e){}
  prev.auth={token:tok,isAuthenticated:true,user:u};
  localStorage.setItem('state',JSON.stringify(prev));
  localStorage.setItem('persist:auth',JSON.stringify({token:tok,user:raw,
    _persist:JSON.stringify({version:-1,rehydrated:true})}));
  return 'set';
})()"""

FETCH_USER_JS = """(async()=>{
  const tok=%s, uid=%s;
  try{
    const r=await fetch('https://backend.viblo.ai/api/fetch-user',{
      method:'POST',headers:{'Content-Type':'application/json','Authorization':tok},
      body:JSON.stringify({user_id:uid})});
    const j=await r.json().catch(()=>({})); const d=j.data||j;
    return JSON.stringify({http:r.status,email:d.email,membership:d.membership,
      pay:d.isPaymentComplete,cancel:d.isCancelled,sub:d.subscriptionId,
      end:d.subscription_end});
  }catch(e){return JSON.stringify({err:String(e)})}
})()"""

CANCEL_JS = """(async()=>{
  const tok=%s, uid=%s;
  try{
    const r=await fetch('https://backend.viblo.ai/api/cancel-user-subscription',{
      method:'POST',headers:{'Content-Type':'application/json','Authorization':tok},
      body:JSON.stringify({user_id:uid})});
    const j=await r.json().catch(()=>({}));
    const r2=await fetch('https://backend.viblo.ai/api/fetch-user',{
      method:'POST',headers:{'Content-Type':'application/json','Authorization':tok},
      body:JSON.stringify({user_id:uid})});
    const j2=await r2.json().catch(()=>({})); const d=j2.data||j2;
    return JSON.stringify({http:r.status,cancelResponse:j,email:d.email,
      membership:d.membership,pay:d.isPaymentComplete,cancel:d.isCancelled,
      sub:d.subscriptionId,end:d.subscription_end});
  }catch(e){return JSON.stringify({err:String(e)})}
})()"""


async def get_current_page(c):
    infos = (await c.call("Target.getTargets"))["targetInfos"]
    pages = [t for t in infos if t["type"] == "page"]
    return pages


# ---------------------------------------------------------------------------
# Profiles lifecycle

async def tool_reset_profiles(args):
    keys = args.get("keys") or ALL_KEYS
    if args.get("emails"):
        update_account_emails(args["emails"])
    killed = kill_profiles(keys)
    for key in keys:
        name, _ = PROFILE_DATA[key]
        container = PROFILE_CONTAINER[key]
        docker_exec(["rm", "-rf", f"/config/profiles/{name}"], container=container)
        docker_exec(["mkdir", "-p", f"/config/profiles/{name}"], container=container)
    reset_tabs_state(keys)
    alive = ensure_profiles(keys)
    return {"killed": killed, "profiles": alive,
            "tabs": {k: "about:blank" if alive.get(k) else "offline" for k in keys}}


async def tool_open_profiles(args):
    keys = args.get("keys") or ALL_KEYS
    if args.get("emails"):
        update_account_emails(args["emails"])
    alive = ensure_profiles(keys)
    return {"profiles": alive}


# ---------------------------------------------------------------------------
# Signup / login / OTP

FILL_SIGNUP = """(()=>{
  const email=%s;
  const set=(el,v)=>{const s=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
    s.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}));
    el.dispatchEvent(new Event('change',{bubbles:true}));};
  const f=document.getElementById('firstNameInput');
  const l=document.getElementById('lastNameInput');
  const e=document.getElementById('signupEmailInput');
  if(!e)return 'missing-input';
  if(f&&l){const s=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
    s.call(f,%s);f.dispatchEvent(new Event('input',{bubbles:true}));
    s.call(l,%s);l.dispatchEvent(new Event('input',{bubbles:true}));}
  set(e,email);
  return JSON.stringify({f:f?f.value:null,l:l?l.value:null,e:e.value});
})()"""

FILL_LOGIN = """(()=>{
  const el=document.getElementById('emailInput');
  if(!el)return 'missing-input';
  const s=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
  s.call(el,%s);
  el.dispatchEvent(new Event('input',{bubbles:true}));
  el.dispatchEvent(new Event('change',{bubbles:true}));
  return el.value;
})()"""

CLICK_SEND_CODE = """(()=>{
  const b=[...document.querySelectorAll('button')].find(x=>/Send Code/i.test(x.innerText||''));
  if(!b)return 'no-btn';
  if(b.disabled)return 'disabled';
  b.click();return 'clicked';
})()"""

CLICK_CONTINUE = """(()=>{
  const b=[...document.querySelectorAll('button')].find(x=>/^\\s*Continue\\s*$/i.test(x.innerText||''));
  if(!b)return 'no-btn';
  if(b.disabled)return 'disabled';
  b.click();return 'clicked';
})()"""

OTP_INPUTS = """(()=>{
  const boxes=[...document.querySelectorAll('input')].filter(i=>i.maxLength===1);
  return JSON.stringify({count:boxes.length, visible:boxes.some(b=>b.offsetParent!==null)});
})()"""


async def wait_signup_state(js, tries=10):
    last = {}
    for _ in range(tries):
        await asyncio.sleep(1)
        otp = json.loads(await js(OTP_INPUTS) or "{}")
        body = await js("document.body.innerText.replace(/\\s+/g,' ')") or ""
        err = ""
        m = re.search(r"Signup Error\s*(.{0,160}?)(?:OK|$)", body)
        if m:
            err = m.group(1).strip()
        if otp.get("visible") or err:
            last = {"otp": otp, "error": err}
            break
        last = {"otp": otp, "error": err}
    return last


async def signup_one(key, alive):
    if not alive.get(key):
        return {"error": "profile offline"}
    a = account_by_key(key)
    first, _, last = a["name"].partition(" ")
    c = await vl.connect(cdp_url(key))
    try:
        target, sid, js = await page_session(c, ("viblo.ai",))
        sid, js = await navigate(c, target, sid, SIGNUP_URL, wait=8)
        url = await js("location.href") or ""
        if "signup" not in url:
            sid, js = await navigate(c, target, sid, SIGNUP_URL, wait=7)
        filled = await js(FILL_SIGNUP % (json.dumps(a["email"]),
                                        json.dumps(first), json.dumps(last)))
        await asyncio.sleep(1.2)
        requested_at = iso_now()
        sent = await js(CLICK_SEND_CODE)
        st = await wait_signup_state(js)
        set_state(key, stage="otp-sent" if st.get("otp", {}).get("visible") else "signup-failed",
                  otp_requested_at=requested_at, email_sent=True)
        write_tab(key, target["targetId"])
        return {"email": a["email"], "filled": filled, "sent": sent,
                "otp_visible": bool(st.get("otp", {}).get("visible")),
                "error": st.get("error") or ""}
    finally:
        await c.ws.close()


async def tool_signup_start(args):
    keys = args.get("keys") or ALL_KEYS
    if args.get("emails"):
        update_account_emails(args["emails"])
    alive = ensure_profiles(keys)
    return await gather_keys(keys, lambda k: signup_one(k, alive))


async def login_one(key, alive):
    if not alive.get(key):
        return {"error": "profile offline"}
    a = account_by_key(key)
    c = await vl.connect(cdp_url(key))
    try:
        target, sid, js = await page_session(c, ("viblo.ai",))
        sid, js = await navigate(c, target, sid, SIGNIN_URL, wait=7)
        filled = await js(FILL_LOGIN % json.dumps(a["email"]))
        await asyncio.sleep(1.2)
        requested_at = iso_now()
        sent = await js(CLICK_CONTINUE)
        await asyncio.sleep(4)
        otp = json.loads(await js(OTP_INPUTS) or "{}")
        body = await js("document.body.innerText.replace(/\\s+/g,' ')") or ""
        err = ""
        if "Signup Error" in body or "not found" in body.lower():
            err = body[:180]
        set_state(key, stage="otp-sent" if otp.get("visible") else "login-failed",
                  otp_requested_at=requested_at)
        write_tab(key, target["targetId"])
        return {"email": a["email"], "filled": filled, "sent": sent,
                "otp_visible": bool(otp.get("visible")), "error": err}
    finally:
        await c.ws.close()


async def tool_login_start(args):
    keys = args.get("keys") or ALL_KEYS
    if args.get("emails"):
        update_account_emails(args["emails"])
    alive = ensure_profiles(keys)
    return await gather_keys(keys, lambda k: login_one(k, alive))


# ---------------------------------------------------------------------------
# Composio Gmail OTP fetch

def composio_token():
    try:
        d = json.load(open(COMPOSIO_CONFIG))
        auth = d.get("mcp", {}).get("servers", {}).get("composio", {}).get("headers", {}).get("Authorization", "")
        if auth.startswith("Bearer "):
            return auth.split(" ", 1)[1]
    except Exception:
        pass
    return os.environ.get("COMPOSIO_TOKEN", "")


def composio_call_tool(name, arguments):
    tok = composio_token()
    payload = {"jsonrpc": "2.0", "id": 991,
               "method": "tools/call",
               "params": {"name": name, "arguments": arguments}}
    req = urllib.request.Request(
        COMPOSIO_URL, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "Accept": "application/json, text/event-stream",
                 "Authorization": f"Bearer {tok}"},
    )
    with urllib.request.urlopen(req, timeout=90) as r:
        raw = r.read().decode(errors="replace")
    for line in raw.splitlines():
        if not line.startswith("data: "):
            continue
        try:
            msg = json.loads(line[6:])
        except Exception:
            continue
        if msg.get("id") != 991:
            continue
        if "error" in msg:
            raise RuntimeError(str(msg["error"]))
        res = msg.get("result", {})
        texts = [c.get("text", "") for c in res.get("content", []) if c.get("type") == "text"]
        txt = "\n".join(texts)
        try:
            return json.loads(txt)
        except Exception:
            return {"raw": txt}
    raise RuntimeError("Composio MCP returned no result")


def gmail_viblo_messages(max_results=10):
    data = composio_call_tool("COMPOSIO_MULTI_EXECUTE_TOOL", {
        "tools": [{
            "tool_slug": "GMAIL_FETCH_EMAILS",
            "arguments": {"query": "from:no-reply@viblo.ai", "max_results": max_results,
                          "verbose": True, "include_payload": True},
            "account": COMPOSIO_ACCOUNT,
        }],
        "thought": "fetch Viblo OTP from Gmail",
        "sync_response_to_workbench": False,
        "current_step": "FETCHING_OTP",
        "current_step_metric": "1/1",
    })
    msgs = []
    for res in data.get("data", {}).get("results", []):
        resp = res.get("response", {})
        body = resp.get("data") or resp.get("data_preview") or {}
        msgs.extend(body.get("messages", []))
    return msgs


def latest_code_for(email, since=None, wait_seconds=0, max_results=10):
    email_l = email.lower()
    deadline = time.time() + max(0, wait_seconds)
    while True:
        try:
            msgs = gmail_viblo_messages(max_results)
        except Exception as e:
            if time.time() >= deadline:
                return {"email": email, "code": None, "error": str(e)}
            time.sleep(3)
            continue
        matched = []
        for m in msgs:
            to = (m.get("to") or "").strip().lower()
            if to != email_l:
                continue
            ts = m.get("messageTimestamp") or ""
            if since and ts < since:
                continue
            body = (m.get("subject") or "") + " " + (m.get("messageText") or "")
            mm = re.search(r"\b(\d{6})\b", body)
            if mm:
                matched.append((ts, mm.group(1), m))
        if matched:
            matched.sort(key=lambda x: x[0], reverse=True)
            ts, code, m = matched[0]
            return {"email": email, "code": code, "timestamp": ts,
                    "subject": m.get("subject", "")}
        if time.time() >= deadline:
            return {"email": email, "code": None}
        time.sleep(3)


def fetch_otps_for_keys(keys, since_override=None, wait_seconds=0):
    st = vl.load_state()
    entries = {}
    for key in keys:
        email = account_by_key(key)["email"]
        since = since_override
        if since is None:
            since = st.get(key, {}).get("otp_requested_at")
        entries[key] = {"email": email, "since": since}
    deadline = time.time() + max(0, wait_seconds)
    out = {}
    while True:
        try:
            msgs = gmail_viblo_messages(10)
        except Exception as e:
            msgs = None
            if time.time() >= deadline:
                return {k: {"key": k, "email": v["email"], "code": None,
                            "error": str(e)} for k, v in entries.items()}
        if msgs is not None:
            for key, info in entries.items():
                if key in out and out[key].get("code"):
                    continue
                email_l = info["email"].lower()
                matched = []
                for m in msgs:
                    if (m.get("to") or "").strip().lower() != email_l:
                        continue
                    ts = m.get("messageTimestamp") or ""
                    if info.get("since") and ts < info["since"]:
                        continue
                    body = (m.get("subject") or "") + " " + (m.get("messageText") or "")
                    mm = re.search(r"\b(\d{6})\b", body)
                    if mm:
                        matched.append((ts, mm.group(1), m))
                if matched:
                    matched.sort(key=lambda x: x[0], reverse=True)
                    ts, code, m = matched[0]
                    out[key] = {"key": key, "email": info["email"], "code": code,
                                "timestamp": ts, "subject": m.get("subject", "")}
            if all(out.get(k, {}).get("code") for k in keys):
                return {k: out[k] for k in keys}
        if time.time() >= deadline:
            return {k: out.get(k) or {"key": k, "email": entries[k]["email"], "code": None}
                    for k in keys}
        time.sleep(3)


async def tool_otp_fetch(args):
    keys = args.get("keys") or ALL_KEYS
    if args.get("emails"):
        update_account_emails(args["emails"])
    since = args.get("since")
    wait_seconds = int(args.get("wait_seconds", 20))
    out = await asyncio.to_thread(fetch_otps_for_keys, keys, since, wait_seconds)
    return out


# ---------------------------------------------------------------------------
# OTP verify

FOCUS_OTP = """(()=>{
  const b=[...document.querySelectorAll('input')].filter(i=>i.maxLength===1&&i.offsetParent!==null);
  if(b.length!==6)return 'boxes:'+b.length;
  b[0].focus();b[0].click();
  return 'ok';
})()"""

OTP_VALS = ("JSON.stringify([...document.querySelectorAll('input')]"
            ".filter(b=>b.maxLength===1).map(b=>b.value))")

CLICK_VERIFY = """(()=>{
  const b=[...document.querySelectorAll('button')].find(x=>/verify/i.test(x.innerText||'')&&x.offsetParent!==null);
  if(!b)return 'no-btn';
  if(b.disabled)return 'disabled';
  b.click();return 'clicked';
})()"""


async def otp_tap(c, sid, ch):
    base = dict(key=ch, code="Digit" + ch, windowsVirtualKeyCode=ord(ch),
                nativeVirtualKeyCode=ord(ch), text=ch, unmodifiedText=ch)
    await c.call("Input.dispatchKeyEvent", sid=sid, type="keyDown", **base)
    await c.call("Input.dispatchKeyEvent", sid=sid, type="keyUp",
                 **{**base, "text": "", "unmodifiedText": ""})


async def verify_code_one(key, code):
    c = await vl.connect(cdp_url(key))
    try:
        target, sid, js = await page_session(c, ("viblo.ai",))
        r = await js(FOCUS_OTP)
        if r != "ok":
            return {"key": key, "error": str(r)}
        await asyncio.sleep(0.2)
        await c.call("Input.dispatchKeyEvent", sid=sid, type="keyDown", key="a",
                     code="KeyA", windowsVirtualKeyCode=65,
                     nativeVirtualKeyCode=65, modifiers=2)
        await c.call("Input.dispatchKeyEvent", sid=sid, type="keyUp", key="a",
                     code="KeyA", windowsVirtualKeyCode=65,
                     nativeVirtualKeyCode=65, modifiers=2)
        await c.call("Input.dispatchKeyEvent", sid=sid, type="keyDown",
                     key="Backspace", code="Backspace",
                     windowsVirtualKeyCode=8, nativeVirtualKeyCode=8)
        await c.call("Input.dispatchKeyEvent", sid=sid, type="keyUp",
                     key="Backspace", code="Backspace",
                     windowsVirtualKeyCode=8, nativeVirtualKeyCode=8)
        await asyncio.sleep(0.3)
        await js(FOCUS_OTP)
        for ch in str(code):
            await otp_tap(c, sid, ch)
            await asyncio.sleep(0.14)
        filled = await js(OTP_VALS)
        await asyncio.sleep(0.8)
        clicked = await js(CLICK_VERIFY)
        await asyncio.sleep(9)
        js = vl.mk_js(c, sid)
        url = await js("location.href")
        text = (await js("document.body.innerText")) or ""
        try:
            auth = json.loads(await js(READ_AUTH) or "{}")
            tok = (auth.get("token") or "").strip()
            if tok.startswith('"') and tok.endswith('"'):
                tok = json.loads(tok)
            user = auth.get("user") or {}
            if tok and user.get("id"):
                vgen.save_token(key, tok, user)
        except Exception:
            pass
        set_state(key, stage="otp-verified" if "postsign" in str(url) or "app.viblo.ai" in str(url)
                  else "otp-verify-pending", url=url)
        return {"key": key, "filled": filled, "verify": clicked, "url": url,
                "text": text[:180].replace("\n", " | ")}
    except Exception as e:
        return {"key": key, "error": f"{type(e).__name__}: {e}"}
    finally:
        await c.ws.close()


async def tool_otp_verify(args):
    keys = args.get("keys") or ALL_KEYS
    codes = args.get("codes") or {}
    missing = []
    for key in keys:
        if not (isinstance(codes, dict) and codes.get(key)):
            missing.append(key)
    if missing:
        fetched = await tool_otp_fetch({"keys": missing,
                                        "wait_seconds": args.get("wait_seconds", 20)})
        for k, r in fetched.items():
            if r.get("code") and not codes.get(k):
                codes[k] = r["code"]
    async def one(key):
        code = codes.get(key)
        if not code:
            return {"error": "OTP code not found"}
        return await verify_code_one(key, code)
    verified = await gather_keys(keys, one)
    if args.get("auto_continue", True):
        cont = [k for k, v in verified.items()
                if isinstance(v, dict) and "postsign" in str(v.get("url", ""))]
        if cont:
            verified["_checkout"] = await tool_checkout_start({"keys": cont})
    return verified


async def fetch_subscription(key):
    c = await vl.connect(cdp_url(key))
    try:
        target, sid, js = await page_session(c, ("viblo.ai", "app.viblo.ai"))
        auth = json.loads(await js(READ_AUTH))
        token = (auth.get("token") or "").strip()
        user = auth.get("user") or {}
        if token.startswith('"') and token.endswith('"'):
            try:
                token = json.loads(token)
            except Exception:
                pass
        if not token or not user.get("id"):
            sid, js = await navigate(c, target, sid, VIBLO_URL, wait=7)
            auth = json.loads(await js(READ_AUTH))
            token = (auth.get("token") or "").strip()
            user = auth.get("user") or {}
        if not token or not user.get("id"):
            return {"error": "no-auth"}
        s = await js(FETCH_USER_JS % (json.dumps(token), json.dumps(user["id"])))
        return json.loads(s)
    finally:
        await c.ws.close()


async def solve_captcha_one(key, trigger="start_trial", timeout=150):
    res = await hcap.solve_checkout(cdp_url(key), trigger_javascript=trigger,
                                    timeout=timeout)
    out = {"solver": res}
    if res.get("ok"):
        sub = {}
        for _ in range(4):
            try:
                sub = await fetch_subscription(key)
            except Exception as e:
                sub = {"err": f"{type(e).__name__}: {e}"}
            if sub.get("pay") == 1:
                break
            await asyncio.sleep(2.5)
        out["subscription"] = sub
        out["paid"] = bool(sub.get("pay") == 1)
    return out


# ---------------------------------------------------------------------------
# Checkout: Ultra -> Stripe -> fill card -> Start trial, stop at hCaptcha

def run_viblo_script(script, args, timeout=300):
    cmd = [sys.executable, os.path.join(VIBLO_DIR, script)] + list(args)
    return subprocess.run(cmd, cwd=VIBLO_DIR, capture_output=True, text=True,
                          timeout=timeout)


def parse_key_json_lines(text):
    out = {}
    for line in text.splitlines():
        m = re.match(r"^(k\d+)\s+(\{.*\})\s*$", line.strip())
        if not m:
            continue
        try:
            out[m.group(1)] = json.loads(m.group(2))
        except Exception:
            out[m.group(1)] = {"raw": m.group(2)}
    return out


async def tool_checkout_start(args):
    """Tahap-aware: postsign -> Ultra -> kartu -> solve hCaptcha -> generator -> cancel.
    Akun yang sudah premium (mis. sudah di video generator) langsung generator + cancel.
    Akun yang sudah di checkout.stripe.com langsung solve tanpa goultra/isi kartu lagi."""
    keys = args.get("keys") or ALL_KEYS
    alive = ensure_profiles(keys)
    if not all(alive.get(k) for k in keys):
        return {"error": "ada profil offline", "profiles": alive}

    stages = await gather_keys(keys, key_stage)
    premium = [k for k in keys if (stages.get(k) or {}).get("stage") == "premium"]
    at_checkout = [k for k in keys if (stages.get(k) or {}).get("stage") == "checkout"]
    postsign = [k for k in keys if (stages.get(k) or {}).get("stage") == "postsign"]
    out = {"stage_before": {k: (stages.get(k) or {}).get("stage") for k in keys},
           "already_premium": list(premium)}
    if not (premium or at_checkout or postsign):
        out["error"] = "tidak ada akun siap: belum login / belum verifikasi OTP"
        return out

    # 1. postsign: pilih Ultra -> Stripe
    if postsign:
        for key in postsign:
            try:
                c = await vl.connect(cdp_url(key))
                try:
                    target, sid, js = await page_session(c, ("viblo.ai", "app.viblo.ai"))
                    write_tab(key, target["targetId"])
                finally:
                    await c.ws.close()
            except Exception:
                pass
        r1 = await asyncio.to_thread(run_viblo_script, "goultra.py", postsign)
        go = parse_key_json_lines(r1.stdout)
        reached = []
        for k in postsign:
            d = go.get(k, {})
            url = str(d.get("url_after") or d.get("url") or "")
            if "checkout.stripe.com" in url:
                reached.append(k)
            elif k not in go and r1.returncode != 0:
                go[k] = {"error": "goultra failed"}
        out["ultra"] = {k: {kk: go.get(k, {}).get(kk) for kk in
                            ("ultra", "url", "url_after", "skip", "page")}
                        for k in postsign}
        if reached:
            r2 = await asyncio.to_thread(run_viblo_script, "driver.v2/f4.py",
                                         ["--fill", "--only"] + reached, 240)
            out["fill_raw"] = (r2.stdout or "").splitlines()
            out["stderr"] = ((r1.stderr or "") + (r2.stderr or ""))[-500:]
            at_checkout += reached

    # 2. checkout.stripe.com: selesaikan hCaptcha
    solved = {}
    if at_checkout:
        solved = await gather_keys(at_checkout, solve_captcha_one)
        out["captcha_solver"] = solved
        premium += [k for k, v in solved.items()
                    if isinstance(v, dict) and v.get("paid")]

    # 3. generator dulu, cancel terakhir
    if premium:
        out["after"] = await tool_after_captcha({"keys": premium})
        out["stage"] = "done"
    else:
        out["stage"] = "checkout-pending"
        out["note"] = ("hCaptcha belum lolos otomatis; ulangi viblo_solve_captcha untuk akun "
                       "yang masih di checkout.stripe.com.")
    return out


async def tool_solve_captcha(args):
    keys = args.get("keys") or ALL_KEYS
    timeout = int(args.get("timeout", 150))
    trigger = args.get("trigger", "start_trial")
    alive = ensure_profiles(keys)
    if not all(alive.get(k) for k in keys):
        return {"error": "ada profil offline", "profiles": alive}
    out = await gather_keys(keys, lambda k: solve_captcha_one(k, trigger, timeout))
    paid = [k for k, v in out.items() if isinstance(v, dict) and v.get("paid")]
    if paid and args.get("auto_after", True):
        out["_after"] = await tool_after_captcha({"keys": paid})
    return out


# ---------------------------------------------------------------------------
# Cancel subscriptions

async def cancel_one(key):
    c = await vl.connect(cdp_url(key))
    try:
        target, sid, js = await page_session(c, ("viblo.ai", "app.viblo.ai"))
        url = await js("location.href") or ""
        host = url.split("//", 1)[-1].split("/", 1)[0] if "//" in url else ""
        if host not in ("viblo.ai", "app.viblo.ai"):
            sid, js = await navigate(c, target, sid, VIBLO_URL, wait=7)
        auth = json.loads(await js(READ_AUTH))
        if not auth.get("token") or not (auth.get("user") or {}).get("id"):
            sid, js = await navigate(c, target, sid, VIBLO_URL, wait=7)
            auth = json.loads(await js(READ_AUTH))
        token = (auth.get("token") or "").strip()
        if token.startswith('"') and token.endswith('"'):
            try:
                token = json.loads(token)
            except Exception:
                pass
        user = auth.get("user") or {}
        uid = user.get("id")
        if not token or not uid:
            return {"key": key, "error": "no-auth"}
        res = await js(CANCEL_JS % (json.dumps(token), json.dumps(uid)))
        d = json.loads(res)
        d["key"] = key
        return d
    except Exception as e:
        return {"key": key, "error": f"{type(e).__name__}: {e}"}
    finally:
        await c.ws.close()


async def tool_cancel_subscriptions(args):
    keys = args.get("keys") or ALL_KEYS
    alive = ensure_profiles(keys)
    async def one(key):
        if not alive.get(key):
            return {"key": key, "error": "profile offline"}
        return await cancel_one(key)
    return await gather_keys(keys, one)

CREDITS_JS = """(async()=>{
  let tok=''; let user=null;
  try{ const st=JSON.parse(localStorage.getItem('state')||'{}'); tok=(st.auth&&st.auth.token)||''; user=(st.auth&&st.auth.user)||null; }catch(e){}
  if(!tok) tok=localStorage.getItem('viblo_auth_token')||localStorage.getItem('viblo_token')||'';
  if(!user){ try{ user=JSON.parse(localStorage.getItem('viblo_user')||'null'); }catch(e){} }
  if(!tok) return JSON.stringify({error:'no-auth'});
  if(tok.startsWith('"')&&tok.endsWith('"')){ try{tok=JSON.parse(tok);}catch(e){} }
  try{
    const r=await fetch('https://backend.viblo.ai/api/fetch-credit-analytics',{
      method:'POST',headers:{'Content-Type':'application/json','Authorization':tok},body:'{}'});
    const j=await r.json().catch(()=>({})); const d=j.data||j;
    return JSON.stringify({http:r.status,email:(user&&user.email)||null,ok:!!j.status,
      credits_allocated:d.credits_allocated,credits_balance:d.credits_balance,
      credits_used:d.credits_used,rendered_duration:d.rendered_duration,
      ai_image_created:d.ai_image_created,ai_videos_created:d.ai_videos_created,
      addons:d.credit_addonsData});
  }catch(e){ return JSON.stringify({error:String(e)}); }
})()"""


async def credits_one(key):
    c = await vl.connect(cdp_url(key))
    try:
        target, sid, js = await page_session(c, ("app.viblo.ai", "viblo.ai"))
        url = await js("location.href") or ""
        raw = await js(CREDITS_JS)
        d = json.loads(raw) if raw else {"error": "no-result"}
        if d.get("error") == "no-auth" and "app.viblo.ai" not in str(url):
            sid, js = await navigate(c, target, sid, APP_URL, wait=8)
            raw = await js(CREDITS_JS)
            d = json.loads(raw) if raw else {"error": "no-result"}
        d["key"] = key
        d["url"] = url
        return d
    finally:
        await c.ws.close()


async def tool_credits(args):
    keys = args.get("keys") or ALL_KEYS
    alive = ensure_profiles(keys)
    if not all(alive.get(k) for k in keys):
        return {"error": "ada profil offline", "profiles": alive}
    return await gather_keys(keys, credits_one)


# ---------------------------------------------------------------------------
# Generator + zoom

STATE_JS = """JSON.stringify({
  path: location.pathname,
  model: (document.querySelector('[class*=ieSelectTitle]')||{}).innerText||'',
  chips: [...document.querySelectorAll('button[class*=vgChip]')].map(b=>(b.innerText||'').trim())
})"""


async def ensure_app_generator(key):
    c = await vl.connect(cdp_url(key))
    try:
        target, sid, js = await page_session(c, ("app.viblo.ai", "viblo.ai"))
        auth = json.loads(await js(READ_AUTH))
        if not auth.get("token") or not (auth.get("user") or {}).get("id"):
            sid, js = await navigate(c, target, sid, VIBLO_URL, wait=7)
            auth = json.loads(await js(READ_AUTH))
        token = (auth.get("token") or "").strip()
        if token.startswith('"') and token.endswith('"'):
            try:
                token = json.loads(token)
            except Exception:
                pass
        user = auth.get("user") or {}
        if not token or not user.get("id"):
            return {"key": key, "error": "no-auth"}

        sid, js = await navigate(c, target, sid, APP_URL, wait=8)
        raw_user = json.dumps(user, ensure_ascii=False)
        await js(SET_APP_AUTH % (json.dumps(token), json.dumps(raw_user)))
        await c.call("Page.reload", sid=sid)
        await asyncio.sleep(9)
        sid = await vl.attach(c, target["targetId"])
        js = vl.mk_js(c, sid)

        ready = False
        path = ""
        for attempt in range(4):
            await js("if(location.pathname!=='/video-generator'){"
                     "history.pushState({},'','/video-generator');"
                     "window.dispatchEvent(new PopStateEvent('popstate'));} 1")
            await asyncio.sleep(6)
            path = await js("location.pathname")
            ready = bool(await js("!!document.querySelector('button[class*=ieSelectCard]')"))
            if path == VIDEO_GEN_PATH and ready:
                break
            if attempt == 1:
                await c.call("Page.reload", sid=sid)
                await asyncio.sleep(8)
                sid = await vl.attach(c, target["targetId"])
                js = vl.mk_js(c, sid)
        return {"key": key, "path": path, "generator_ready": ready,
                "targetId": target["targetId"]}
    except Exception as e:
        return {"key": key, "error": f"{type(e).__name__}: {e}"}
    finally:
        await c.ws.close()


async def set_generator_key(key, model=MODEL_DEFAULT, seconds=SECONDS_DEFAULT,
                            ratio=RATIO_DEFAULT, resolution=RESOLUTION_DEFAULT):
    prep = await ensure_app_generator(key)
    if prep.get("error") or not prep.get("generator_ready"):
        return {"key": key, "error": prep.get("error") or "generator tidak terbuka", "prep": prep}
    c = await vl.connect(cdp_url(key))
    try:
        target, sid, js = await page_session(c, ("app.viblo.ai",))
        steps = {}
        # Buka menu model dengan mouse nyata (card), pilih opsi via click DOM.
        r = await js("""(()=>{const b=document.querySelector('button[class*=ieSelectCard]');
          if(!b)return 'no-card'; b.scrollIntoView({block:'center'});
          const r=b.getBoundingClientRect();
          return JSON.stringify({x:Math.round(r.x+r.width/2),y:Math.round(r.y+r.height/2)});})()""")
        if not str(r).startswith("{"):
            return {"key": key, "error": f"model card: {r}"}
        d = json.loads(r)
        await mouse_click(c, sid, d["x"], d["y"])
        await asyncio.sleep(1.5)
        pick = await js("""(()=>{const want=%s;
          const e=[...document.querySelectorAll('._menuItem_10vf2_2271')]
            .find(e=>(e.innerText||'').trim().replace(/\\s+/g,' ').startsWith(want));
          if(!e)return 'no-item'; e.click(); return 'clicked';})()""" % json.dumps(model))
        await asyncio.sleep(2.5)
        title = await js("(document.querySelector('[class*=ieSelectTitle]')||{}).innerText||''")
        if not str(title).strip().startswith(model):
            # cadangan: klik opsi dengan mouse memakai koordinat item menu
            r2 = await js("""(()=>{const want=%s;
              const e=[...document.querySelectorAll('._menuItem_10vf2_2271')]
                .find(e=>(e.innerText||'').trim().replace(/\\s+/g,' ').startsWith(want));
              if(!e)return 'no-item'; e.scrollIntoView({block:'center'});
              const r=e.getBoundingClientRect();
              return JSON.stringify({x:Math.round(r.x+r.width/2),y:Math.round(r.y+r.height/2)});})()"""
                          % json.dumps(model))
            if str(r2).startswith("{"):
                dm = json.loads(r2)
                await mouse_click(c, sid, dm["x"], dm["y"])
                await asyncio.sleep(2.5)
                title = await js("(document.querySelector('[class*=ieSelectTitle]')||{}).innerText||''")
        steps["model_pick"] = pick
        steps["model"] = title

        # Durasi: chip pertama -> slider -> set nilai.
        await js("(()=>{const cs=[...document.querySelectorAll('button[class*=vgChip]')];"
                 "if(cs[0])cs[0].click();return !!cs[0]})()")
        await asyncio.sleep(1.4)
        frac = (float(seconds) - MUSE_MIN) / (MUSE_MAX - MUSE_MIN) * 100
        rng = await js("""(()=>{const rng=[...document.querySelectorAll('input[type=range]')]
          .find(r=>r.offsetParent!==null); if(!rng)return 'no-range';
          const set=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
          set.call(rng,%s);
          rng.dispatchEvent(new Event('input',{bubbles:true}));
          rng.dispatchEvent(new Event('change',{bubbles:true}));
          return 'val='+rng.value+' aria='+rng.getAttribute('aria-valuenow');})()"""
                        % json.dumps(f"{frac:.1f}"))
        await asyncio.sleep(1.0)
        steps["duration"] = rng

        # Rasio: chip kedua -> pilih item teks exact.
        await js("(()=>{const cs=[...document.querySelectorAll('button[class*=vgChip]')];"
                 "if(cs[1])cs[1].click();return !!cs[1]})()")
        await asyncio.sleep(1.3)
        pick_ratio = await js("""(()=>{const want=%s;
          const els=[...document.querySelectorAll('*')].filter(e=>e.offsetParent!==null
            &&(e.innerText||'').trim()===want);
          const e=els.find(x=>x.children.length===0)||els[0];
          if(!e)return 'no-option'; e.click(); return 'clicked';})()""" % json.dumps(ratio))
        await asyncio.sleep(1.3)
        steps["ratio"] = pick_ratio

        # Resolusi: chip ketiga kalau belum sesuai.
        cur = json.loads(await js(STATE_JS))
        if len(cur.get("chips", [])) > 2 and cur["chips"][2] != resolution:
            await js("(()=>{const cs=[...document.querySelectorAll('button[class*=vgChip]')];"
                     "if(cs[2])cs[2].click();return !!cs[2]})()")
            await asyncio.sleep(1.3)
            steps["res_pick"] = await js("""(()=>{const want=%s;
              const els=[...document.querySelectorAll('*')].filter(e=>e.offsetParent!==null
                &&(e.innerText||'').trim()===want);
              const e=els.find(x=>x.children.length===0)||els[0];
              if(!e)return 'no-option'; e.click(); return 'clicked';})()""" % json.dumps(resolution))
            await asyncio.sleep(1.2)
        final = json.loads(await js(STATE_JS))
        ok = (str(final.get("model", "")).strip().startswith(model)
              and len(final.get("chips", [])) >= 3
              and final["chips"][0] == f"{seconds}s"
              and final["chips"][1] == ratio
              and final["chips"][2] == resolution)
        return {"key": key, "ok": ok, "steps": steps, "state": final}
    except Exception as e:
        return {"key": key, "error": f"{type(e).__name__}: {e}"}
    finally:
        await c.ws.close()


async def tool_set_generator(args):
    keys = args.get("keys") or ALL_KEYS
    model = args.get("model") or MODEL_DEFAULT
    seconds = int(args.get("seconds") or SECONDS_DEFAULT)
    ratio = args.get("ratio") or RATIO_DEFAULT
    resolution = args.get("resolution") or RESOLUTION_DEFAULT
    alive = ensure_profiles(keys)
    if not all(alive.get(k) for k in keys):
        return {"error": "ada profil offline", "profiles": alive}
    return await gather_keys(keys, lambda k: set_generator_key(k, model, seconds, ratio, resolution))


def write_zoom_prefs(percent):
    level = math.log(float(percent) / 100.0) / math.log(1.2)
    code = (
        "import json,glob,os\n"
        f"z={level!r}\n"
        f"hosts={ZOOM_HOSTS!r}\n"
        "for p in sorted(glob.glob('/config/profiles/p*/Default/Preferences')):\n"
        "    d=json.load(open(p))\n"
        "    part=d.setdefault('partition',{})\n"
        "    part['per_host_zoom_levels']={'x':{h:{'last_modified':'0','zoom_level':z} for h in hosts}}\n"
        "    tmp=p+'.tmp'\n"
        "    json.dump(d,open(tmp,'w'))\n"
        "    os.replace(tmp,p)\n"
        "    print('set',p)\n"
    )
    outs = []
    for container in CONTAINERS:
        r = docker_exec(["python3", "-c", code], timeout=30, container=container)
        if r.returncode != 0:
            raise RuntimeError(f"gagal menulis zoom prefs {container}: " + (r.stderr or "")[-300:])
        outs.append({"container": container, "lines": r.stdout.strip().splitlines()})
    return outs


async def apply_zoom_restart(percent, keys):
    keys = keys or ALL_KEYS
    killed = kill_profiles(keys)
    pref = write_zoom_prefs(percent)
    alive = ensure_profiles(keys)
    return {"killed": killed, "pref": pref, "profiles": alive}


async def zoom_state(key):
    c = await vl.connect(cdp_url(key))
    try:
        target, sid, js = await page_session(c, ("app.viblo.ai", "viblo.ai"))
        s = await js("JSON.stringify({dpr:devicePixelRatio,vw:innerWidth,vh:innerHeight,url:location.pathname})")
        return json.loads(s)
    finally:
        await c.ws.close()


async def tool_set_zoom(args):
    percent = float(args.get("percent", ZOOM_DEFAULT_PERCENT))
    if percent < 25 or percent > 500:
        return {"error": "percent harus 25..500"}
    keys = args.get("keys") or ALL_KEYS
    restart = await apply_zoom_restart(percent, keys)
    if not all(restart["profiles"].get(k) for k in keys):
        return {"error": "profil offline setelah restart", "restart": restart}
    out = {"zoom_percent": percent, "restart": restart}
    if args.get("restore_generator", True):
        out["generator"] = await gather_keys(keys, lambda k: set_generator_key(k))
    out["zoom"] = await gather_keys(keys, zoom_state)
    return out


async def status_one(key):
    if not cdp_alive(key):
        return {"alive": False}
    try:
        c = await vl.connect(cdp_url(key))
        try:
            pages = await get_current_page(c)
            urls = [p.get("url", "") for p in pages]
            target, sid, js = await page_session(c, ("app.viblo.ai", "viblo.ai"))
            url = await js("location.href")
            auth = json.loads(await js(READ_AUTH))
            token = auth.get("token") or ""
            user = auth.get("user") or {}
            d = {"alive": True, "url": url, "pages": urls,
                 "logged_in": bool(token and user.get("id")),
                 "email": user.get("email")}
            if token and user.get("id"):
                if token.startswith('"') and token.endswith('"'):
                    try:
                        token = json.loads(token)
                    except Exception:
                        pass
                try:
                    s = await js(FETCH_USER_JS % (json.dumps(token), json.dumps(user["id"])))
                    d["subscription"] = json.loads(s)
                except Exception as e:
                    d["subscription"] = {"err": str(e)}
            if "app.viblo.ai" in str(url):
                try:
                    d["generator"] = json.loads(await js(STATE_JS))
                except Exception:
                    pass
            return d
        finally:
            await c.ws.close()
    except Exception as e:
        return {"alive": True, "error": f"{type(e).__name__}: {e}"}


async def tool_status(args):
    keys = args.get("keys") or ALL_KEYS
    return await gather_keys(keys, status_one)


def zoom_ready(st, percent):
    try:
        dpr = float((st or {}).get("dpr") or 0)
    except Exception:
        return False
    expected = 1.5 * float(percent) / 100.0
    return expected > 0 and abs(dpr - expected) <= expected * 0.3


async def key_stage(key):
    """Tahap akun tanpa mengubah halaman checkout: premium / postsign / checkout / logged_out."""
    c = await vl.connect(cdp_url(key))
    try:
        target, sid, js = await page_session(c, ("app.viblo.ai", "viblo.ai"))
        url = await js("location.href") or ""
        if "checkout.stripe.com" in url:
            return {"stage": "checkout", "url": url}
        auth = json.loads(await js(READ_AUTH))
        token = (auth.get("token") or "").strip()
        user = auth.get("user") or {}
        if token.startswith('"') and token.endswith('"'):
            try:
                token = json.loads(token)
            except Exception:
                pass
        if not token or not user.get("id"):
            return {"stage": "logged_out", "url": url}
        d = json.loads(await js(FETCH_USER_JS % (json.dumps(token), json.dumps(user["id"]))))
        return {"stage": "premium" if d.get("pay") == 1 else "postsign",
                "url": url, "pay": d.get("pay"), "cancel": d.get("cancel")}
    finally:
        await c.ws.close()


async def tool_after_captcha(args):
    """Urutan: zoom 25% (kalau belum) -> Video Generator + set Muse/20s/9:16/720p -> cancel."""
    keys = args.get("keys") or ALL_KEYS
    zoom_percent = float(args.get("zoom_percent", ZOOM_DEFAULT_PERCENT))
    alive = ensure_profiles(keys)
    if not all(alive.get(k) for k in keys):
        return {"error": "ada profil offline", "profiles": alive}
    out = {"zoom": {}, "generator": {}, "cancel": {}, "zoom_restart": None}
    zs = await gather_keys(keys, zoom_state)
    need = [k for k in keys if not zoom_ready(zs.get(k) or {}, zoom_percent)]
    if zoom_percent and 25 <= zoom_percent <= 500 and need:
        out["zoom_restart"] = await apply_zoom_restart(zoom_percent, need)
        if not all(out["zoom_restart"]["profiles"].get(k) for k in need):
            out["error"] = "profil offline setelah restart"
            return out
    out["generator"] = await gather_keys(keys, lambda k: set_generator_key(k))
    out["zoom"] = await gather_keys(keys, zoom_state)
    out["cancel"] = await gather_keys(keys, lambda k: cancel_one(k))
    out["stage"] = "done"
    return out


async def tool_video_generate(args):
    key = args.get("key") or args.get("profile")
    if key and not vgen.has_token(key):
        alive = ensure_profiles([key])
        if not alive.get(key):
            return vgen.error_result("profile_offline", f"profil {key} belum nyala dan tidak ada token cache", {"key": key})
    return await vgen.video_generate(args)


async def tool_video_extend(args):
    key = args.get("key") or args.get("profile")
    if key and not vgen.has_token(key):
        alive = ensure_profiles([key])
        if not alive.get(key):
            return vgen.error_result("profile_offline", f"profil {key} belum nyala dan tidak ada token cache", {"key": key})
    return await vgen.video_extend(args)


async def tool_image_generate(args):
    key = args.get("key") or args.get("profile")
    if key and not vgen.has_token(key):
        alive = ensure_profiles([key])
        if not alive.get(key):
            return vgen.error_result("profile_offline", f"profil {key} belum nyala dan tidak ada token cache", {"key": key})
    return await vgen.image_generate(args)


async def tool_generation_status(args):
    key = args.get("key") or args.get("profile")
    if key and not vgen.has_token(key):
        alive = ensure_profiles([key])
        if not alive.get(key):
            return vgen.error_result("profile_offline", f"profil {key} belum nyala dan tidak ada token cache", {"key": key})
    return await vgen.generation_status(args)


async def tool_models_catalog(args):
    return vgen.models_catalog(args)


async def tool_show_media(args):
    return await vgen.show_media(args)


# ---------------------------------------------------------------------------
# MCP tool catalogue

def schema(props=None, required=None):
    return {"type": "object", "properties": props or {},
            "required": required or [], "additionalProperties": True}


KEYS_PROP = {"type": "array", "items": {"type": "string"}, "description": "k1..k9; default semua"}
EMAILS_PROP = {"description": "Opsional: daftar 4 email urut k1..k4, atau object {\"k1\":...}."}

TOOLS = [
    {
        "name": "viblo_status",
        "description": "Cek profil Chromium, tab, login, subscription, dan setelan generator.",
        "inputSchema": schema({"keys": KEYS_PROP}),
    },
    {
        "name": "viblo_open_profiles",
        "description": "Nyalakan kembali multi-relay dan Chromium p1-p4 jika mati; tab lama dipertahankan.",
        "inputSchema": schema({"keys": KEYS_PROP, "emails": {"type": "object"}}),
    },
    {
        "name": "viblo_reset_profiles",
        "description": "Hapus total profil p1-p4 + state/tabs akun, lalu buka empat profil Chromium baru (about:blank).",
        "inputSchema": schema({"keys": KEYS_PROP, "emails": {"type": "object"}}),
    },
    {
        "name": "viblo_signup_start",
        "description": "Isi form signup Viblo untuk akun terpilih, klik Send Code, dan berhenti setelah kode diminta. Panggil viblo_otp_fetch/verify berikutnya.",
        "inputSchema": schema({"keys": KEYS_PROP, "emails": {"type": "object"}}),
    },
    {
        "name": "viblo_login_start",
        "description": "Isi form signin Viblo untuk akun terpilih, klik Continue, dan minta OTP.",
        "inputSchema": schema({"keys": KEYS_PROP, "emails": {"type": "object"}}),
    },
    {
        "name": "viblo_otp_fetch",
        "description": "Ambil kode OTP terbaru dari Gmail via Composio MCP. Bisa menunggu (wait_seconds) sampai kode setelah otp_requested_at muncul.",
        "inputSchema": schema({"keys": KEYS_PROP, "emails": {"type": "object"},
                               "since": {"type": "string"},
                               "wait_seconds": {"type": "integer", "default": 20}}),
    },
    {
        "name": "viblo_otp_verify",
        "description": "Ketik kode OTP ke 6 kotak (event keyboard asli), klik Verify, lalu otomatis lanjut kalau sudah di postsign: pilih Ultra -> Stripe -> kartu -> solve hCaptcha -> zoom 25% + Video Generator -> cancel subscription. Set auto_continue=false untuk berhenti di postsign.",
        "inputSchema": schema({"keys": KEYS_PROP,
                               "codes": {"type": "object",
                                         "description": "{\"k1\":\"123456\"}; kalau kosong, fetch otomatis."},
                               "wait_seconds": {"type": "integer", "default": 20}}),
    },
    {
        "name": "viblo_checkout_start",
        "description": "Tahap-aware dan tidak berhenti di postsign: postsign -> pilih Ultra -> isi kartu Stripe -> solve hCaptcha otomatis (NoneCap + CDP) -> zoom 25% + Video Generator (Muse/20s/9:16/720p) -> cancel subscription. Akun yang sudah premium / sudah di video generator langsung generator + cancel; akun yang masih di checkout langsung solve hCaptcha.",
        "inputSchema": schema({"keys": KEYS_PROP}),
    },
    {
        "name": "viblo_solve_captcha",
        "description": "Selesaikan hCaptcha checkout Stripe otomatis lewat NoneCap + CDP: klik Start trial, klik checkbox, solve challenge (area/tile/drag) sampai token keluar, verifikasi premium, lalu (default) jalankan after_captcha (zoom 25% + generator Muse 20s/9:16/720p, lalu cancel subscription).",
        "inputSchema": schema({"keys": KEYS_PROP,
                               "timeout": {"type": "integer", "default": 150},
                               "auto_after": {"type": "boolean", "default": True}}),
    },
    {
        "name": "viblo_credits",
        "description": "Cek point/kredit Viblo semua akun lewat backend fetch-credit-analytics (credits_allocated, credits_balance, credits_used, ai image/video count) per profil.",
        "inputSchema": schema({"keys": KEYS_PROP}),
    },
    {
        "name": "viblo_cancel_subscriptions",
        "description": "Batalkan subscription semua akun lewat backend cancel-user-subscription dan verifikasi isCancelled=1.",
        "inputSchema": schema({"keys": KEYS_PROP}),
    },
    {
        "name": "viblo_set_generator",
        "description": "Buka Video Generator lalu set model (default Muse Video 2.0), durasi (20s), rasio (9:16), resolusi (720p).",
        "inputSchema": schema({"keys": KEYS_PROP,
                               "model": {"type": "string", "default": MODEL_DEFAULT},
                               "seconds": {"type": "integer", "default": SECONDS_DEFAULT},
                               "ratio": {"type": "string", "default": RATIO_DEFAULT},
                               "resolution": {"type": "string", "default": RESOLUTION_DEFAULT}}),
    },
    {
        "name": "viblo_set_zoom",
        "description": "Set zoom Chrome ke percent (default 25%) lewat profile prefs, restart Chromium, lalu (default) buka Video Generator dan set Muse/20s/9:16.",
        "inputSchema": schema({"keys": KEYS_PROP,
                               "percent": {"type": "number", "default": ZOOM_DEFAULT_PERCENT},
                               "restore_generator": {"type": "boolean", "default": True}}),
    },
    {
        "name": "viblo_after_captcha",
        "description": "Finalisasi akun premium: set Chrome zoom 25% (kalau belum), buka Video Generator + set Muse Video 2.0/20s/9:16/720p, lalu cancel subscription. Kalau akun sudah di video generator, tinggal panggil ini untuk cancel.",
        "inputSchema": schema({"keys": KEYS_PROP,
                               "zoom_percent": {"type": "number", "default": ZOOM_DEFAULT_PERCENT}}),
    },
    {
        "name": "viblo_models_catalog",
        "description": "Daftar model generation yang diizinkan (video Muse Video 2.0; extend Seedance 2.5/2.5 Flash/MiniMax H3 Max; image Seedream 5.5/GPT Image 2.6 Sunburst/Flare) beserta limit referensi, opsi, dan default.",
        "inputSchema": schema({}),
    },
    {
        "name": "viblo_video_generate",
        "description": "Generate video Muse Video 2.0 lewat API. Referensi image maks 20, video 5, audio 5 (path lokal atau URL); durasi 4-30s; rasio 16:9/9:16/4:3/3:4/1:1/21:9; 720p; count 1-4. Hasil dikembalikan sebagai media MCP inline + file lokal.",
        "inputSchema": schema({
            "key": {"type": "string", "description": "profil akun, mis. k1"},
            "prompt": {"type": "string"},
            "images": {"type": "array", "items": {"type": "string"}},
            "videos": {"type": "array", "items": {"type": "string"}},
            "audios": {"type": "array", "items": {"type": "string"}},
            "duration": {"type": ["integer", "string"], "default": 20},
            "aspect": {"type": "string", "default": "9:16"},
            "resolution": {"type": "string", "default": "720p"},
            "bitrate": {"type": "string", "default": "High"},
            "count": {"type": "integer", "default": 1},
            "generate_audio": {"type": "boolean"},
            "wait_seconds": {"type": "number", "default": 300},
        }, ["key", "prompt"]),
    },
    {
        "name": "viblo_video_extend",
        "description": "Extend video lewat API. Model: Seedance 2.5, Seedance 2.5 Flash (forward/backward) atau MiniMax H3 Max (forward only). Arah default forward. Referensi video dari path lokal/URL + prompt; count 1-4; durasi/rasio/resolusi mengikuti model. Hasil media inline + file lokal.",
        "inputSchema": schema({
            "key": {"type": "string"},
            "prompt": {"type": "string"},
            "video": {"type": "string", "description": "path lokal atau URL video yang mau di-extend"},
            "model": {"type": "string", "default": "Seedance 2.5 Flash"},
            "direction": {"type": "string", "enum": ["forward", "backward"], "default": "forward"},
            "duration": {"type": ["integer", "string"]},
            "aspect": {"type": "string"},
            "resolution": {"type": "string"},
            "bitrate": {"type": "string", "default": "High"},
            "count": {"type": "integer", "default": 1},
            "wait_seconds": {"type": "number", "default": 300},
        }, ["key", "prompt", "video"]),
    },
    {
        "name": "viblo_image_generate",
        "description": "Generate gambar lewat API. Model: Seedream 5.5 (ref maks 10; 1K/2K/4K), GPT Image 2.6 Sunburst/Flare (ref maks 4; 1K/2K). Rasio sesuai model; count 1-4. Referensi image path lokal/URL. Hasil gambar MCP inline + file lokal.",
        "inputSchema": schema({
            "key": {"type": "string"},
            "prompt": {"type": "string"},
            "model": {"type": "string", "default": "Seedream 5.5"},
            "images": {"type": "array", "items": {"type": "string"}},
            "quality": {"type": "string", "description": "1K/2K/4K untuk Seedream; 1K/2K untuk GPT"},
            "aspect": {"type": "string"},
            "count": {"type": "integer", "default": 1},
            "wait_seconds": {"type": "number", "default": 180},
        }, ["key", "prompt"]),
    },
    {
        "name": "viblo_show_media",
        "description": "Tampilkan file media yang sudah ada di chat. Untuk video: mode video (embedded resource), resource_link, atau gif (preview animasi inline).",
        "inputSchema": schema({
            "path": {"type": "string"},
            "job_id": {"type": ["string", "integer"]},
            "key": {"type": "string"},
            "mode": {"type": "string", "enum": ["video", "resource_link", "gif"], "default": "video"},
        }),
    },
    {
        "name": "viblo_generation_status",
        "description": "Cek/poll job generation berdasarkan job_id dan key profil; kalau sudah selesai, hasil media dikembalikan inline + file lokal.",
        "inputSchema": schema({
            "key": {"type": "string"},
            "job_id": {"type": ["string", "integer"]},
            "kind": {"type": "string", "enum": ["video_generate", "video_extend", "image_generate"]},
            "wait_seconds": {"type": "number", "default": 30},
            "redisplay": {"type": "boolean", "default": True},
        }, ["key", "job_id"]),
    },
]


DISPATCH = {
    "viblo_status": tool_status,
    "viblo_open_profiles": tool_open_profiles,
    "viblo_reset_profiles": tool_reset_profiles,
    "viblo_signup_start": tool_signup_start,
    "viblo_login_start": tool_login_start,
    "viblo_otp_fetch": tool_otp_fetch,
    "viblo_otp_verify": tool_otp_verify,
    "viblo_checkout_start": tool_checkout_start,
    "viblo_solve_captcha": tool_solve_captcha,
    "viblo_credits": tool_credits,
    "viblo_cancel_subscriptions": tool_cancel_subscriptions,
    "viblo_set_generator": tool_set_generator,
    "viblo_set_zoom": tool_set_zoom,
    "viblo_after_captcha": tool_after_captcha,
    "viblo_models_catalog": tool_models_catalog,
    "viblo_video_generate": tool_video_generate,
    "viblo_video_extend": tool_video_extend,
    "viblo_image_generate": tool_image_generate,
    "viblo_show_media": tool_show_media,
    "viblo_generation_status": tool_generation_status,
}


def handle_tool_call(name, arguments):
    fn = DISPATCH.get(name)
    if not fn:
        return {"error": f"unknown tool: {name}"}
    try:
        return asyncio.run(fn(arguments or {}))
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        mid = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": params.get("protocolVersion") or "2025-06-18",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "viblo", "version": "1.0.0"},
                "instructions": ("Viblo workflow MCP. Akun: reset/open -> signup_start -> "
                                 "otp_fetch -> otp_verify -> checkout_start (BERHENTI di hCaptcha) -> "
                                 "operator selesaikan captcha -> after_captcha. Generate: "
                                 "models_catalog -> video_generate / video_extend / image_generate -> "
                                 "generation_status. Output media inline + file lokal."),
            }})
        elif method in ("notifications/initialized", "notifications/cancelled"):
            continue
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            name = params.get("name")
            result = handle_tool_call(name, params.get("arguments") or {})
            if isinstance(result, dict) and "_mcp_content" in result:
                content = result.get("_mcp_content") or []
                is_err = bool(result.get("_mcp_is_error"))
            else:
                content = [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]
                is_err = bool(isinstance(result, dict) and result.get("error"))
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "content": content,
                "isError": is_err,
            }})
        elif method == "ping":
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
        elif mid is not None:
            send({"jsonrpc": "2.0", "id": mid,
                  "error": {"code": -32601, "message": f"method not found: {method}"}})


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
