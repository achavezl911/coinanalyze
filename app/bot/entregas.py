"""LO QUE SE CONTESTA Y NO LLEGA, Y LO QUE ESTA ABIERTO Y NO SE PUEDE EVALUAR (LEC-1, BOT1-N17 y BOT1-N16). Bot hereda de Entregas.

LA COLA. La respuesta a una orden, el texto de una evaluacion, el escalado y el aviso de la sombra se mandaban una vez y nadie miraba si
habian llegado. Ahora lo que Telegram rechaza espera aqui, con la regla de los cierres (al_dia.py, BOT-1): se reintenta en orden, si no se
sabe si llego no se repite (AV-LIQ R5) y va en el estado, que un reinicio ni lo pierde ni lo repite. Pero caduca: tarde ya no sirve. Lo
caducado no sale y se cuenta en /estado.

  un mensaje de mas de 4000 caracteres se manda en trozos, y en la cola solo quedan los que faltan: lo que llego no se repite
  un 429 para la cola entera hasta la hora que pide; un 400 o un 413 es de ESE mensaje y los demas siguen

EL SUSPENSO. Una posicion abierta que el bot no puede seguir (su vida en el libro da un error, o el tic fallo con ella) no esta en self.pos, y
/evalua decia que no habia ninguna. `en_suspenso` guarda desde cuando y por que, y si se pidio evaluarla: sale en cuanto vuelve."""

from __future__ import annotations

import logging
import time

from app.bot.errores import limpia, nombra

log = logging.getLogger("app.bot")
VALE_S = {"respuesta": 600, "evaluacion": 3600, "escalado": 3600, "sombra": 3600}
TROZO = 4000  # Telegram corta a 4096 (Telegram.manda)
PAUSAS = (5.0, 15.0, 30.0, 60.0)  # s entre intentos de la cola; la ultima se repite hasta que caduca
SUYOS = (400, 413)  # el mensaje no vale tal como esta: no dice nada de los demas
CUENTA_S = 86400  # lo caducado se cuenta un dia


def entero(x) -> bool:
    return isinstance(x, dict) and x.get("que") in VALE_S and isinstance(x.get("creado"), (int, float)) \
        and isinstance(x.get("trozos"), list) and all(isinstance(t, str) for t in x["trozos"])


