"""Z1-16: un disparo ocupa la zona durante su vida y la separacion posterior."""

from datetime import UTC, datetime, timedelta

import entradas_banco as B
import pytest
import test_entradas_espera as E
from test_entradas_espera import reloj_falso  # noqa: F401
from test_entradas_registro_postgres import _ahora_T, conn  # noqa: F401

from app.entradas import insumos as I
from app.entradas import motor as M
from app.entradas import registro as G
from app.entradas import reglamento as R
from app.entradas import servicio as S


@pytest.fixture
def disparo(conn, reloj_falso):  # noqa: F811
    """Planta las dos filas historicas con su reloj, sin desactivar los disparadores."""
    async def siembra(v, perfil, symbol, cierre, zona):
        pc = R.valores(v["bloques"]["comun"])
        paso = timedelta(minutes=pc["perfiles"][perfil]["vela_min"])
        caduca = cierre + timedelta(minutes=pc["caducidad_min"][perfil])
        inicio = cierre - 2 * paso
        clave = M.clave_zona(zona)
        episodio = M.episodio_id(v["version"], symbol, "F1", perfil, "largo", clave, inicio)
        base = dict(version=v, symbol=symbol, familia="F1", lado="largo", perfil=perfil)
        foto = dict(zona=zona, atr={"perfil": 1}, parametros=M.parametros(v, "F1"),
                    huellas=M.huellas(v, "F1", None, B.CODIGO))
        for estado, fin, vence in (("VIGILANDO", cierre - paso, None), ("DISPARADO", cierre, caduca)):
            await conn.execute("UPDATE reloj_falso SET t = $1", fin + timedelta(seconds=20))
            fila = M._fila(base, estado=estado, clave=clave, episodio=episodio, inicio=inicio,
                           vela_cierre=fin, foto=foto, motivo=None, caduca_en=vence)
            r = await G.insertar(conn, fila, B.CODIGO)
            assert r["registrado"] and r["estado"] == estado
        await conn.execute("UPDATE reloj_falso SET t = $1", reloj_falso.ahora)

    return siembra


async def test_no_rearma_antes_de_cumplir_la_ventana_de_separacion(conn, disparo):  # noqa: F811
    t = datetime(2026, 12, 14, 12, tzinfo=UTC)
    v = R.version(R.cargar_valido(), "v2")
    reglas = R.valores(v["bloques"]["comun"])
    paso = timedelta(minutes=reglas["perfiles"]["intradia"]["vela_min"])
    n = reglas["separacion_ventana_velas"]["intradia"]
    await disparo(v, "intradia", E.SOL, t - timedelta(hours=38), {"low": 99, "high": 101})
    velas = [dict(fin=M.iso(t - i * paso), minutos=15, esperados=15, close=100)
             for i in reversed(range(n))]

    async def ocupadas(ventana):
        anteriores = await G.cargar_previos(conn, symbol=E.SOL, perfil="intradia", versiones=["v2"],
                                            desde=t - ventana, T=t)
        return M._ocupaciones(anteriores, t, velas, reglas["separacion_atr_perfil"], t - n * paso)[1]

    zonas = await ocupadas(timedelta(hours=48))
    assert zonas == [{"low": 99, "high": 101}]
    assert await ocupadas(G.ventana_previos([v], "intradia")) == zonas


@pytest.mark.parametrize("perfil", ["intradia", "swing"])
@pytest.mark.parametrize("desfase_min", [-1, 0, 1])
async def test_separacion_desde_caducidad_en_cada_version(conn, disparo, perfil, desfase_min):  # noqa: F811
    """Caducar un minuto antes del inicio libera la zona. En el inicio aun ocupa."""
    t = (await _ahora_T(conn)).replace(hour=0, minute=0)
    doc = R.cargar_valido()
    versiones = R.versiones_en_curso(doc)
    zona = {"low": 94.74, "high": 95.26}
    for v in versiones:
        pc = R.valores(v["bloques"]["comun"])
        paso = timedelta(minutes=pc["perfiles"][perfil]["vela_min"])
        limite = t - pc["separacion_ventana_velas"][perfil] * paso
        cierre = limite + timedelta(minutes=desfase_min - pc["caducidad_min"][perfil])
        await disparo(v, perfil, E.BTC, cierre, zona)

    # El mismo precio en los dos perfiles, cerca del soporte y sin llegar a separarse.
    ins = B.insumos(t)
    comun = B.comun()
    minutos = comun["perfiles"][perfil]["vela_min"]
    ins["velas"] = [B.vela(t - timedelta(minutes=i * minutos), 96, 96.2, 95.6, 95.7,
                           minutos=minutos, esperados=minutos)
                    for i in range(I.ventana_velas(comun, perfil), 0, -1)]
    await B.sembrar(conn, t, ins, E.BTC, "BTC")
    salida = await S.evaluar_vela(conn, T=t, doc=doc, huella_codigo=B.CODIGO, esperar=False)
    evaluadas = [version for s in salida if s["symbol"] == E.BTC and s["perfil"] == perfil
                 and s["evaluacion"]["estado"] == "ok" for version in s["versiones"]]
    esperadas = sorted(v["version"] for v in versiones)
    assert sorted(evaluadas) == esperadas
    nuevas = await conn.fetch(
        "SELECT version FROM entrada_registro WHERE symbol = $1 AND perfil = $2 AND vela_cierre = $3 "
        "AND familia = 'F1' AND lado = 'largo' AND estado = 'VIGILANDO' ORDER BY version",
        E.BTC, perfil, t)
    assert [f["version"] for f in nuevas] == (esperadas if desfase_min < 0 else [])


