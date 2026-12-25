"""CAP-9 · un cable a PostgreSQL que corta UNA conexion en su COMMIT: antes de que llegue al servidor, o cuando ya lo confirmo y la respuesta
aun no ha vuelto (ojo8_util.Cable). Tambien puede retener la respuesta para que quien la espera se cancele en medio."""

from __future__ import annotations

import asyncio

from ojo8_util import SOCKET, Base, Cable

__all__ = ["Base", "Cable", "Corte"]


class Corte(Cable):
    """`arma(como, salta)`: el COMMIT numero `salta` a partir de ahora se corta «antes» de que lo vea el servidor, «despues» de que lo confirme,
    o se queda «colgado»: confirmado y con la respuesta retenida hasta `suelta`."""

    def __init__(self) -> None:
        super().__init__()
        self.como, self.quedan, self.visto, self.suelta = None, 0, asyncio.Event(), asyncio.Event()

    def arma(self, como: str | None, salta: int = 0) -> None:
        self.como, self.quedan = como, salta
        self.visto.clear()
        self.suelta.clear()

    async def _cliente(self, r, w) -> None:
        sr, sw = await asyncio.open_unix_connection(SOCKET)
        estado = {"como": None}

        async def vuelta():
            while datos := await sr.read(65536):
                if estado["como"]:
                    self.cortados += 1
                    self.visto.set()
                    if estado["como"] != "colgado":
                        break
                    await self.suelta.wait()
                    estado["como"] = None
                w.write(datos)
            w.close()

        t = asyncio.create_task(vuelta())
        try:
            while datos := await r.read(65536):
                if self.como and b"COMMIT" in datos:
                    if self.quedan:
                        self.quedan -= 1
                    else:
                        estado["como"], self.como = self.como, None
                        if estado["como"] == "antes":
                            self.cortados += 1
                            self.visto.set()
                            break
                sw.write(datos)
        except (ConnectionError, OSError):
            pass
        sw.close() if estado["como"] == "antes" else await asyncio.wait([t], timeout=2)
        sw.close()
        w.close()
        t.cancel()
