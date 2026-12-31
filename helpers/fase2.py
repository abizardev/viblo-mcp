"""Fase 2 — pilih plan Ultra, lewati add-ons."""
import asyncio


async def read_page(js):
    return await js("""JSON.stringify({
      url:location.href,
      buttons:[...document.querySelectorAll('button,a')]
        .filter(e=>e.offsetParent!==null)
        .map(e=>(e.innerText||'').trim().replace(/\\s+/g,' '))
        .filter(Boolean).slice(0,40)
    })""")


async def pick_ultra(js):
    r = await js("""(()=>{
      const b=[...document.querySelectorAll('button,a')].find(e=>
        /(ultra|get ultra|choose ultra|select ultra)/i.test((e.innerText||'').trim())
        && e.offsetParent!==null);
      if(!b) return 'no-ultra';
      if(b.disabled) return 'ultra-disabled';
      b.click(); return 'clicked:'+(b.innerText||'').trim().slice(0,30);
    })()""")
    await asyncio.sleep(6)
    return r


async def skip_addons(js):
    r = await js("""(()=>{
      const re=/^(skip( this)?|no thanks|maybe later|not now)$/i;
      const b=[...document.querySelectorAll('button,a')].find(e=>
        re.test((e.innerText||'').trim()) && e.offsetParent!==null);
      if(!b) return 'no-skip';
      b.click(); return 'skipped';
    })()""")
    await asyncio.sleep(3)
    return r


async def run_fase2(c, sid):
    """Return dict hasil. URL checkout sebagai penanda lulus."""
    from vl import mk_js
    js = mk_js(c, sid)
    out = {"page": await read_page(js)}
    out["ultra"] = await pick_ultra(js)
    out["url"] = await js("location.href")
    out["skip"] = await skip_addons(js)
    out["url_after"] = await js("location.href")
    return out
