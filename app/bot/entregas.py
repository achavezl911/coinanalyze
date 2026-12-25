"""LO QUE SE CONTESTA Y NO LLEGA, Y LO QUE ESTA ABIERTO Y NO SE PUEDE EVALUAR (LEC-1, BOT1-N17 y BOT1-N16). Bot hereda de Entregas.

LA COLA. La respuesta a una orden, el texto de una evaluacion, el escalado y el aviso de la sombra se mandaban una vez y nadie miraba si
habian llegado. Ahora lo que Telegram rechaza espera aqui, con la regla de los cierres (al_dia.py, BOT-1): se reintenta en orden y si no se
sabe si llego no se repite (AV-LIQ R5). Pero caduca: tarde ya no sirve. Lo caducado no sale y se cuenta en /estado.

EL TEXTO NO VA A bot_estado, que lo lee el rol de lectura (sql/schema.sql, ROL LECTURA): alli solo cuantos esperan y a que hora caduco cada
uno. Espera en FICHERO, en la carpeta de la unidad (StateDirectory) y solo para el bot (0600). Se escribe ANTES de cada envio, con lo que
esta saliendo marcado (`volando`), y despues: un reinicio a medias ni repite lo entregado ni pierde lo que espera, y de lo que volaba dice
que no sabe si llego. Un fichero roto o que falta es una cola vacia, y se dice y se cuenta. Sin carpeta, la cola va solo en memoria.

  un mensaje de mas de 4000 caracteres se manda en trozos, y en la cola solo quedan los que faltan: lo que llego no se repite
  un 429 para la cola entera hasta la hora que pide; un 400 o un 413 es de ESE mensaje y los demas siguen

EL SUSPENSO. Una posicion abierta que el bot no puede seguir (su vida en el libro da un error, o el tic fallo con ella) no esta en self.pos, y
/evalua decia que no habia ninguna. `en_suspenso` guarda desde cuando y por que, y si se pidio evaluarla: sale en cuanto vuelve."""

from __future__ import annotations

import json
import logging
import os
import time

from app.bot.errores import limpia, nombra

log = logging.getLogger("app.bot")
VALE_S = {"respuesta": 600, "evaluacion": 3600, "escalado": 3600, "sombra": 3600}
TROZO = 4000  # Telegram corta a 4096 (Telegram.manda)
PAUSAS = (5.0, 15.0, 30.0, 60.0)  # s entre intentos de la cola; la ultima se repite hasta que caduca
SUYOS = (400, 413)  # el mensaje no vale tal como esta: no dice nada de los demas
CUENTA_S = 86400  # lo caducado se cuenta un dia
FICHERO = "cola-entregas.json"


def entero(x) -> bool:
    return isinstance(x, dict) and x.get("que") in VALE_S and isinstance(x.get("creado"), (int, float)) \
        and isinstance(x.get("trozos"), list) and all(isinstance(t, str) for t in x["trozos"])


def suyos(x) -> list:
    """Los [cuando, que] que se entienden de una lista guardada."""
    return [c for c in x if isinstance(c, list) and len(c) == 2 and isinstance(c[0], (int, float)) and c[1] in VALE_S] if isinstance(x, list) else []


