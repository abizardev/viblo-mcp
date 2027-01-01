"""Solver hCaptcha NoneCap lewat CDP (tanpa extension).

Alur:
  1. pasang hook XHR /getcaptcha di frame challenge hCaptcha yang sudah ada
  2. klik checkbox hCaptcha (widget Stripe) -> challenge mulai, getcaptcha ter-capture
  3. kirim getcaptcha_b64 + hsw_b64 ke POST /v1/ext/recognize-tl
  4. jalankan jawaban (klik titik / tile / drag / verify) lewat Input.dispatchMouseEvent
  5. ulangi round sampai token keluar / widget tutup
"""
import asyncio
import base64
import hashlib
import json
import time
import urllib.error
import urllib.request

import vl

NC_KEY = "nc_live_ut0_EWLKgFNP6qnR6uqfxyCph7YlYm97"
NC_URL = "https://api.nonecap.com/v1/ext/recognize-tl"
NC_VERSION = "0.3.122"

VERIFY_LABELS = {"verify", "next", "check", "continue", "selanjutnya", "verifikasi", "periksa"}

HOOK = r"""
(()=>{
if(window.__ncHook) return 'already';
window.__ncHook={cap:null, seen:[], err:null};
const b64=(bytes)=>{let s='';for(let i=0;i<bytes.length;i+=32768)s+=String.fromCharCode.apply(null,bytes.subarray(i,i+32768));return btoa(s);};
const urls=new WeakMap();
const oOpen=XMLHttpRequest.prototype.open, oSend=XMLHttpRequest.prototype.send;
XMLHttpRequest.prototype.open=function(m,u,...a){try{urls.set(this,String(u));}catch(e){}return oOpen.apply(this,[m,u,...a]);};
XMLHttpRequest.prototype.send=function(body){
  try{
    const u=urls.get(this)||'';
    if(/\/getcaptcha\//.test(u)){
      let reqb64=null; try{ if(typeof body==='string') reqb64=b64(new TextEncoder().encode(body)); else if(body && body.byteLength!==undefined) reqb64=b64(new Uint8Array(body.buffer||body)); }catch(e){}
      window.__ncHook.seen.push({u,t:Date.now(),reqb64});
      this.addEventListener('load',()=>{
        try{
          const dump=(ab)=>{const bytes=new Uint8Array(ab); window.__ncHook.cap={u, status:this.status, b64:b64(bytes), reqb64, at:Date.now()};};
          const r=this.response;
          if(r instanceof ArrayBuffer) dump(r);
          else if(r instanceof Blob) r.arrayBuffer().then(dump).catch(e=>window.__ncHook.err=String(e));
          else if(typeof r==='string') dump(new TextEncoder().encode(r));
          else if(r && typeof r==='object') dump(new TextEncoder().encode(JSON.stringify(r)));
        }catch(e){window.__ncHook.err=String(e);}
      });
    }
  }catch(e){window.__ncHook.err=String(e);}
  return oSend.apply(this,[body]);
};
return 'hooked';
})()
"""

CLIENT_JS = r"""
(async()=>{
  const params=new URLSearchParams(location.hash.slice(1));
  const out={widget: params.get('size')==='invisible'?'invisible':'checkbox',
    sitekey: params.get('sitekey')||'',
    hcaptcha_version:(location.pathname.match(/\/captcha\/v1\/([0-9a-z]+)\//i)||[])[1]||'',
    locale:navigator.language||'', timezone:Intl.DateTimeFormat().resolvedOptions().timeZone||''};
  const urls=performance.getEntriesByType('resource').map(e=>e.name).filter(n=>/hsw\.js/.test(n));
  if(urls.length && !window.__hswB64){
    const u=urls[urls.length-1];
    try{const r=await fetch(u); const ab=await r.arrayBuffer(); const b=new Uint8Array(ab);
      let s=''; for(let i=0;i<b.length;i+=32768) s+=String.fromCharCode.apply(null,b.subarray(i,i+32768));
      window.__hswB64=btoa(s);}catch(e){}
  }
  out.hsw_b64=window.__hswB64||'';
  return JSON.stringify(out);
})()
"""

