"""Jalankan fase 2 (pilih Ultra + lewati add-ons) untuk satu akun.

Dipakai setelah login/OTP selesai: buka viblo.ai/postsign lalu klik Ultra.
"""
import asyncio
import json
import os
import sys

VIBLO_DIR = os.environ.get("VIBLO_DIR", os.path.expanduser("~/viblo"))
sys.path.insert(0, VIBLO_DIR)
import vl
from fase2 import run_fase2


async def run(key):
    tabs = json.load(open(os.path.join(VIBLO_DIR, "tabs.json")))
    t = tabs[key]
    c = await vl.connect(t["cdp"])
    try:
        sid = await vl.attach(c, t["targetId"])
        await vl.mk_js(c, sid)("location.href")
        await c.call("Page.navigate", sid=sid, url="https://viblo.ai/postsign")
        await asyncio.sleep(9)
        sid = await vl.attach(c, t["targetId"])
        return await run_fase2(c, sid)
    finally:
        await c.ws.close()


async def main():
    keys = sys.argv[1:]
    results = await asyncio.gather(*(run(k) for k in keys), return_exceptions=True)
    for key, r in zip(keys, results):
        if isinstance(r, Exception):
            print(key, "ERR", type(r).__name__, str(r)[:120])
        else:
            print(key, json.dumps(r))


asyncio.run(main())
