"""Klien CDP untuk Viblo. Satu koneksi, request serial."""
import asyncio
import json
import os
import urllib.request

import websockets

CDP = os.environ.get("VL_CDP", "http://127.0.0.1:9223")
STATE = os.path.expanduser("~/viblo/state.json")


def load_state():
    if not os.path.exists(STATE):
        return {}
    with open(STATE) as f:
        return json.load(f)


def save_state(state):
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, STATE)


def patch_state(key, **fields):
    """Tulis sebagian field untuk satu akun tanpa menyentuh akun lain."""
    st = load_state()
    st.setdefault(key, {}).update(fields)
    save_state(st)
    return st[key]


class Conn:
    def __init__(self, ws):
        self.ws = ws
        self.n = 0
        self.events = []

    async def call(self, method, sid=None, **params):
        self.n += 1
        msg = {"id": self.n, "method": method, "params": params}
        if sid:
            msg["sessionId"] = sid
        await self.ws.send(json.dumps(msg))
        while True:
            r = json.loads(await asyncio.wait_for(self.ws.recv(), 30))
            if r.get("id") == self.n and "method" not in r:
                if "error" in r:
                    raise RuntimeError(r["error"])
                return r.get("result", {})
            self.events.append(r)

    def pop_events(self, method=None):
        if method is None:
            out, self.events = self.events, []
            return out
        out = [e for e in self.events if e.get("method") == method]
        self.events = [e for e in self.events if e.get("method") != method]
        return out

    async def pump(self, timeout=1.0):
        """Baca event yang masuk selama timeout tanpa memanggil method CDP."""
        deadline = asyncio.get_event_loop().time() + timeout
        while True:
            left = deadline - asyncio.get_event_loop().time()
            if left <= 0:
                return
            try:
                raw = await asyncio.wait_for(self.ws.recv(), left)
            except asyncio.TimeoutError:
                return
            r = json.loads(raw)
            self.events.append(r)

    async def click(self, sid, x, y):
        """Klik kiri di koordinat viewport. Dipakai tombol yang tidak rewel soal event."""
        for t in ("mouseMoved", "mousePressed", "mouseReleased"):
            await self.call("Input.dispatchMouseEvent", sid=sid, type=t,
                            x=x, y=y, button="left", clickCount=1)
            await asyncio.sleep(0.08)

    async def navigate(self, sid, url, settle=3, timeout=30):
        """Page.navigate ke target top-level, tunggu readyState complete."""
        await self.call("Page.navigate", sid=sid, url=url)
        for _ in range(timeout):
            await asyncio.sleep(1)
            js = mk_js(self, sid)
            if await js("document.readyState") == "complete":
                await asyncio.sleep(settle)
                return True
        return False


async def connect(url=None):
    ver = json.loads(urllib.request.urlopen((url or CDP) + "/json/version", timeout=15).read())
    ws = await websockets.connect(ver["webSocketDebuggerUrl"], max_size=None)
    return Conn(ws)


def mk_js(c, sid):
    """Evaluator JS untuk satu session. Selalu awaitPromise."""
    async def js(expr):
        r = await c.call("Runtime.evaluate", sid=sid, expression=expr,
                         returnByValue=True, awaitPromise=True)
        res = r.get("result", {})
        if r.get("exceptionDetails"):
            return "__EXC__" + str(r["exceptionDetails"].get("text"))
        return res.get("value")
    return js


async def tabs_with(c, fragment, kind="page"):
    infos = (await c.call("Target.getTargets"))["targetInfos"]
    return [t for t in infos if t["type"] == kind and fragment in t.get("url", "")]


async def attach(c, target_id):
    att = await c.call("Target.attachToTarget", targetId=target_id, flatten=True)
    return att["sessionId"]


async def new_context(c, url="https://viblo.ai/", wait=6):
    """Satu context = satu akun. disposeOnDetach=False wajib, kalau tidak sesi hilang."""
    br = await c.call("Target.createBrowserContext", disposeOnDetach=False)
    tgt = await c.call("Target.createTarget", url=url,
                       browserContextId=br["browserContextId"])
    await asyncio.sleep(wait)
    return br["browserContextId"], tgt["targetId"]