GST = r"""
JSON.stringify({
  canv:[...document.querySelectorAll('canvas')].map(c=>{const r=c.getBoundingClientRect();return{x:r.x,y:r.y,w:r.width,h:r.height}}),
  tiles:[...document.querySelectorAll('.task-image')].map(e=>{const r=e.getBoundingClientRect();return{x:r.x+r.width/2,y:r.y+r.height/2}}),
  submit:[...document.querySelectorAll('.button-submit')].map(b=>{const r=b.getBoundingClientRect();return{t:(b.innerText||'').trim(),x:r.x,y:r.y,w:r.width,h:r.height}}),
  refresh:(()=>{const b=document.querySelector('.refresh.button,.button.refresh,.refresh'); if(!b)return null; const r=b.getBoundingClientRect(); return {x:r.x+r.width/2,y:r.y+r.height/2};})(),
  pager:[...document.querySelectorAll('.challenge-breadcrumbs .Crumb')].map(e=>Math.round(e.getBoundingClientRect().width)),
  prompt:(document.querySelector('.prompt-text,.challenge-prompt')||{}).textContent||'',
  noselect:!!document.querySelector('.challenge-container.no-selection'),
  anchor:(()=>{const e=document.querySelector('#checkbox,[role=checkbox],#anchor,.check'); if(!e)return null; const r=e.getBoundingClientRect(); if(r.width<5)return null; return {x:r.x+r.width/2,y:r.y+r.height/2};})()
})
"""


BBOX_JSS = r"""
(()=>{
const canv=[...document.querySelectorAll('canvas')].sort((a,b)=>b.width*b.height-a.width*a.height)[0];
if(!canv)return 'null';
let d;
try{ d=canv.getContext('2d',{willReadFrequently:true}).getImageData(0,0,canv.width,canv.height).data; }catch(e){ return 'null'; }
let minX=canv.width,minY=canv.height,maxX=-1,maxY=-1,cnt=0;
for(let y=0;y<canv.height;y+=2){
  for(let x=0;x<canv.width;x+=2){
    if(d[(y*canv.width+x)*4+3]>16){ cnt++; if(x<minX)minX=x; if(x>maxX)maxX=x; if(y<minY)minY=y; if(y>maxY)maxY=y; }
  }
}
return JSON.stringify({w:canv.width,h:canv.height,cnt:cnt,box:cnt?{x:minX,y:minY,w:maxX-minX+1,h:maxY-minY+1}:null});
})()
"""

HASH_JS = r"""
(()=>{const c=[...document.querySelectorAll('canvas')].sort((a,b)=>b.width*b.height-a.width*a.height)[0];
if(!c)return 'x'; try{const d=c.toDataURL(); let h=0; for(let i=0;i<d.length;i+=97)h=(h*31+d.charCodeAt(i))>>>0; return d.length+'_'+h;}catch(e){return 'e'}})()
"""


def recognize(body):
    data = json.dumps(body).encode()
    req = urllib.request.Request(NC_URL, data=data, headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer " + NC_KEY,
        "x-nonecap-ext-version": NC_VERSION,
    })
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, {"http_error": e.read().decode()[:300]}


async def targets(c):
    return (await c.call("Target.getTargets"))["targetInfos"]


async def mclick(c, sid, x, y, hold=0.07):
    await c.call("Input.dispatchMouseEvent", sid=sid, type="mouseMoved", x=x, y=y)
    await asyncio.sleep(0.05)
    await c.call("Input.dispatchMouseEvent", sid=sid, type="mousePressed", x=x, y=y,
                 button="left", clickCount=1)
    await asyncio.sleep(hold)
    await c.call("Input.dispatchMouseEvent", sid=sid, type="mouseReleased", x=x, y=y,
                 button="left", clickCount=1)
    await asyncio.sleep(0.05)


