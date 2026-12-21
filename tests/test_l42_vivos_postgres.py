"""L42 · Z1-17: el limite de /api/entradas se aplica a los episodios que SIGUEN vivos: uno que ya acabo no ocupa la plaza
de otro. Contra una base con sql/schema.sql y el reloj PARADO, para poder comparar respuestas enteras.

El mercado es uno: SOL plano a 100, con una vela a las 21:00 que baja a 98.9. Lo que cambia es el plan de cada episodio."""

from __future__ import annotations

import hashlib
import json
import random
from datetime import timedelta

from l42_banco import modulo_base
from test_entradas_resolutor import MIN, T, fila
from test_entradas_resultados_postgres import SOL, H, base  # noqa: F401 - el fixture

from app.entradas import papel as PAPEL
from app.entradas import resolutor as RES
from app.entradas import resultados as RS
from app.entradas import ruta as RUTA

AHORA = T + 70 * MIN
# clase -> sigue vivo a las 21:10
CLASES = {"vigilando": True, "abierto": True, "stop": False, "caducado": False, "terminado": False}


async def para_el_reloj(conn, instante) -> None:
    await conn.execute("CREATE OR REPLACE FUNCTION clock_timestamp() RETURNS timestamptz LANGUAGE sql VOLATILE AS "
                       f"$$ SELECT '{instante.isoformat()}'::timestamptz $$")


async def inserta(conn, estado: str, clave: str, vela, *, lado="largo", caduca=None, foto=None) -> int:
    await para_el_reloj(conn, vela + timedelta(seconds=136.8))
    return await conn.fetchval(
        """INSERT INTO entrada_registro (version, familia, perfil, lado, symbol, clave, episodio, estado, vela_cierre,
             inicio_episodio, caduca_en, tope_retraso_s, huella_familia, huella_comun, huella_calendario,
             huella_lectura, huella_papel, codigo_version, huella_codigo, huella_foto, foto)
           VALUES ('v2', 'F1', 'intradia', $1, $2, $3, $4, $5, $6, $7, $8, 240, $9, $9, $9, $9, $9, 'entradas-motor-4',
                   $9, $9, $10::json) RETURNING registro_id""",
        lado, SOL, clave, hashlib.sha256(clave.encode()).hexdigest(), estado, vela, T - timedelta(hours=2), caduca, H,
        json.dumps(foto or {}))


async def episodio(conn, clase: str, clave: str, vela, lado: str = "largo") -> int:
    """Las filas de un episodio de esa clase; devuelve la ultima, la que manda."""
    if clase == "vigilando":
        return await inserta(conn, "VIGILANDO", clave, vela, lado=lado)
    await inserta(conn, "VIGILANDO", clave, vela - 15 * MIN, lado=lado)
    if clase == "terminado":
        return await inserta(conn, "CERRADO_SIN_DISPARO", clave, vela, lado=lado)
    foto = fila()["foto"]
    caduca = vela + (30 if clase == "caducado" else 240) * MIN
    foto["plan"]["caducidad"]["caduca_en"] = RES.iso(caduca)
    if clase != "stop":
        foto["plan"]["stop"]["precio"], foto["plan"]["invalidacion"]["nivel"] = 90.0, 91.0
    return await inserta(conn, "DISPARADO", clave, vela, caduca=caduca, foto=foto)


async def mercado(conn, desde=-60, hasta=70) -> None:
    await conn.executemany(
        "INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) "
        "VALUES ($1, $2, '1min', 100, 100, $3, 100, 10, 5, 1, 0) ON CONFLICT (symbol, interval, ts) DO NOTHING",
        [(T + m * MIN, SOL, 98.9 if m == 60 else 100.0) for m in range(desde, hasta)])


async def pide(conn, limite: int, modulo=RUTA, **kw) -> dict:
    pedido = {"lado": "ambos", "desde": None, "hasta": None, "version": None, "symbol": None, "foto": False, **kw}
    return await modulo.construir(conn, limite=limite, **pedido)


def vivos(resp: dict) -> list[int]:
    """Los registros vivos servidos, de los dos lados, en el orden de la consulta."""
    filas = [f for lado in resp["por_lado"].values() for grupo in lado["vivos"].values() for f in grupo]
    return [f["registro_id"] for f in sorted(filas, key=lambda f: (f["vela_cierre"], f["registro_id"]), reverse=True)]


async def mezcla(conn, azar: random.Random) -> list[tuple]:
    """Entre 3 y 9 episodios de clases al azar, registrados en desorden: (vela, registro_id, clase, lado)."""
    salida = []
    for i in range(azar.randint(3, 9)):
        clase = azar.choice(list(CLASES))
        lado = azar.choice(("largo", "corto")) if clase in ("vigilando", "terminado") else "largo"
        vela = T + 15 * azar.randint(0, 2) * MIN
        salida.append((vela, await episodio(conn, clase, f"zona:{i}", vela, lado), clase, lado))
    return salida


async def test_limites_1_a_5_contra_un_filtro_en_memoria(base):  # noqa: F811
    await mercado(base)
    recortadas = tapaba = 0
    for semilla in range(40):
        azar = random.Random(semilla)
        tr = base.transaction()
        await tr.start()
        try:
            episodios = await mezcla(base, azar)
            await para_el_reloj(base, AHORA)
            orden = sorted(episodios, reverse=True)
            for lado in ("ambos", "largo", "corto"):
                de_lado = [e for e in orden if lado in ("ambos", e[3])]
                espera = [rid for _, rid, clase, _ in de_lado if CLASES[clase]]
                for limite in range(1, 6):
                    assert vivos(await pide(base, limite, lado=lado)) == espera[:limite], (semilla, lado, limite)
                    recortadas += len(espera) > limite
                    tapaba += any(c == "stop" for _, _, c, _ in de_lado[:limite])
        finally:
            await tr.rollback()
    assert recortadas > 50 and tapaba > 50     # el banco recorta, y mete acabados entre los primeros


