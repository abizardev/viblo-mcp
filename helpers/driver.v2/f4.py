#!/usr/bin/env python3
"""Fase 4 — isi form kartu Stripe di iframe habanero, preflight, lalu submit.

Iframe dipetakan dari frameId DOM parent, bukan urutan Target.getTargets:
empat akun berjalan paralel dan urutan target tidak stabil.

Tahap:
    python3 f4.py --fill     isi + preflight, tidak menyentuh tombol
    python3 f4.py --submit   klik Start trial lalu berhenti di hCaptcha

Satu koneksi CDP per akun.
"""
import argparse
import asyncio
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import vl
from accounts import ACCOUNTS, BILLING, CARD

VIBLO_DIR = os.environ.get("VIBLO_DIR", os.path.expanduser("~/viblo"))
TABS = os.path.join(VIBLO_DIR, "tabs.json")


def tabs():
    p = TABS
    return json.load(open(p)) if os.path.exists(p) else {}


async def map_habanero(c, psid):
    """sessionId iframe kartu untuk tab ini. Dicocokkan lewat frameId."""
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
        raise RuntimeError("iframe habanero tidak ada di DOM tab")

    infos = (await c.call("Target.getTargets"))["targetInfos"]
    for t in infos:
        if t["type"] != "iframe" or "habanero" not in t.get("url", ""):
            continue
        sid_i = (await c.call("Target.attachToTarget", targetId=t["targetId"], flatten=True))["sessionId"]
        ft = await c.call("Page.getFrameTree", sid=sid_i)
        if ft["frameTree"]["frame"]["id"] == fid:
            return sid_i
    raise RuntimeError("iframe habanero tidak dipetakan ke target")


FIELDS = """JSON.stringify([...document.querySelectorAll('input,select')]
  .filter(e=>e.offsetParent!==null)
  .map(e=>({key:e.name||e.id||e.autocomplete||'', t:e.type, ph:e.placeholder||'', req:!!e.required})))"""

# Accordion metode bayar tertutup: field kartu belum dirender sampai "Card" diklik.
EXPAND = """(()=>{
  const sel='input[name=number]';
  if(document.querySelector(sel)) return 'already';
  const w=document.querySelector('[data-testid=payment-accordion-wrapper]');
  if(!w) return 'no-accordion';
  const items=[...w.querySelectorAll('button,[role=button],label,input[type=radio]')]
    .filter(e=>e.offsetParent!==null);
  const card=items.find(e=>/card/i.test(e.innerText||'')) || items[0];
  if(!card) return 'no-items';
  card.click();
  return 'clicked:'+((card.innerText||'').trim().slice(0,20));
})()"""

WAIT_NUMBER = "!!document.querySelector('input[name=number]')"

SET = """(()=>{
  const el=document.querySelector(%s);
  if(!el) return 'miss';
  const proto = el.tagName==='SELECT' ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  const d=Object.getOwnPropertyDescriptor(proto,'value').set;
  el.focus();
  d.call(el,'');
  el.dispatchEvent(new Event('input',{bubbles:true}));
  d.call(el,%s);
  el.dispatchEvent(new Event('input',{bubbles:true}));
  el.dispatchEvent(new Event('change',{bubbles:true}));
  el.blur();
  return 'ok';
})()"""

COUNTRY = """(()=>{
  const s=document.querySelector('select[name=country],select[name=billingCountry],select[autocomplete=country]');
  if(!s) return 'no-select';
  s.focus();
  s.value=%s;
  s.dispatchEvent(new Event('input',{bubbles:true}));
  s.dispatchEvent(new Event('change',{bubbles:true}));
  return s.value;
})()"""

OPTIN = """(()=>{
  const k=document.querySelector('input[name=linkOptIn],input[name=savePaymentDetails]');
  if(!k) return 'no-optin';
  if(k.checked) k.click();
  return String(k.checked);
})()"""

PREFLIGHT = """JSON.stringify({
  vals:[...document.querySelectorAll('input,select')].filter(e=>e.name && e.offsetParent!==null)
    .map(e=>e.name+'='+(e.value||'')),
  invalid:document.querySelectorAll('[aria-invalid=true]').length,
  alerts:[...document.querySelectorAll('[role=alert]')].map(e=>e.innerText.trim()).filter(Boolean),
  btn:[...document.querySelectorAll('button')].filter(b=>/start trial|subscribe|pay/i.test(b.innerText)).map(b=>b.disabled)[0],
  hasNumber: !!document.querySelector('input[name=number]'),
  cardVals:['number','expiry','cvc','name'].map(n=>{
    const e=document.querySelector('input[name='+n+']');
    return n+'='+((e&&e.value)||'');
  })
})"""

SUBMIT = """(()=>{
  const b=[...document.querySelectorAll('button')].find(e=>
    /start trial|subscribe|pay/i.test(e.innerText||''));
  if(!b) return 'no-btn';
  if(b.disabled) return 'disabled';
  b.click(); return 'clicked';
})()"""

CAPTCHA = """JSON.stringify({
  url: location.href,
  frames: [...document.querySelectorAll('iframe')].map(f=>f.src).filter(s=>/hcaptcha|human-security/i.test(s))
})"""

