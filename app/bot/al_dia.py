"""NI A CIEGAS NI EN SILENCIO (BOT-1): lo que el bot tiene que saber para no dar por actual lo que no lo es, ni por dicho lo que
no llego. Vive aparte de servicio.py, que esta en el tope de lineas de K132; Bot hereda de AlDia.

  lectura_vieja      si la lista de posiciones sirve para hablar de ahora (leida, y hace LECTURA_VALE_S como mucho) o que decir
  minuto_visto       hasta donde ha visto el centinela: solo por velas que han llegado
  inicio_vida        cuando empezo la vida abierta de una clave: un aviso de antes es de OTRA posicion
  di_cierres         las CERRADA y CORRECCION que Telegram aun no recibio, en orden, tambien tras reiniciar
"""

from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime

import asyncpg

from app.bot import calidad, vidas
from app.bot.errores import nombra

log = logging.getLogger("app.bot")
LECTURA_VALE_S = 180  # tres lecturas de position/list (una por minuto): mas vieja no es «ahora»
RELEE_MIN = 15  # min que el centinela vuelve a mirar por detras de lo que ya vio (la ingesta reescribe lo reciente)
# un dia de margen, por si el reloj vuelve atras nada mas estrenarlo
DESDE_US_SQL = "SELECT (extract(epoch FROM now() - interval '1 day') * 1000000)::bigint"
DICHOS_MAX = 200  # cierres dichos que se recuerdan uno a uno (semanas): lo de antes del mas viejo ya esta dicho
# las filas 'cierre' sin decir: por su id y no por su hora, que el reloj de la maquina puede volver atras. Las del reparador
# (repara_cierres.py, con `origen`) no se anuncian
CIERRES_SQL = (
    "SELECT id::text id, (extract(epoch FROM ts) * 1000000)::bigint us, posicion, veredicto, pnl_usd, acierto, detalle FROM bot_evaluacion"
    " WHERE tipo = 'cierre' AND (extract(epoch FROM ts) * 1000000)::bigint > $1 AND id::text <> ALL($2::text[])"
    " AND detalle->'correccion'->>'origen' IS NULL ORDER BY ts")


def hora(ms: float) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def hhmm(iso: str) -> str:
    return f"{iso[11:16]}Z"


def minuto_visto(desde: int, ahora: int, filas: dict) -> int:
    """El minuto desde el que la proxima pasada del centinela tiene que mirar: RELEE_MIN por detras del ultimo hasta el que
    TODOS los activos tienen sus velas seguidas desde `desde`. Una vela que aun no llego lo deja donde estaba, y con el, el
    dia que hay que volver a mirar cuando llegue. Nunca hacia atras."""
    fin = ahora
    for f in filas.values():
        m = desde
        while m < fin and m in f:
            m += 1
        fin = min(fin, m)
    return max(desde, fin - RELEE_MIN)


def ultima_vela(x: dict, antes: str = "", cola: str = "") -> str:
    """La ultima vela de un activo para /estado: su hora, o que no hay ninguna en lo que el centinela mira."""
    if x["ultima_vela"] is None:
        return f"ninguna en los ultimos {x['retraso_min']} min"
    return f"{antes}{x['ultima_vela']} ({x['retraso_min']} min{cola})"


def vidas_del_libro(guardado) -> list[str]:
    """Los ids de las vidas que el estado guardado tiene en su libro. Lo que no se entiende, fuera: el libro lo dira al leerlo."""
    libro = guardado.get("libro") if isinstance(guardado, dict) else None
    claves = libro.get("claves") if isinstance(libro, dict) else None
    runs = [r for k in claves.values() if isinstance(k, dict) and isinstance(k.get("runs"), list) for r in k["runs"]] \
        if isinstance(claves, dict) else []
    return sorted({r[6] for r in runs if isinstance(r, list) and len(r) > 6 and isinstance(r[6], str)})


def ms_de_la_vida(i) -> int | None:
    ms = str(i).rpartition(":")[2]
    return int(ms) if ms.isdigit() else None


def inicio_vida(libro: vidas.Libro, clave: str) -> int | None:
    """Los ms (reloj de Bybit) en que empezo la vida que el libro tiene abierta en `clave`, o None si aun no lo sabe. Es el de su
    id; pero si falto de VACIAS_LIMPIA lecturas seguidas y volvio, el de su vuelta: el libro no la parte (misma entrada, S4),
    y para un aviso de seguridad es otra posicion."""
    k = libro.claves.get(clave) or {}
    runs = k.get("runs")
    if not runs or k.get("ausente"):
        return None
    i, inicio = runs[-1][6], ms_de_la_vida(runs[-1][6])
    if inicio is None:
        return None
    for r in reversed(runs):
        if r[6] != i:
            break
        if (r[7] or [None, 0])[1] >= vidas.VACIAS_LIMPIA:
            return max(inicio, r[4])
    return inicio


