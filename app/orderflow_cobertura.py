"""Los segundos en que una conexion estuvo entregando, por minuto. Lo usan app/orderflow.py y app/libro.py. Salio de
app/orderflow.py tal cual (LG1): aquel no puede pasar de 2000 lineas (K132). _escritos salio despues por lo mismo:
apunta en la memoria del almacen lo que la base confirmo, y no escribe ninguna tabla."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.orderflow import Almacen, Op

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _sin_pisarse(tramos: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Los mismos segundos en tramos que no se pisan, en orden (los que solo se tocan se dejan como estan)."""
    out: list[tuple[float, float]] = []
    for a, b in sorted(tramos):
        if out and a < out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


class Cobertura:
    """Los tramos en que la conexion de UN venue estuvo entregando. Un minuto esta completo (60) solo si un tramo
    lo cubre entero; si no, son los segundos enteros cubiertos (0-59). A diferencia de segundos_cubiertos() de
    ws_collector/scalp_collector, aqui una reconexion a mitad de minuto SI descuenta."""

    def __init__(self) -> None:
        self.tramos: list[list[float | None]] = []  # [desde, hasta|None]
        self.aperturas: list[float] = []
        self.primera = True

    def abre(self, t: float) -> None:
        if self.tramos and self.tramos[-1][1] is None:
            return
        self.tramos.append([t, None])
        if not self.primera:
            self.aperturas.append(t)
        self.primera = False

    def cierra(self, t: float) -> None:
        if self.tramos and self.tramos[-1][1] is None:
            desde = self.tramos[-1][0]
            self.tramos[-1][1] = max(t, desde)  # type: ignore[type-var]

    def corta(self, t: float) -> None:
        """La conexion dejo de entregar en `t` y se sabe ahora: lo cubierto acaba ahi, tambien lo de los tramos que se
        cerraron o abrieron entre medias (LG1)."""
        for tramo in reversed(self.tramos):
            desde, hasta = tramo
            tramo[1] = max(desde, t if hasta is None else min(hasta, t))  # type: ignore[type-var]
            if desde <= t:  # type: ignore[operator]
                break

    def cubre(self, t: float, ahora: float) -> bool:
        """¿El segundo en punto `t` cae en un tramo? El que se abre dentro de ese mismo segundo vale."""
        return any(desde - 1 < t <= (ahora if hasta is None else hasta)  # type: ignore[operator]
                   for desde, hasta in self.tramos)

    def abierta(self) -> bool:
        return bool(self.tramos) and self.tramos[-1][1] is None

    def segundos(self, minuto: int, ahora: float, menos: Any = ()) -> int:
        """`menos`: tramos [desde, hasta) en que UN activo estuvo mudo con la conexion abierta (A3); se restan. Si el reloj
        de pared retrocede, dos de esos tramos se pisan: cada segundo mudo se resta UNA vez (L32-P; restado dos veces, el
        minuto salia negativo y el CHECK de la tabla tiraba ese volcado y todos los siguientes)."""
        fin = minuto + 60
        menos = _sin_pisarse([(a, b) for a, b in menos if b > minuto and a < fin])
        total = 0.0
        for desde, hasta in self.tramos:
            h = ahora if hasta is None else hasta
            if not menos and desde <= minuto and h >= fin:  # type: ignore[operator]
                return 60
            a, b = max(desde, minuto), min(h, fin)  # type: ignore[type-var]
            if b > a:  # type: ignore[operator]
                total += b - a - sum(max(0.0, min(b, y) - max(a, x)) for x, y in menos)  # type: ignore[operator]
        return min(59, int(total))

    def reconexiones(self, minuto: int) -> int:
        return sum(1 for t in self.aperturas if minuto <= t < minuto + 60)

    def poda(self, antes_de: float) -> None:
        self.tramos = [t for t in self.tramos if t[1] is None or t[1] >= antes_de]  # type: ignore[operator]
        self.aperturas = [t for t in self.aperturas if t >= antes_de]


SEP = "\x1f"  # entre campos de una fila de cinta; CINTA_SQL (app/orderflow.py) parte por el mismo