class Entregas:
    def nace_entregas(self):
        self.cola: list = []  # {"que", "trozos": los que faltan, "creado", "intentos", "proximo"}
        self.caducados: list = []  # [cuando, que] de cada uno que no salio
        self.vaciando = False
        self.en_suspenso: dict = {}  # clave -> {"desde", "causa", "pedida"}
        self.suspenso_antes: dict = {}

    def restaura_entregas(self, guardado):
        """Lo guardado, delante de lo que se haya juntado mientras el estado no se podia cargar. Lo que no se entiende, fuera."""
        g = guardado if isinstance(guardado, dict) else {}
        x = g["entregas"] if isinstance(g.get("entregas"), dict) else {}
        cola, cad, sus = x.get("cola"), x.get("caducados"), x.get("en_suspenso")
        self.cola[:0] = [self._pieza(p["que"], p["trozos"], p["creado"]) for p in cola if entero(p)] if isinstance(cola, list) else []
        self.caducados[:0] = [c for c in cad if isinstance(c, list) and len(c) == 2 and c[1] in VALE_S] if isinstance(cad, list) else []
        self.en_suspenso = {k: v for k, v in sus.items() if isinstance(v, dict) and v.get("desde")} | self.en_suspenso if isinstance(sus, dict) \
            else self.en_suspenso

    def entregas_estado(self) -> dict:
        self.caducados = [c for c in self.caducados if time.time() - c[0] < CUENTA_S]
        return {"cola": self.cola, "caducados": self.caducados, "en_suspenso": self.en_suspenso}

    # ---------- la cola ----------
    @staticmethod
    def _pieza(que: str, trozos: list, creado: float) -> dict:
        """`trozos`, los que faltan por llegar; `suyo`, si lo que Telegram rechaza es este mensaje y no todos."""
        return {"que": que, "trozos": trozos, "creado": creado, "intentos": 0, "proximo": 0.0, "suyo": False}

    async def entrega(self, texto: str, que: str):
        """Manda, y lo que Telegram no reciba queda en la cola. Con algo esperando delante, va detras: sale en su orden."""
        texto = limpia(texto)
        p = self._pieza(que, [texto[i:i + TROZO] for i in range(0, max(len(texto), 1), TROZO)], time.time())
        detras = self.tg and (self.cola or self._pide_esperar(p["creado"]))
        if not detras and (await self._intenta(p) or not self.tg):
            return
        self.cola.append(p)
        await self._guarda_entregas()
        if detras:  # quien contesta no espera a que se cumpla la pausa de los de delante: puede que Telegram ya este bien
            for x in self.cola:
                x["proximo"] = x["proximo"] if x["suyo"] else 0.0
            await self.di_pendientes()

    async def _intenta(self, p: dict) -> bool:
        """Los trozos que faltan, uno a uno. True si no queda ninguno: cada uno sale de la lista en cuanto llega, o no se sabe si llego."""
        while p["trozos"]:
            if self.tg:
                self.tg.codigo = None
            llego, nota = await self._manda_sin_repetir(p["trozos"][0])
            if not llego:
                p["suyo"] = self.tg is not None and self.tg.codigo in SUYOS
                p["intentos"] += 1
                p["proximo"] = time.time() + PAUSAS[min(p["intentos"], len(PAUSAS)) - 1]
                return False
            if nota:
                self.anota("TELEGRAM", f"no se si llego: {p['trozos'][0].split(chr(10))[0]}", f"{p['que']} sin confirmar")
            p["trozos"].pop(0)
        return True

    async def di_pendientes(self):
        """Una pasada por la cola: lo caducado sale de ella y se cuenta; lo demas se manda, en orden. Un rechazo para la pasada, que es
        Telegram quien falla; si es de ese mensaje (SUYOS), se sigue con el siguiente."""
        if not self.cola or self.vaciando:
            return
        self.vaciando, movido, parado = True, False, False
        try:
            for p in list(self.cola):
                ahora, faltaban = time.time(), len(p["trozos"])
                if caduco := ahora - p["creado"] > VALE_S[p["que"]]:
                    self.caducados.append([ahora, p["que"]])
                    log.warning("CAUSA=TELEGRAM_CADUCADO %s de hace %d s sin entregar, %d intentos", p["que"], ahora - p["creado"], p["intentos"])
                elif parado:  # de aqui en adelante solo se mira lo que ha caducado
                    continue
                elif self._pide_esperar(ahora) or ahora < p["proximo"]:
                    parado = self._pide_esperar(ahora) or not p["suyo"]
                    continue
                if caduco or await self._intenta(p):
                    self.cola, movido = [x for x in self.cola if x is not p], True
                else:
                    parado, movido = not p["suyo"], movido or len(p["trozos"]) < faltaban
        finally:
            self.vaciando = False
            if movido:
                await self._guarda_entregas()

    async def _guarda_entregas(self):
        """Nada mas moverse la cola: un reinicio no repite lo entregado ni pierde lo que espera."""
        try:
            await self.latido()
        except Exception as e:  # noqa: BLE001 - queda en memoria y lo guarda el latido siguiente
            self.anota("BASE", f"cola de entregas sin guardar: {nombra(e)}", "latido")

    def linea_entregas(self) -> str:
        """Para /estado; vacia si no hay nada que decir."""
        esp = [p["que"] for p in getattr(self, "cola", ())]
        cad = [c[1] for c in getattr(self, "caducados", ()) if time.time() - c[0] < CUENTA_S]
        partes = [f"{len(x)} {rotulo} ({', '.join(f'{q} {x.count(q)}' for q in VALE_S if q in x)})"
                  for x, rotulo in ((esp, "en espera de entregarse"), (cad, "sin entregar en 24 h, caducados")) if x]
        return " · mensajes: " + "; ".join(partes) if partes else ""

    # ---------- las posiciones en suspenso ----------
    def nueva_vuelta(self, suspensas: dict):
        """Lo que el libro deja en suspenso en este tic. La que ya lo estaba conserva su hora; la que ha vuelto, sale."""
        self.suspensas, self.suspenso_antes, self.en_suspenso = set(suspensas), self.en_suspenso, {}
        for clave, causa in suspensas.items():
            self.suspende(clave, causa)

    def suspende(self, clave: str, causa: str):
        antes = self.suspenso_antes.get(clave) or {}
        ahora = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()))
        self.en_suspenso[clave] = {"desde": antes.get("desde") or ahora, "causa": limpia(causa)[:160], "pedida": bool(antes.get("pedida"))}

    def al_volver(self, i: str, p: dict):
        """Un /evalua que la encontro en suspenso se cumple ahora, una vez. Si aun no se habia evaluado, ya sale sola."""
        if self.suspenso_antes.get(p["clave"], {}).pop("pedida", False) and i in self.evaluadas:
            self.lanza(self.evalua(p, "a peticion"), f"evalua {i}")

    async def evalua_a_peticion(self, activo: str | None) -> str:
        """Las abiertas de `activo` (sin el, todas). La que no se puede evaluar ahora lo dice: cual, desde cuando y por que."""
        ps = [p for p in self.pos.values() if activo in (None, p["symbol"])]
        claves = {p["clave"] for p in self.pos.values()}
        fuera = [p for p in self.bybit_ultima or [] if activo in (None, p["symbol"]) and p["clave"] not in claves]
        for p in ps:
            await self.evalua(p, "a peticion")
        lineas = []
        for p in fuera:
            x = self.en_suspenso.get(p["clave"])
            quien = f"{p['symbol']} {'LARGO' if p['lado'] > 0 else 'CORTO'}: abierta, pero ahora no se puede evaluar"
            if x is None:  # leida, y el tic no ha acabado con ella
                lineas.append(f"{quien}: aun no se ha terminado de leer. Se evaluara con su primera lectura completa.")
                continue
            x["pedida"] = True
            lineas.append(f"{quien}. Su seguimiento esta en suspenso desde {x['desde'][:10]} {x['desde'][11:16]}Z ({x['causa']})."
                          " Se evaluara en cuanto vuelvan sus datos.")
        return "\n".join(lineas) or ("" if ps else "no hay posicion abierta que evaluar")