async def test_segundo_intento_con_flujos_tardios_respeta_la_separacion(conn, reloj_falso, disparo):  # noqa: F811
    t, doc, desfase, _ = await E._escenario(conn, escala=1, mercados={E.BTC: B.insumos, E.ETH: B.insumos})
    await disparo(R.version(doc, "v2"), "intradia", E.BTC, t - timedelta(hours=38),
                  {"low": 94.74, "high": 95.26})
    espera = B.comun("v2")["espera_datos_s"]
    llegada = espera["primer_intento"] + espera["reintento"] / 2
    entregas = E._entregas(t, E.BTC, B.insumos, llegada) + E._entregas(t, E.ETH, B.insumos, llegada)
    esquema = await conn.fetchval("SELECT current_schema()")
    salida, _ = await reloj_falso.corren(
        S.evaluar_vela(conn, T=t, doc=doc, huella_codigo=B.CODIGO, esperar=True),
        E._colector(esquema, t, desfase, 1, entregas, reloj_falso.dormir))
    for symbol in (E.BTC, E.ETH):
        [s] = [x for x in salida if x["perfil"] == "intradia" and x["symbol"] == symbol
               and "v2" in x["versiones"]]
        assert s["espera"] == {"intentos": 2, "listos": True}
        assert s["evaluacion"]["estado"] == "ok"
    # El gemelo sin disparo previo arma y dispara. La zona ocupada ni siquiera arma.
    filas = sorted(await E._filas(conn, "v2"), key=lambda f: f["registro_id"])
    assert [(f["symbol"], f["estado"]) for f in filas if f["vela_cierre"] == t
            and f["familia"] == "F1" and f["lado"] == "largo"] == [
        (E.ETH, "VIGILANDO"), (E.ETH, "DISPARADO")]


async def test_solo_separa_un_cierre_completo_hasta_T_que_alcanza_el_umbral(conn, disparo):  # noqa: F811
    t = await _ahora_T(conn)
    paso = timedelta(minutes=15)
    v = R.version(R.cargar_valido(), "v2")
    zona = {"low": 99, "high": 101}
    await disparo(v, "intradia", E.SOL, t - timedelta(hours=38), zona)
    # Al recuperar T ya puede haber filas en T y despues. Ninguna es un previo.
    await disparo(v, "intradia", E.SOL, t + paso, {"low": 104, "high": 106})
    anteriores = await G.cargar_previos(conn, symbol=E.SOL, perfil="intradia", versiones=["v2"],
                                        desde=t - G.ventana_previos([v], "intradia"), T=t)
    assert [f["vela_cierre"] for f in anteriores] == [t - timedelta(hours=38) - paso,
                                                      t - timedelta(hours=38)]
    velas = [dict(fin=M.iso(t - paso), minutos=14, esperados=15, close=103),
             dict(fin=M.iso(t), minutos=15, esperados=15, close=102.499999),
             dict(fin=M.iso(t + paso), minutos=15, esperados=15, close=103)]
    inicio = t - timedelta(hours=36)
    assert M._ocupaciones(anteriores, t, velas, 1.5, inicio)[1] == [zona]
    velas[1]["close"] = 102.5
    assert M._ocupaciones(anteriores, t, velas, 1.5, inicio)[1] == []


def test_la_ventana_suma_dentro_de_cada_version_y_conserva_vigilancia_y_margen():
    versiones = B.versiones("v1", "v2")
    assert G.ventana_previos(versiones, "intradia") == timedelta(hours=40, minutes=30)
    assert G.ventana_previos(versiones, "swing") == timedelta(hours=440)
    # La mayor caducidad y la mayor separacion son de versiones distintas.
    a, b = [v["bloques"]["comun"]["parametros"] for v in versiones]
    a["caducidad_min"]["valor"]["intradia"] = 900
    a["separacion_ventana_velas"]["valor"]["intradia"] = 1
    b["separacion_ventana_velas"]["valor"]["intradia"] = 30
    assert G.ventana_previos(versiones, "intradia") == timedelta(minutes=900 + 15 + 30)
    b["vigilando_max_min"]["valor"]["intradia"] = 1000
    assert G.ventana_previos(versiones, "intradia") == timedelta(minutes=1000 + 30)