class Cinta:
    """L73 · la cinta sin escribir, en orden de llegada: cada fila es UN texto con sus ocho campos, el id el ultimo. Ocupa
    133 B y no 517 (una tupla con su fecha y sus tres Decimal), y mandarla a la base cuesta menos de 2 us de CPU en vez de 22:
    lee y escribe el mismo hilo, y en una rafaga eso decidia que la cinta no cupiera. Los numeros van con str(Decimal), que
    conserva cada digito y sus ceros. cinta[:n] son las primeras n como van a la base; cinta[i], la fila i con sus tipos."""

    __slots__ = ("fallo", "textos")

    def __init__(self) -> None:
        self.textos: list[str] = []
        self.fallo = False  # algo no se pudo escribir: los lotes, pequenos hasta que la cola se vacie

    def encola(self, ts_ms: int, venue: str, op: Op) -> None:
        self.textos.append(f"{ts_ms}{SEP}{venue}{SEP}{op.activo}{SEP}{op.precio}{SEP}{op.base}{SEP}{op.usd}{SEP}{op.compra}"
                           f"{SEP}{op.id}")

    def extend(self, filas: Iterable[tuple[Any, ...]]) -> None:
        self.textos.extend(SEP.join(map(str, ((f[0] - EPOCH) // timedelta(milliseconds=1), *f[1:]))) for f in filas)

    def __len__(self) -> int:
        return len(self.textos)

    def __getitem__(self, i: Any) -> Any:
        if isinstance(i, slice):
            return self.textos[i]
        ts, venue, activo, precio, base, usd, compra, ident = self.textos[i].split(SEP, 7)
        return (EPOCH + timedelta(milliseconds=int(ts)), venue, activo, Decimal(precio), Decimal(base), Decimal(usd),
                compra == "True", ident)

    def __delitem__(self, i: slice) -> None:
        del self.textos[i]
        self.fallo = self.fallo and bool(self.textos)


def sobran(alm: Almacen, minutos: int, ops: int) -> set[int]:
    """Los minutos mas viejos que no caben en la memoria: los que pasan de `minutos` distintos y, si entre los que quedan hay
    mas de `ops` operaciones, los que haya de mas de tres (los de un servicio al dia no se tocan)."""
    por: dict[int, int] = {}
    for (_v, _a, m), mi in alm.minutos.items():
        por[m] = por.get(m, 0) + mi.ops
    quedan, tirados = sorted(por), set()
    while len(quedan) > minutos or (len(quedan) > 3 and sum(por[m] for m in quedan) > ops):
        tirados.add(quedan.pop(0))
    return tirados


def estado(alm: Almacen, salud: dict[str, Any], ahora: float) -> tuple[str, str]:
    """El latido. Salio de app/orderflow.py tal cual con L73 (sus 2000 lineas)."""
    abajo = [v for v, c in alm.coberturas.items() if not c.abierta()]
    viejo = ahora - salud.get("escrito", 0.0) > 30
    vencida = salud.get("cinta_vencida", 0)  # PR 6b: un dia pasado CINTA_VENCE sin archivar degrada el latido
    status = "ok" if not abajo and not viejo and not vencida else "degraded"
    detail = (
        f"venues={len(alm.coberturas) - len(abajo)}/{len(alm.coberturas)}"
        f"{' abajo=' + ','.join(abajo) if abajo else ''} escritor={'parado' if viejo else 'ok'} "
        f"{f'cinta_vencida={vencida} ' if vencida else ''}"
        f"minutos_abiertos={len(alm.minutos)} cinta_pendiente={len(alm.cinta)} duplicadas={alm.duplicadas} "
        f"descartadas={alm.descartadas} perdidas_cinta={alm.perdidas_cinta} perdidas_grandes={alm.perdidas_grandes} "
        f"perdidos_minutos={alm.perdidos_minutos} "
        f"caidas={sum(salud['caidas'].values())} mal_formados={sum(salud['mal_formados'].values())}"
        f"{' cinta_sin_archivar=' + salud['sin_archivar'] if salud.get('sin_archivar') else ''}"
    )
    return status, detail[:500]


def _escritos(alm: Almacen, grupo: list[int], final: bool) -> None:
    """El grupo se confirmo: queda escrito lo que se MANDO (`enviada`), no lo que haya ahora en memoria. Un minuto que
    cambio mientras la base escribia queda sucio (o sin escribir, si nacio entonces) y su cierre reescribe celdas y
    cobertura juntas. El cierre (`final`) saca de la memoria los minutos confirmados hasta el primero que cambio: ese y
    los que le siguen se vuelven a cerrar en la llamada siguiente."""
    hechos = set(grupo)
    cambiados = set()
    for (_v, _a, m), mi in alm.minutos.items():
        if m not in hechos:
            continue
        if mi.enviada is None:  # nacio despues de la copia: en la base no hay nada suyo
            cambiados.add(m)
            continue
        revision, segundos = mi.enviada
        if not mi.escrito:
            mi.tardias += mi.revision - revision  # llegaron con su primera escritura ya mandada
        mi.escrito, mi.sucio, mi.segundos = True, mi.revision != revision, segundos
        if mi.sucio:
            cambiados.add(m)
    alm.proximo_primera = max(alm.proximo_primera, grupo[-1] + 60)
    if not final:
        return
    alm.proximo_final = min(cambiados, default=grupo[-1] + 60)
    hechos = {m for m in hechos if m < alm.proximo_final}
    alm.minutos = {k: v for k, v in alm.minutos.items() if k[2] not in hechos}
    alm.perdidos -= hechos
    alm.cerrados = {m for m in (alm.cerrados | set(grupo)) if m >= alm.proximo_final}
    for clave in [k for k in alm.rota if k[2] in hechos]:
        del alm.rota[clave]
    for clave in [k for k in alm.heredado if k[2] in hechos]:
        del alm.heredado[clave]
    for cob in alm.coberturas.values():
        cob.poda(alm.proximo_final - 120)
    alm.poda_mudos(alm.proximo_final - 120)