# selector per name, dengan cadangan id/autocomplete untuk field Stripe
SEL = {
    "email": '[name=email],input[type=email]',
    "number": '[name=number]',
    "expiry": '[name=expiry]',
    "cvc": '[name=cvc]',
    "name": '[name=name]',
    "address": '[name=addressLine1],[name=address],[name=line1]',
    "city": '[name=locality],[name=city],[name=addressLevel2]',
    "state": '[name=administrativeArea],[name=state],[name=addressLevel1]',
    "postalCode": '[name=postalCode],[name=postal_code],[name=postal]',
    "phone": '[name=phone]',
}


async def fill_account(account):
    key = account["key"]
    target = tabs().get(key, {}).get("targetId")
    if not target:
        return {"key": key, "err": "tidak ada targetId"}

    c = await vl.connect(tabs().get(key, {}).get("cdp"))
    try:
        psid = await vl.attach(c, target)
        pjs = vl.mk_js(c, psid)
        out = {"key": key, "email": account["email"]}

        url = str(await pjs("location.href"))
        if "checkout.stripe.com" not in url:
            return {"key": key, "err": f"bukan halaman Stripe: {url[:60]}"}

        csid = await map_habanero(c, psid)
        cjs = vl.mk_js(c, csid)

        out["expand"] = await cjs(EXPAND)
        for _ in range(12):
            if await cjs(WAIT_NUMBER):
                break
            await asyncio.sleep(1)
        out["card_ready"] = await cjs(WAIT_NUMBER)
        if not out["card_ready"]:
            return {"key": key, "err": f"field kartu tidak muncul (expand={out['expand']})"}

        out["country"] = await cjs(COUNTRY % json.dumps(BILLING["country"]))
        await asyncio.sleep(3)
        out["fields"] = json.loads(await cjs(FIELDS))

        values = {
            "email": account["email"],
            "number": CARD["number"],
            "expiry": CARD["expiry"],
            "cvc": CARD["cvc"],
            "name": CARD["name_on_card"],
            "address": BILLING["address"],
            "city": BILLING["city"],
            "state": BILLING["province"],
            "postalCode": BILLING["postal"],
            "phone": BILLING["phone"],
        }
        filled = {}
        for name, sel in SEL.items():
            if name in ("email", "address", "city", "state", "phone"):
                continue          # tidak dirender Stripe untuk country=ID
            filled[name] = await cjs(SET % (json.dumps(sel), json.dumps(str(values[name]))))
            await asyncio.sleep(0.15)
        out["filled"] = filled
        out["optin"] = await cjs(OPTIN)
        await asyncio.sleep(1)
        out["preflight"] = json.loads(await cjs(PREFLIGHT))

        # Stripe: nomor HP hanya diminta bila Link aktif. Kalau muncul, isi.
        if await cjs("!!document.querySelector('input[name=phone]')"):
            out["phone"] = await cjs(SET % (json.dumps(SEL["phone"]), json.dumps(BILLING["phone"])))
        return out
    finally:
        await c.ws.close()


async def submit_account(account):
    key = account["key"]
    target = tabs().get(key, {}).get("targetId")
    c = await vl.connect(tabs().get(key, {}).get("cdp"))
    try:
        psid = await vl.attach(c, target)
        pjs = vl.mk_js(c, psid)
        csid = await map_habanero(c, psid)
        cjs = vl.mk_js(c, csid)
        clicked = await cjs(SUBMIT)
        await asyncio.sleep(15)
        state = json.loads(await pjs(CAPTCHA))
        return {"key": key, "email": account["email"], "clicked": clicked, **state}
    finally:
        await c.ws.close()


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fill", action="store_true")
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()

    accounts = [a for a in ACCOUNTS if not args.only or a["key"] in args.only]

    if args.fill or not args.submit:
        results = await asyncio.gather(*[fill_account(a) for a in accounts], return_exceptions=True)
        for r in results:
            if isinstance(r, Exception):
                print(f"ERROR {type(r).__name__}: {r}")
                continue
            if r.get("err"):
                print(f"[{r['key']}] GAGAL {r['err']}")
                continue
            pf = r["preflight"]
            card_ok = all(v and not v.endswith("=") for v in pf["cardVals"])
            ok = (pf["hasNumber"] and card_ok and pf["invalid"] == 0
                  and not pf["alerts"] and pf["btn"] is False)
            print(f"[{r['key']}] {r['email']} expand={r['expand']} country={r['country']} optin={r['optin']}")
            print(f"    filled={r['filled']}")
            print(f"    card={pf['cardVals']} invalid={pf['invalid']} alerts={pf['alerts']} btn_disabled={pf['btn']}")
            vl.patch_state(r["key"], stage="stripe-filled" if ok else "stripe-needs-fix",
                           preflight=pf, filled=r["filled"])
            print(f"    LULUS={ok}")

    if args.submit:
        results = await asyncio.gather(*[submit_account(a) for a in accounts], return_exceptions=True)
        for r in results:
            if isinstance(r, Exception):
                print(f"ERROR {type(r).__name__}: {r}")
                continue
            cap = bool(r["frames"])
            print(f"[{r['key']}] {r['email']} submit={r['clicked']} hcaptcha={cap} url={r['url'][:70]}")
            vl.patch_state(r["key"], stage="hcaptcha" if cap else "submit-returned",
                           submit=r["clicked"], captcha=cap, url=r["url"])


if __name__ == "__main__":
    asyncio.run(main())