class Entregas:
    def nace_entregas(self, carpeta: str | None):
        self.cola: list = []  # {"que", "trozos": los que faltan, "creado", "intentos", "proximo", "suyo", "volando"}
        self.caducados: list = []  # [cuando, que] de cada uno que no salio
        self.vaciando = False
        self.en_suspenso: dict = {}  # clave -> {"desde", "causa", "pedida"}
        self.suspenso_antes: dict = {}
        self.fichero = os.path.join(carpeta.split(":")[0], FICHERO) if carpeta else None
        self.sin_cola = not self._lee_cola()  # lo que esperaba no se pudo leer: al cargar el estado se cuenta como no entregado

    def _lee_cola(self) -> bool:
        """La cola que dejo el bot anterior, una sola vez (carga() puede repetirse). De lo que se estaba mandando al parar no se sabe si llego."""
        if self.fichero is None:
            return False
        try:
            with open(self.fichero, encoding="utf-8") as f:
                x = json.load(f)
            if not (isinstance(x, dict) and isinstance(x.get("cola"), list) and all(entero(p) for p in x["cola"])):
                raise ValueError("no tiene la forma de una cola")
        except FileNotFoundError:
            return False
        except (OSError, ValueError) as e:
            self.anota("ESTADO", f"no pude leer la cola de entregas ({nombra(e)}): empieza vacia", "cola de entregas ilegible")
            return False
        self.caducados = suyos(x.get("caducados"))
        for p in x["cola"]:
            if p.get("volando") and p["trozos"]:
                self._no_se_si_llego(p)
                p["trozos"].pop(0)
            if p["trozos"]:
                self.cola.append(self._pieza(p["que"], p["trozos"], p["creado"]))
        self._guarda_cola()
        return True

    def _guarda_cola(self):
        """A un temporal y os.replace, sin await: un apagon no deja medio fichero ni dos tareas se pisan."""
        if self.fichero is None:
            return
        try:
            fd = os.open(f"{self.fichero}.tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                os.fchmod(fd, 0o600)
                json.dump({"cola": self.cola, "caducados": self.caducados}, f)
            os.replace(f"{self.fichero}.tmp", self.fichero)
        except OSError as e:
            self.anota("ESTADO", f"cola de entregas sin guardar, sigue en memoria: {nombra(e)}", "cola de entregas")
        else:
            self.bien("cola de entregas")

    def restaura_entregas(self, guardado):
        """De bot_estado, las posiciones en suspenso; y si la cola no se pudo leer, sus cuentas: lo que esperaba se da por no entregado."""
        g = guardado if isinstance(guardado, dict) else {}
        x = g["entregas"] if isinstance(g.get("entregas"), dict) else {}
        sus, esp = x.get("en_suspenso"), x.get("en_espera")
        self.en_suspenso = {k: v for k, v in sus.items() if isinstance(v, dict) and v.get("desde")} | self.en_suspenso if isinstance(sus, dict) \
            else self.en_suspenso
        if self.sin_cola:
            self.sin_cola = False
            perdidos = [q for q in VALE_S for _ in range(esp[q] if isinstance(esp.get(q), int) else 0)] if isinstance(esp, dict) else []
            self.caducados = suyos(x.get("caducados")) + [[time.time(), q] for q in perdidos] + self.caducados
            if perdidos:
                self.anota("ESTADO", f"{len(perdidos)} mensajes que esperaban a Telegram se perdieron al reiniciar", "cola de entregas perdida")
            self._guarda_cola()

    def entregas_estado(self) -> dict:
        """Lo que se publica en bot_estado: cuentas y horas, nunca un texto."""
        self.caducados = [c for c in self.caducados if time.time() - c[0] < CUENTA_S]
        esp = [p["que"] for p in self.cola]
        return {"en_espera": {q: esp.count(q) for q in VALE_S if q in esp}, "caducados": self.caducados,
                "en_suspenso": {k: {"desde": v["desde"], "pedida": bool(v.get("pedida"))} for k, v in self.en_suspenso.items()}}

    # ---------- la cola ----------
    @staticmethod
    def _pieza(que: str, trozos: list, creado: float) -> dict:
        """`trozos`, los que faltan por llegar; `suyo`, si lo que Telegram rechaza es este mensaje y no todos."""
        return {"que": que, "trozos": trozos, "creado": creado, "intentos": 0, "proximo": 0.0, "suyo": False, "volando": False}

    async def entrega(self, texto: str, que: str):
        """A la cola, y a mandarla: con algo esperando delante sale detras, en su orden, y lo que Telegram no reciba se queda."""
        texto = limpia(texto)
        p = self._pieza(que, [texto[i:i + TROZO] for i in range(0, max(len(texto), 1), TROZO)], time.time())
        if not self.tg:
            await self._intenta(p)
            return
        self.cola.append(p)
        for x in self.cola:  # quien contesta no espera a que se cumpla la pausa de los de delante: puede que Telegram ya este bien
            x["proximo"] = x["proximo"] if x["suyo"] else 0.0
        self._guarda_cola()
        await self.di_pendientes()
        if any(x is p for x in self.cola):
            await self._guarda_entregas()

    def _no_se_si_llego(self, p: dict):
        """A /estado, sin su texto (los errores van a bot_estado)."""
        self.anota("TELEGRAM", f"no se si llego: {p['que']} de las {time.strftime('%H:%M', time.gmtime(p['creado']))}Z", f"{p['que']} sin confirmar")

    async def _intenta(self, p: dict) -> bool:
        """Los trozos que faltan, uno a uno. True si no queda ninguno: cada uno sale de la lista en cuanto llega, o no se sabe si llego."""
        while p["trozos"]:
            if self.tg:
                self.tg.codigo = None
            p["volando"] = True
            self._guarda_cola()
            llego, nota = await self._manda_sin_repetir(p["trozos"][0])
            p["volando"] = False
            if not llego:
                p["suyo"] = self.tg is not None and self.tg.codigo in SUYOS
                p["intentos"] += 1
                p["proximo"] = time.time() + PAUSAS[min(p["intentos"], len(PAUSAS)) - 1]
                self._guarda_cola()
                return False
            if nota:
                self._no_se_si_llego(p)
            p["trozos"].pop(0)
        return True

    async def di_pendientes(self):
        """Una pasada por la cola: lo caducado sale de ella y se cuenta; lo demas se manda, en orden, tambien lo que se junte mientras. Un
        rechazo para la pasada, que es Telegram quien falla; si es de ese mensaje (SUYOS), se sigue con el siguiente."""
        if not self.cola or self.vaciando:
            return
        self.vaciando, movido, parado, i = True, False, False, 0
        try:
            while i < len(self.cola):
                p = self.cola[i]
                ahora, faltaban = time.time(), len(p["trozos"])
                if caduco := ahora - p["creado"] > VALE_S[p["que"]]:
                    self.caducados.append([ahora, p["que"]])
                    log.warning("CAUSA=TELEGRAM_CADUCADO %s de hace %d s sin entregar, %d intentos", p["que"], ahora - p["creado"], p["intentos"])
                elif parado or self._pide_esperar(ahora) or ahora < p["proximo"]:  # parado: ya solo se mira lo que ha caducado
                    parado, i = parado or self._pide_esperar(ahora) or not p["suyo"], i + 1
                    continue
                if caduco or await self._intenta(p):
                    self.cola.pop(i)  # solo esta pasada quita, y lo nuevo entra por detras
                    self._guarda_cola()
                    movido = True
                else:
                    parado, movido, i = parado or not p["suyo"], movido or len(p["trozos"]) < faltaban, i + 1
        finally:
            self.vaciando = False
            if movido:
                await self._guarda_entregas()

    async def _guarda_entregas(self):
        """Lo que se publica (cuantos esperan, cuantos no salieron), nada mas moverse la cola. Los textos ya estan en FICHERO."""
        try:
            await self.latido()
        except Exception as e:  # noqa: BLE001 - queda en memoria y lo guarda el latido siguiente
            self.anota("BASE", f"cuentas de entregas sin publicar: {nombra(e)}", "latido")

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
            lineas.append(f"{quien}. Su seguimiento esta en suspenso desde {x['desde'][:10]} {x['desde'][11:16]}Z ({x.get('causa') or 'el bot acaba de arrancar'})."
                          " Se evaluara en cuanto vuelvan sus datos.")
        if lineas:  # lo pedido, guardado ya: un reinicio no lo olvida
            await self._guarda_entregas()
        return "\n".join(lineas) or ("" if ps else "no hay posicion abierta que evaluar")
