"""OJO-11 · que textos salen recortados en el panel de verdad (index.html, app.css y sus js) a un ancho dado.

Firefox sin ventana por WebDriver BiDi contra un servidor local que solo sirve static/ y contesta 404 a /api.
    python ojo11_recorte.py <carpeta de trabajo> <guion.js> <ancho> [ancho...]   ->  una linea JSON por ancho
"""
import asyncio
import functools
import http.server
import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import websockets

RAIZ = Path(__file__).resolve().parents[1]
MIDE = """(() => { const f = []; for (const e of document.querySelectorAll('main *')) {
  if (e.children.length || !e.textContent) continue;
  const n = e.firstChild, r = document.createRange(), borde = e.getBoundingClientRect().right - 9;  // 9 px: los puntos suspensivos
  const corta = e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX === 'hidden';
  let k = n.length;
  if (corta) { for (k = 0; k < n.length; k++) { r.setStart(n, k); r.setEnd(n, k + 1); if (r.getBoundingClientRect().right > borde) break; } }
  f.push({texto: e.textContent, se_ve: e.textContent.slice(0, k), corta, cabe: e.clientWidth, pide: e.scrollWidth,
          title: e.title || e.parentElement.title || ''}); }
  return JSON.stringify(f); })()"""

# FIN1-N4 · En cualquier pagina: las letras que caen fuera de la caja de un antepasado que corta (overflow hidden o clip) y a las que no se
# llega desplazando. Lo que solo es para el lector de pantalla (cajas de 1 px) no cuenta.
CORTA = """(() => { const f = [], w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = w.nextNode(); n; n = w.nextNode()) { const e = n.parentElement, texto = n.textContent;
    if (!texto.trim() || !e.checkVisibility() || e.closest('script,style,noscript,option,dialog:not([open])')) continue;
    const cajas = []; let oculto = false;
    for (let a = e; a && a !== document.documentElement; a = a.parentElement) { const s = getComputedStyle(a), b = a.getBoundingClientRect();
      if (/hidden|clip/.test(s.overflowX + s.overflowY) && b.width <= 1) oculto = true;
      if (/auto|scroll/.test(s.overflowX + s.overflowY)) break;
      if (/hidden|clip/.test(s.overflowX + s.overflowY)) cajas.push([a, b]); }
    if (oculto || !cajas.length) continue;
    const r = document.createRange(); let ve = '', por = null;
    for (let k = 0; k < texto.length; k++) { r.setStart(n, k); r.setEnd(n, k + 1); const c = r.getBoundingClientRect();
      const mala = c.width ? cajas.find(([, b]) => c.right > b.right + 1 || c.bottom > b.bottom + 3 || c.left < b.left - 1 || c.top < b.top - 3) : null;
      if (mala) por ||= mala[0]; else if (!por) ve += texto[k]; }
    if (por) f.push({ texto, se_ve: ve, por: por.id ? '#' + por.id : '.' + por.className, title: (e.closest('[title]') || {}).title || '' }); }
  return JSON.stringify(f); })()"""


class Sirve(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        ruta = path.split("?")[0].lstrip("/")
        pagina = RAIZ / "static" / {"panel": "index.html"}.get(ruta, f"{ruta}.html")
        return str(RAIZ / ruta) if ruta.startswith("static/") else str(pagina) if ruta.isalpha() and pagina.is_file() else "/nada"

    def log_message(self, *_):
        pass


async def mide(trabajo: Path, guion: str, anchos: list[int], puerto=23711, pagina="panel", sonda=MIDE):
    perfil = trabajo / "ff"
    shutil.rmtree(perfil, ignore_errors=True)
    perfil.mkdir(parents=True)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Sirve, directory=str(RAIZ)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ff = subprocess.Popen(["nice", "-n", "10", "firefox", "--headless", "--no-remote", "--profile", str(perfil),
                           f"--remote-debugging-port={puerto}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    salida = {}
    try:
        for _ in range(60):
            try:
                ws = await websockets.connect(f"ws://127.0.0.1:{puerto}/session", max_size=None)
                break
            except OSError:
                await asyncio.sleep(1)
        n = 0

        async def manda(metodo, **k):
            nonlocal n
            n += 1
            await ws.send(json.dumps({"id": n, "method": metodo, "params": k}))
            while True:
                m = json.loads(await ws.recv())
                if m.get("id") == n:
                    assert m["type"] == "success", m
                    return m["result"]

        await manda("session.new", capabilities={})
        ctx = (await manda("browsingContext.getTree"))["contexts"][0]["context"]
        for ancho in anchos:
            await manda("browsingContext.setViewport", context=ctx, viewport={"width": ancho, "height": 900})
            await manda("browsingContext.navigate", context=ctx, url=f"http://127.0.0.1:{srv.server_port}/{pagina}", wait="complete")
            await asyncio.sleep(1)
            for js in (guion, sonda):
                r = await manda("script.evaluate", expression=js, target={"context": ctx}, awaitPromise=False)
                assert r["type"] == "success", r
            salida[ancho] = json.loads(r["result"]["value"])
        await ws.close()
    finally:
        ff.terminate()
        ff.wait(20)
        srv.shutdown()
        shutil.rmtree(perfil, ignore_errors=True)
    return salida


if __name__ == "__main__":
    d = asyncio.run(mide(Path(sys.argv[1]), Path(sys.argv[2]).read_text(), [int(x) for x in sys.argv[3:]]))
    for a, f in d.items():
        print(a, len(f))
        for x in (x for x in f if x["corta"]):
            print("   ", json.dumps(x, ensure_ascii=False))