async def mdrag(c, sid, x1, y1, x2, y2, steps=22, step_delay=0.018):
    await c.call("Input.dispatchMouseEvent", sid=sid, type="mouseMoved", x=x1, y=y1)
    await asyncio.sleep(0.1)
    await c.call("Input.dispatchMouseEvent", sid=sid, type="mousePressed", x=x1, y=y1,
                 button="left", clickCount=1)
    await asyncio.sleep(0.12)
    for i in range(1, steps + 1):
        x = round(x1 + (x2 - x1) * i / steps)
        y = round(y1 + (y2 - y1) * i / steps)
        await c.call("Input.dispatchMouseEvent", sid=sid, type="mouseMoved", x=x, y=y,
                     button="left", buttons=1)
        await asyncio.sleep(step_delay)
    await asyncio.sleep(0.08)
    await c.call("Input.dispatchMouseEvent", sid=sid, type="mouseReleased", x=x2, y=y2,
                 button="left", clickCount=1)


async def map_habanero(c, psid):
    doc = await c.call("DOM.getDocument", sid=psid, depth=-1, pierce=True)
    nodes = await c.call("DOM.querySelectorAll", sid=psid,
                         nodeId=doc["root"]["nodeId"], selector="iframe")
    fid = None
    for nid in nodes.get("nodeIds", []):
        d = await c.call("DOM.describeNode", sid=psid, nodeId=nid)
        node = d.get("node", {})
        attrs = dict(zip(node.get("attributes", [])[::2], node.get("attributes", [])[1::2]))
        if "habanero" in attrs.get("src", ""):
            fid = node.get("frameId")
    if not fid:
        return None
    for t in await targets(c):
        if t["type"] != "iframe" or "habanero" not in t.get("url", ""):
            continue
        s = (await c.call("Target.attachToTarget", targetId=t["targetId"], flatten=True))["sessionId"]
        ft = await c.call("Page.getFrameTree", sid=s)
        if ft["frameTree"]["frame"]["id"] == fid:
            return s
    return None


class Frame:
    def __init__(self, target_id, sid, js, url=""):
        self.target_id = target_id
        self.sid = sid
        self.js = js
        self.url = url