def avisos_dados(filas) -> dict:
    """{(clave del aviso, tipo): updatedTime de la posicion en el ultimo que se entrego} de las filas de bot_evento. Una fila sin
    el (de otra version), con la hora en que se apunto."""
    out: dict = {}
    for visto, tipo, u, ms in filas:
        if visto:
            u = int(u) if str(u).isdigit() else ms
            out[visto, tipo] = max(out.get((visto, tipo), u), u)
    return out


def _nota(v, a: bool | None) -> str:
    return f"{v} -> {'sin puntuar' if a is None else ('ACIERTO' if a else 'FALLO')}"


def texto_cierre(f) -> str:
    """La CERRADA o la CORRECCION de una fila 'cierre' de bot_evaluacion."""
    d = json.loads(f["detalle"]) if isinstance(f["detalle"], str) else f["detalle"]
    sym, lado = f["posicion"].split(":")[:2]
    quien = f"{sym} {'LARGO' if lado == 'Buy' else 'CORTO'}"
    cifra = "sin puntuar" if f["pnl_usd"] is None else f"{f['pnl_usd']:+.2f} USD"
    cola = f" · el veredicto era {_nota(f['veredicto'], f['acierto'])}"
    if d.get("medicion"):  # una fila de antes de AUDITOR R2 no la trae
        cola += f"\n{calidad.linea_cierre(d['medicion'])}"
    if c := d.get("correccion"):
        antes = "sin puntuar" if c["pnl_antes"] is None else f"{c['pnl_antes']:+.2f}"
        return f"CORRECCION {quien}: {antes} -> {cifra}{cola}\n{d['nota']}"
    return f"CERRADA {quien}: {cifra}{cola}" + (f"\n{d['nota']}" if d.get("nota") else "")