async def test_borde_exacto_uno_menos_los_justos_y_uno_mas(base):  # noqa: F811
    await mercado(base)
    a = await episodio(base, "vigilando", "a", T)
    b = await episodio(base, "abierto", "b", T)        # misma vela: manda el registro_id
    await episodio(base, "stop", "c", T + 15 * MIN)
    await para_el_reloj(base, AHORA)
    assert [vivos(await pide(base, n)) for n in (1, 2, 3)] == [[b], [b, a], [b, a]]


async def test_borde_exacto_el_reloj_de_caducidad_a_un_microsegundo(base):  # noqa: F811
    """Sin velas no se sabe que haya tocado nada: vivo hasta el instante en que caduca, sin el. No es cero ni una salida."""
    a = await episodio(base, "vigilando", "a", T)
    b = await episodio(base, "caducado", "b", T + 15 * MIN)
    caduca = T + 45 * MIN
    await para_el_reloj(base, caduca - timedelta(microseconds=1))
    assert vivos(await pide(base, 1)) == [b]
    await para_el_reloj(base, caduca)
    assert vivos(await pide(base, 1)) == [a]


async def test_tarde_la_vela_del_stop_llega_y_su_plaza_pasa_al_siguiente(base):  # noqa: F811
    await mercado(base, hasta=60)
    a = await episodio(base, "vigilando", "a", T)
    b = await episodio(base, "stop", "b", T + 15 * MIN)
    await para_el_reloj(base, AHORA)
    assert vivos(await pide(base, 1)) == [b]            # sin la vela de las 21:00 aun no se sabe: ABIERTO
    await mercado(base)
    assert vivos(await pide(base, 1)) == [a]


async def test_repetido_la_segunda_peticion_con_el_final_ya_guardado_da_lo_mismo(base):  # noqa: F811
    await mercado(base, hasta=130)
    await episodio(base, "vigilando", "a", T)
    b = await episodio(base, "stop", "b", T + 15 * MIN)
    await para_el_reloj(base, T + 125 * MIN)
    uno = await pide(base, 1)
    assert await base.fetchval("SELECT salida FROM entrada_resultado WHERE registro_id = $1", b) == RES.STOP
    dos = await pide(base, 1)
    for r in (uno, dos):
        r.pop("cuentas")    # la primera peticion cuenta los resueltos despues de guardar: no es de este punto
    assert dos == uno


async def test_un_disparado_que_llega_entre_las_dos_lecturas_no_borra_su_episodio(base, monkeypatch):  # noqa: F811
    await mercado(base)
    a = await episodio(base, "vigilando", "a", T)
    await episodio(base, "vigilando", "b", T - 15 * MIN)
    de_filas, llegados = RS.de_filas, []

    async def con_llegada(conn, filas, ahora, guarda=True):
        r = await de_filas(conn, filas, ahora, guarda)
        if not llegados:
            foto = fila()["foto"]
            foto["plan"]["stop"]["precio"], foto["plan"]["invalidacion"]["nivel"] = 90.0, 91.0
            llegados.append(await inserta(conn, "DISPARADO", "a", T + 15 * MIN, caduca=T + 255 * MIN, foto=foto))
            await para_el_reloj(conn, AHORA)
        return r

    monkeypatch.setattr(RS, "de_filas", con_llegada)
    await para_el_reloj(base, AHORA)
    assert vivos(await pide(base, 1)) == [a]
    assert vivos(await pide(base, 1)) == llegados       # en la peticion siguiente ya esta, con su resultado


async def test_registro_vacio_ningun_vivo(base):  # noqa: F811
    await para_el_reloj(base, AHORA)
    resp = await pide(base, 1)
    assert vivos(resp) == [] and resp["disponible"] is True


async def test_diferencial_identico_a_la_base_si_ningun_acabado_ocupa_plaza(base):  # noqa: F811
    vieja = modulo_base("app/entradas/ruta.py")
    vieja.PAPEL = PAPEL        # la cuenta de papel tiene su propio diferencial
    await mercado(base)
    iguales = cambian = 0
    for semilla in range(30):
        tr = base.transaction()
        await tr.start()
        try:
            orden = sorted(await mezcla(base, random.Random(semilla)), reverse=True)
            await para_el_reloj(base, AHORA)
            candidatos = [c for _, _, c, _ in orden if c in ("vigilando", "abierto", "stop")]
            await pide(base, 1)                        # guarda lo FINAL: los dos leen la misma base
            for limite in (1, 2, 3, 200):
                foto = semilla % 2 == 0
                nueva, antes = await pide(base, limite, foto=foto), await pide(base, limite, vieja, foto=foto)
                if "stop" not in candidatos[:limite] or len(candidatos) <= limite:
                    assert json.dumps(nueva) == json.dumps(antes), (semilla, limite)
                    iguales += 1
                else:
                    assert set(vivos(antes)) <= set(vivos(nueva))
                    assert list(nueva) == list(antes)          # ninguna clave nueva
                    cambian += vivos(antes) != vivos(nueva)
        finally:
            await tr.rollback()
    assert iguales > 40 and cambian > 5, (iguales, cambian)