class Solver:
    def __init__(self, c, page_session, page_js, log=None):
        self.c = c
        self.psid = page_session
        self.pjs = page_js
        self.frames = {}
        self.used_at = 0
        self.log = log if log is not None else []
        self.t_start = time.time()

    def note(self, **kw):
        self.log.append({**kw, "t": round(time.time() - self.t_start, 2)})

    async def hook_new(self):
        for t in await targets(self.c):
            if t["type"] != "iframe" or t["targetId"] in self.frames:
                continue
            u = t.get("url", "")
            if "newassets.hcaptcha.com" not in u or "frame=challenge" not in u:
                continue
            sid = await vl.attach(self.c, t["targetId"])
            js = vl.mk_js(self.c, sid)
            try:
                await js(HOOK)
                self.frames[t["targetId"]] = Frame(t["targetId"], sid, js, u)
            except Exception:
                pass

    async def checkbox_frame(self):
        for t in await targets(self.c):
            u = t.get("url", "")
            if (t["type"] == "iframe" and "newassets.hcaptcha.com" in u
                    and "frame=checkbox&" in u):
                sid = await vl.attach(self.c, t["targetId"])
                js = vl.mk_js(self.c, sid)
                try:
                    s = json.loads(await js(GST))
                except Exception:
                    continue
                if s.get("anchor"):
                    return sid, s["anchor"]
        return None

    async def wait_capture(self, after_at=0, timeout=8):
        t0 = time.time()
        while time.time() - t0 < timeout:
            await self.hook_new()
            for fr in list(self.frames.values()):
                try:
                    d = json.loads(await fr.js(
                        "JSON.stringify((window.__ncHook||{}).cap||null)"))
                except Exception:
                    continue
                if d and d.get("b64") and (d.get("at") or 0) > after_at:
                    return fr, d
            await asyncio.sleep(0.05)
        return None, None

    async def solve_round(self, fr, cap):
        self.note(step="solve_round_start")
        cl = json.loads(await fr.js(CLIENT_JS))
        self.note(step="client_done", hsw=len(cl.get("hsw_b64") or ""))
        body = {
            "getcaptcha_b64": cap["b64"],
            "hsw_b64": cl.get("hsw_b64", ""),
            "host": self.host,
            "client": {k: cl.get(k, "") for k in
                       ("widget", "sitekey", "hcaptcha_version", "locale", "timezone")},
        }
        if cl.get("hsw_b64"):
            body["hsw_sha256"] = hashlib.sha256(cl["hsw_b64"].encode()).hexdigest()
        if cap.get("reqb64"):
            body["getcaptcha_req_b64"] = cap["reqb64"]
        self.note(step="recognize_post")
        status, ans = await asyncio.to_thread(recognize, body)
        self.note(step="recognize_done", status=status)
        if status != 200:
            return {"http": status, "ans": ans}
        return {"ans": ans, "client": cl}

    async def gst(self, fr):
        return json.loads(await fr.js(GST))

    async def wait_canvas_change(self, fr, old_hash, timeout=4):
        t0 = time.time()
        while time.time() - t0 < timeout:
            await asyncio.sleep(0.25)
            try:
                h = await fr.js(HASH_JS)
            except Exception:
                return False
            if h != old_hash:
                return True
        return False

    async def click_point(self, fr, rect, p):
        x = round(rect["x"] + p["x"] * rect["w"])
        y = round(rect["y"] + p["y"] * rect["h"])
        await mclick(self.c, fr.sid, x, y)
        await asyncio.sleep(0.22)

    async def click_submit(self, fr, st, allow_skip=False):
        """Klik tombol submit/next hCaptcha. Label Skip sah dipakai kalau sudah ada pilihan."""
        subs = [b for b in st.get("submit", []) if b["t"].strip()]
        if not subs:
            return None
        b = next((x for x in subs if x["t"].strip().lower() in VERIFY_LABELS), None)
        if b is None:
            if allow_skip or not st.get("noselect", False):
                b = subs[0]
            else:
                return None
        await mclick(self.c, fr.sid, b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
        return b["t"]

    @staticmethod
    def pager_sig(pager):
        if not pager:
            return "0"
        cur = pager.index(max(pager))
        return f"{len(pager)}:{cur}"

    async def apply_area_points(self, fr, ans, pages):
        for pi, pg in enumerate(pages):
            st = await self.gst(fr)
            rect = await self.content_rect(fr, st)
            if rect is None:
                return "no_canvas"
            for p in (pg.get("points") or []):
                await self.click_point(fr, rect, p)
            st = await self.gst(fr)
            if st.get("noselect"):
                rect = await self.content_rect(fr, st) or rect
                for p in (pg.get("points") or []):
                    await self.click_point(fr, rect, p)
                st = await self.gst(fr)
            h_before = await fr.js(HASH_JS)
            sig_before = self.pager_sig(st.get("pager"))
            label = await self.click_submit(fr, st)
            self.note(step="area_submit", page=pi, label=label, pager=sig_before,
                      rect={k: round(rect[k], 1) for k in ("x", "y", "w", "h")})
            if label is None:
                return "no_submit"
            if pi < len(pages) - 1:
                # tunggu halaman benar-benar berganti: pager atau gambar berubah
                t0 = time.time()
                turned = False
                while time.time() - t0 < 5:
                    await asyncio.sleep(0.25)
                    try:
                        st2 = await self.gst(fr)
                        h2 = await fr.js(HASH_JS)
                    except Exception:
                        break
                    if self.pager_sig(st2.get("pager")) != sig_before or h2 != h_before:
                        turned = True
                        break
                await asyncio.sleep(0.35)
                self.note(step="area_page_turn", page=pi, turned=turned,
                          waited=round(time.time() - t0, 2))
            else:
                await asyncio.sleep(1.8)
        return "done"

    def pick_rect(self, st):
        canv = [c for c in st.get("canv", []) if c["w"] > 150]
        if canv:
            return max(canv, key=lambda c: c["w"] * c["h"])
        return None

    async def content_rect(self, fr, st=None):
        """Rect area gambar di dalam canvas (alpha > 0), fallback canvas penuh."""
        if st is None:
            st = await self.gst(fr)
        c = self.pick_rect(st)
        if c is None:
            return None
        try:
            info = json.loads(await fr.js(BBOX_JSS) or "null")
        except Exception:
            return c
        if not info or not info.get("box"):
            return c
        samples = max(1, (info["w"] // 2) * (info["h"] // 2))
        if info.get("cnt", 0) < samples * 0.05:
            return c
        b = info["box"]
        sx = c["w"] / info["w"]
        sy = c["h"] / info["h"]
        return {"x": c["x"] + b["x"] * sx, "y": c["y"] + b["y"] * sy,
                "w": b["w"] * sx, "h": b["h"] * sy}

    async def apply_grid(self, fr, ans):
        action = ans.get("action") or {}
        kind = action.get("action")
        st = await self.gst(fr)
        if kind == "refresh":
            if st.get("refresh"):
                await mclick(self.c, fr.sid, st["refresh"]["x"], st["refresh"]["y"])
            return "refresh"
        if kind == "click_tiles":
            tiles = st.get("tiles") or []
            tiles_ans = action.get("tiles") or []
            counts = action.get("counts") or []
            old_hash = await fr.js(HASH_JS)
            for i, idx in enumerate(tiles_ans):
                if not (0 <= idx < len(tiles)):
                    continue
                n = counts[i] if i < len(counts) and isinstance(counts[i], int) else 1
                for _ in range(max(1, min(n, 3))):
                    t = tiles[idx]
                    await mclick(self.c, fr.sid, t["x"], t["y"])
                    await asyncio.sleep(0.18)
            st = await self.gst(fr)
            label = await self.click_submit(fr, st)
            if label is None:
                return "no_submit"
            await asyncio.sleep(1.8)
            return "done"
        if kind == "click_points_top":
            rect = await self.content_rect(fr, st)
            if rect is None:
                return "no_canvas"
            pts = action.get("points") or []
            old_hash = await fr.js(HASH_JS)
            for p in pts:
                await self.click_point(fr, rect, p)
            st = await self.gst(fr)
            label = await self.click_submit(fr, st)
            if label is None:
                return "no_submit"
            await asyncio.sleep(1.8)
            return "done"
        if kind in ("click_area_next", "retry_verify"):
            label = await self.click_submit(fr, st)
            if label is None:
                return "no_submit"
            await asyncio.sleep(2.0)
            return "done"
        return f"unhandled_action:{kind}"

    async def apply_drag(self, fr, ans):
        self.note(step="drag_start")
        st = await self.gst(fr)
        rect = await self.content_rect(fr, st)
        if rect is None:
            return "no_canvas"
        moves = ans.get("moves") or []
        if not moves:
            return "no_moves"
        for mv in moves:
            f, t = mv.get("from") or {}, mv.get("to") or {}
            x1 = round(rect["x"] + f.get("x", 0) * rect["w"])
            y1 = round(rect["y"] + f.get("y", 0) * rect["h"])
            x2 = round(rect["x"] + t.get("x", 0) * rect["w"])
            y2 = round(rect["y"] + t.get("y", 0) * rect["h"])
            await mdrag(self.c, fr.sid, x1, y1, x2, y2)
            await asyncio.sleep(0.5)
        self.note(step="drag_done")
        await asyncio.sleep(0.8)
        st = await self.gst(fr)
        if not st.get("noselect") and st.get("submit"):
            label = await self.click_submit(fr, st)
            if label:
                await asyncio.sleep(1.8)
        return "done"

    async def apply(self, fr, ans):
        route = ans.get("route")
        if route == "refresh":
            st = await self.gst(fr)
            if st.get("refresh"):
                await mclick(self.c, fr.sid, st["refresh"]["x"], st["refresh"]["y"])
            return "refresh"
        if route == "drag":
            return await self.apply_drag(fr, ans)
        if route == "grid":
            return await self.apply_grid(fr, ans)
        pages = ans.get("pages")
        if pages:
            return await self.apply_area_points(fr, ans, pages)
        return f"unhandled_route:{route}"

    async def run(self, host, trigger=None, timeout=150, log=None):
        self.host = host
        self.used_at = 0
        t_start = time.time()
        rounds = []

        def note(**kw):
            if log is not None:
                log.append({**kw, "t": round(time.time() - t_start, 2)})

        # 1. hook frame challenge yang sudah ada (widget lama)
        await self.hook_new()

        # 2. klik Start trial (checkbox hCaptcha muncul)
        if trigger:
            r = await trigger()
            note(step="trigger", result=r)
            if r not in ("clicked", None):
                return {"ok": False, "error": f"trigger:{r}", "log": log}

        # 3. klik checkbox hCaptcha bila widget checkbox muncul
        clicked_checkbox = False
        t0 = time.time()
        while time.time() - t0 < 10:
            await self.hook_new()
            cb = await self.checkbox_frame()
            if cb:
                sid, pos = cb
                await mclick(self.c, sid, pos["x"], pos["y"])
                clicked_checkbox = True
                note(step="checkbox", at=round(time.time() - t_start, 2))
                break
            # atau langsung ada capture dari widget invisible
            fr, cap = await self.wait_capture(self.used_at, 0.5)
            if cap:
                break
            await asyncio.sleep(0.05)

        last_reason = None
        while time.time() - t_start < timeout:
            fr, cap = await self.wait_capture(self.used_at, 8 if rounds else 6)
            if not cap:
                # cek apakah page sudah lanjut
                if await self.page_moved():
                    return {"ok": True, "rounds": rounds, "checkbox": clicked_checkbox}
                last_reason = "no_capture"
                break
            self.used_at = cap.get("at") or int(time.time() * 1000)
            res = await self.solve_round(fr, cap)
            if "ans" not in res:
                note(round=len(rounds), http=res.get("http"), err=res.get("ans"))
                return {"ok": False, "error": "recognize_failed", "detail": res,
                        "rounds": rounds, "log": log}
            ans = res["ans"]
            applied = await self.apply(fr, ans)
            post = {}
            try:
                st2 = await self.gst(fr)
                post = {"prompt": st2.get("prompt", "")[:60],
                        "noselect": st2.get("noselect"),
                        "submit": [b["t"] for b in st2.get("submit", [])],
                        "body": (await fr.js(
                            "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,120)"))}
            except Exception as e:
                post = {"gone": str(e)[:60]}
            rounds.append({"route": ans.get("route"), "applied": applied,
                           "session": ans.get("session"), "ans": ans, "post": post})
            note(round=len(rounds), route=ans.get("route"), applied=applied, post=post)
            if applied.startswith("unhandled") or applied.startswith("no_"):
                last_reason = applied
                break
            await asyncio.sleep(0.4)

        moved = await self.page_moved()
        return {"ok": bool(moved), "rounds": rounds, "checkbox": clicked_checkbox,
                "reason": last_reason, "log": log}

    async def page_moved(self):
        try:
            url = await self.pjs("location.href")
        except Exception:
            return False
        return not url or "checkout.stripe.com" not in str(url)


async def solve_checkout(cdp_url, trigger_javascript=None, timeout=150):
    """Selesaikan hCaptcha di halaman checkout Stripe satu profil.

    trigger_javascript: ekspresi JS opsional dijalankan di halaman (mis. klik Start trial).
    """
    c = await vl.connect(cdp_url)
    try:
        infos = await targets(c)
        page = next((t for t in infos if t["type"] == "page"
                     and "checkout.stripe.com" in t.get("url", "")), None)
        if page is None:
            return {"ok": False, "error": "no_checkout_page"}
        psid = await vl.attach(c, page["targetId"])
        pjs = vl.mk_js(c, psid)

        async def trigger():
            if not trigger_javascript:
                return None
            if trigger_javascript == "start_trial":
                hs = await map_habanero(c, psid)
                if hs is None:
                    return "no_habanero"
                hjs = vl.mk_js(c, hs)
                return str(await hjs(
                    "(()=>{const b=[...document.querySelectorAll('button')]"
                    ".find(e=>/^\\s*Start trial\\s*$/i.test(e.innerText||''));"
                    "if(!b)return 'no'; if(b.disabled)return 'disabled';"
                    "b.click(); return 'clicked';})()"))
            return str(await pjs(trigger_javascript))

        log = []
        solver = Solver(c, psid, pjs, log=log)
        res = await solver.run("checkout.stripe.com", trigger=trigger,
                               timeout=timeout, log=log)
        res["log"] = log
        try:
            res["url"] = await pjs("location.href")
        except Exception:
            pass
        return res
    finally:
        await c.ws.close()