class AlDia:
    """La parte de Bot que mira la edad de lo que sabe y si lo que dijo llego."""

    # {"desde": us, "ids": {id: us}}: las filas 'cierre' de despues de `desde` que Telegram recibio (o no se sabe si recibio).
    # El reparador no lo tiene: no anuncia
    cierres_dichos: dict | None
    por_decir: bool  # puede haber filas sin decir: al cargar el estado y tras cada fila
    pausa_dicha: tuple | None  # la lectura vieja de la que ya se dijo que el seguimiento esta parado

    def lectura_vieja(self) -> str | None:
        """None si self.pos y self.bybit_ultima valen para ahora. Si no se leyo ninguna o es de hace mas de LECTURA_VALE_S, el
        porque, con la hora de la ultima buena: nada se evalua, se escala ni se sigue con ella."""
        if self.bybit_leida is None:
            return f"no he podido leer ninguna posicion desde que arranque ({hhmm(self.estado['arranque'])})"
        s = time.time() - datetime.fromisoformat(self.bybit_leida.replace("Z", "+00:00")).timestamp()
        if s <= LECTURA_VALE_S:
            return None
        return f"la ultima lectura buena de las posiciones es de las {hhmm(self.bybit_leida)}, hace {int(s // 60)} min"

    def clave_rechazada(self) -> bool:
        """Bybit la juzgo y no vale: ya se le dijo al dueno que no se leen posiciones."""
        b = self.estado["bybit"]
        return self.bybit is None or (not b.get("activo") and bool(b.get("leida")))

    def aun_sin_leer(self) -> bool:
        """Arranco hace LECTURA_VALE_S como mucho y no ha leido todavia: nada ha fallado, y no hay nada que decir."""
        arriba = time.time() - datetime.fromisoformat(self.estado["arranque"].replace("Z", "+00:00")).timestamp()
        return self.bybit_leida is None and arriba <= LECTURA_VALE_S

    async def seguimiento_en_pausa(self) -> bool:
        """El seguimiento no trabaja sobre una lectura vieja, y lo dice UNA vez por parada (si Telegram no lo recibe, otra vez
        al minuto siguiente). Lo que tenia acumulado para el proximo mensaje se tira: seria de antes de la parada."""
        vieja = self.lectura_vieja() if self.bybit is not None else None
        if vieja is None:
            self.pausa_dicha = None
            return False
        self.seguimiento["pend"] = {}
        cual = (self.bybit_leida,)
        if self.pausa_dicha == cual or not (self.bybit_ultima or (self.bybit_leida is None and not self.aun_sin_leer()
                                                                  and not self.clave_rechazada())):
            return True
        txt = f"SEGUIMIENTO parado: {vieja}. Sigue solo con la proxima lectura buena."
        if self.seguimiento_c.modo != "enviar" or (await self._manda_sin_repetir(txt))[0]:  # sin confirmar no se repite (AV-LIQ R5)
            self.pausa_dicha = cual
            log.info("SEGUIMIENTO modo=%s tipo=pausa %s", self.seguimiento_c.modo, txt)
        return True

    def ya_avisado(self, p: dict, visto: str, tipo: str) -> bool:
        """Un aviso de seguridad dado vale para la VIDA en que se dio: uno anterior al inicio de la que hay abierta era de otra
        posicion con la misma entrada y el mismo stop (Z1-03). Sin saber aun cual es la vida, vale; seguridad() vuelve a
        mirarlo en el mismo tic, cuando el libro ya lo sabe."""
        if (visto, tipo) not in self.avisados:
            return False
        inicio, u = inicio_vida(self.libro, p["clave"]), self.avisado_en.get((visto, tipo))
        return inicio is None or u is None or u >= inicio

    def da_por_avisado(self, p: dict, visto: str, tipo: str):
        self.avisados.add((visto, tipo))
        self.avisado_en[visto, tipo] = p.get("actualizada") or int(time.time() * 1000)

    async def restaura_al_dia(self, guardado):
        """Lo de bot_estado que solo mira esta parte. Un estado de antes no lo trae: el centinela sigue desde el ultimo latido
        (carga ya lo puso) y los cierres apuntados hasta ahora se dan por dichos, que nada viejo salga de golpe."""
        g = guardado if isinstance(guardado, dict) else {}
        if isinstance(g.get("centinela_desde"), int):
            self.desde_minuto = g["centinela_desde"]
        x = g.get("cierres_dichos")
        if not (isinstance(x, dict) and isinstance(x.get("desde"), int) and isinstance(x.get("ids"), dict)):
            desde = await self.db.fetchval(DESDE_US_SQL)
            x = {"desde": desde, "ids": {f["id"]: f["us"] for f in await self.db.fetch(CIERRES_SQL, desde, [])}}
        self.cierres_dichos, self.por_decir = x, True
        self.restaura_entregas(g)

    def cierre_dicho(self, f):
        """Apunta una fila como dicha. Pasadas DICHOS_MAX, la mas vieja sale de la lista y `desde` sube hasta ella."""
        d = self.cierres_dichos
        d["ids"][f["id"]] = f["us"]
        while len(d["ids"]) > DICHOS_MAX:
            viejo = min(d["ids"], key=d["ids"].get)
            d["desde"] = max(d["desde"], d["ids"].pop(viejo))

    async def di_cierres(self):
        """Las CERRADA y CORRECCION que faltan por decir, por orden de su fila en la base, que es quien las recuerda: lo que
        Telegram rechaza se queda para el tic siguiente y lo de detras espera. `cierres_dichos` va en el estado, y se guarda
        nada mas entregar para que un reinicio no repita. Si no se sabe si llego, no se repite (AV-LIQ R5) y queda en /estado."""
        if getattr(self, "cierres_dichos", None) is None or not self.por_decir or self._pide_esperar(time.time()):
            return
        try:
            filas = await self.db.fetch(CIERRES_SQL, self.cierres_dichos["desde"], list(self.cierres_dichos["ids"]))
        except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
            return self.anota("BASE", f"no pude leer los cierres por decir: {nombra(e)}", "cierres por decir")
        self.bien("cierres por decir")
        self.por_decir, dichos = False, 0
        for f in filas:
            try:
                texto = texto_cierre(f)
            except Exception as e:  # noqa: BLE001 - una fila que no se entiende no para las lecturas ni a las de detras
                self.anota("BASE", f"no entiendo el cierre de {f['posicion']}: {nombra(e)}", "cierre ilegible")
                self.cierre_dicho(f)
                dichos += 1
                continue
            llego, nota = await self._manda_sin_repetir(texto)
            if not llego and self.tg:
                self.por_decir = True
                break
            if nota:
                self.anota("TELEGRAM", f"no se si llego: {texto.split(chr(10))[0]}", "cierre sin confirmar")
            self.cierre_dicho(f)
            dichos += 1
        if dichos:
            try:
                await self.latido()
            except Exception as e:  # noqa: BLE001 - lo dicho queda en memoria y lo guarda el latido siguiente
                self.anota("BASE", f"cierres dichos sin guardar: {nombra(e)}", "latido")
