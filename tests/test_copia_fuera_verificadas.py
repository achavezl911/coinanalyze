"""Z5-22 (L52) · la retencion de tools/copia_fuera.py solo cuenta y solo borra copias VERIFICADAS: con bytes, los de su OK
del registro, y con un .sha256 en el destino que dice el sha256 de esa OK. Las demas se dicen y no se tocan."""

from __future__ import annotations

import ftplib
import hashlib
import itertools
from datetime import UTC, datetime, timedelta

import pytest

from tests.test_copia_fuera import AHORA, HOY, Banco, Destino, _Falso, cf, nombre, verificadas

BIEN, CERO, FALTA, MAL = "bien", "cero", "sin-suma", "suma-mala"


@pytest.fixture
def banco(tmp_path):
    return Banco(tmp_path)


def _dele(d: Destino) -> list[str]:
    return [o[5:] for o in d.ordenes if o.startswith("DELE")]


def _estropea(d: Destino, n: str, *como: str) -> None:
    b, t = d.f[n]
    if CERO in como:
        d.f[n] = (b"", t)
    if FALTA in como:
        del d.f[n + ".sha256"]
    if MAL in como:
        d.f[n + ".sha256"] = (f"{'0' * 64}  {n}\n".encode(), t)


def _dias(cuantos: int) -> list[str]:
    """Las <cuantos> anteriores a la de hoy, de la mas nueva a la mas vieja."""
    return [nombre(AHORA - timedelta(days=i)) for i in range(1, cuantos + 1)]


def test_z5_22_una_copia_truncada_sin_suma_no_desplaza_a_una_verificada():
    nombres = [f"coinalyze-full-202612{d:02}T010000Z.tar.gz.enc" for d in range(1, cf.CONSERVA + 2)]
    buenas = nombres[:-2] + nombres[-1:]
    listado = {n: {"type": "file", "size": "4096"} for n in buenas}
    listado.update({n + ".sha256": {"type": "file", "size": "115"} for n in buenas})
    listado[nombres[-2]] = {"type": "file", "size": "0"}
    assert len(buenas) == cf.CONSERVA
    ahora = datetime(2026, 12, 8, 2, tzinfo=UTC)
    borra = cf.retencion(listado, buenas[-1], ahora)
    assert not set(buenas).intersection(borra), borra
    # y con el registro delante: siete verificadas, la octava dicha
    filas = [{"t": ahora, "estado": "OK", "nombre": n, "sha256": "a" * 64, "bytes": "4096"} for n in nombres]
    si, no = cf.verificadas(listado, cf.oks(filas), lambda n: "a" * 64)
    assert si == set(buenas) and no == {nombres[-2]: "0 bytes"}
    assert cf.retencion(listado, buenas[-1], ahora, si) == []


# ---- ocho copias, todas las combinaciones de una estropeada (los tres defectos y sus mezclas, en cada sitio) ----
MEZCLAS = [m for r in (1, 2) for m in itertools.combinations((CERO, FALTA, MAL), r) if set(m) != {FALTA, MAL}]


@pytest.mark.parametrize("como", MEZCLAS, ids="+".join)
@pytest.mark.parametrize("cual", range(7))
def test_ocho_copias_con_una_estropeada_no_borra_nada_y_la_dice(banco, como, cual):
    """Hoy y siete mas: con una de esas siete estropeada quedan siete verificadas, y no sobra ninguna."""
    d = Destino(verificadas(7))
    banco.registra(d.f)
    mala = _dias(7)[cual]
    _estropea(d, mala, *como)
    antes = dict(d.f)
    assert banco.sube(d) == 0
    assert _dele(d) == [] and all(d.f[n] == v for n, v in antes.items())
    f = banco.filas()[-1]
    por = "0 bytes" if CERO in como else "sin .sha256" if FALTA in como else "su .sha256 no es el del registro"
    assert (f["estado"], f["borrados"]) == ("OK", "borrados=0")
    assert f["motivo"] == ("verificada leyendo el destino; 1 sin verificar en el destino, ni cuentan ni se borran: "
                           f"{cf.ts_de(mala):%Y%m%dT%H%M%SZ} ({por})")


@pytest.mark.parametrize("estado", itertools.product((BIEN, CERO, FALTA, MAL), repeat=3), ids="+".join)
def test_con_varias_estropeadas_cada_buena_de_mas_y_solo_ella_se_borra(banco, estado):
    """Hoy, siete buenas fijas y tres viejas en cualquier estado: se borran justo las viejas que esten verificadas."""
    d = Destino(verificadas(10))
    banco.registra(d.f)
    dias = _dias(10)
    for n, como in zip(dias[7:], estado, strict=True):
        _estropea(d, n, como)
    assert banco.sube(d) == 0
    sobran = [dias[6]] + [n for n, como in zip(dias[7:], estado, strict=True) if como == BIEN]  # hoy + 6 son las siete
    assert _dele(d) == sorted(x for n in sobran for x in (n, n + ".sha256"))
    assert all(n in d.f for n, como in zip(dias[7:], estado, strict=True) if como != BIEN)
    malas = sum(como != BIEN for como in estado)
    assert (f"{malas} sin verificar" in banco.filas()[-1]["motivo"]) == bool(malas)


@pytest.mark.parametrize("buenas,borra", [(5, 0), (6, 0), (7, 2), (8, 4)])
def test_el_borde_de_siete(banco, buenas, borra):
    """hoy + 6 = las siete justas: nada; una mas: la mas vieja y su suma. Las estropeadas no mueven el borde."""
    d = Destino(verificadas(buenas))
    banco.registra(d.f)
    for i in range(3):  # tres mas nuevas que todas las buenas menos la de hoy, y sin verificar
        n = nombre(AHORA - timedelta(hours=6 + i))
        d.f[n] = (b"", AHORA)
    assert banco.sube(d) == 0
    assert len(_dele(d)) == borra
    assert sum(cf.es_copia(n) for n in d.f) == 1 + min(buenas, 6) + 3


# ---- ausente, repetido, fuera de orden ----
def test_sin_registro_no_borra_ninguna(banco):
    d = Destino(verificadas(9))
    assert banco.sube(d) == 0
    assert _dele(d) == [] and "9 sin verificar" in banco.filas()[-1]["motivo"]
    assert "sin OK en el registro" in banco.filas()[-1]["motivo"]


def test_un_fallo_o_una_nada_del_registro_no_verifican(banco):
    d = Destino(verificadas(9))
    banco.registra(d.f)
    banco.reg.write_text(banco.reg.read_text().replace("\tOK\t", "\tFALLO\t", 4).replace("\tOK\t", "\tNADA\t", 4))
    assert banco.sube(d) == 0
    assert _dele(d) == [] and "8 sin verificar" in banco.filas()[-1]["motivo"]


def test_manda_la_ultima_ok_de_cada_nombre_aunque_el_registro_venga_desordenado(banco):
    d = Destino(verificadas(8))
    viejas = {n: (b + b"otra", t - timedelta(hours=1)) for n, (b, t) in d.f.items() if cf.es_copia(n)}
    banco.registra(d.f)
    banco.registra(viejas)  # escritas despues, pero de antes: no mandan
    assert banco.sube(d) == 0
    assert len(_dele(d)) == 4 and "sin verificar" not in banco.filas()[-1]["motivo"]
    # al reves: la ultima OK es de otro contenido, y lo que hay en el destino no es lo verificado
    d = Destino(verificadas(8))
    banco.reg.write_text("")
    banco.registra(d.f)
    banco.registra({n: (b"y" * len(d.f[n][0]), t + timedelta(hours=2)) for n, (_, t) in viejas.items()})
    assert banco.sube(d) == 0
    assert _dele(d) == [] and "8 sin verificar" in banco.filas()[-1]["motivo"]


@pytest.mark.parametrize("sobra", [-1, 1])
def test_bytes_distintos_de_los_del_registro_no_cuentan(banco, sobra):
    d = Destino(verificadas(8))
    banco.registra(d.f)
    n = _dias(1)[0]
    b, t = d.f[n]
    d.f[n] = (b[:-1] if sobra < 0 else b + b"x", t)
    assert banco.sube(d) == 0
    assert _dele(d) == [_dias(8)[-1], _dias(8)[-1] + ".sha256"]
    assert "(bytes distintos de los del registro)" in banco.filas()[-1]["motivo"]


def test_repetir_la_pasada_no_borra_mas(banco):
    d = Destino(verificadas(9))
    banco.registra(d.f)
    assert banco.sube(d) == 0 and len(_dele(d)) == 6
    d.ordenes.clear()
    assert banco.sube(d, AHORA + timedelta(hours=12)) == 0
    assert _dele(d) == [] and banco.filas()[-1]["motivo"] == "ya estaba verificada"


def test_la_de_hoy_estropeada_en_el_destino_no_autoriza_a_borrar(banco):
    class Pierde(_Falso):
        def storbinary(self, cmd, fp, blocksize=8192):
            super().storbinary(cmd, fp, blocksize)
            if cmd.endswith(".sha256"):
                self.d.f[cmd[5:]] = (b"basura\n", AHORA)

    d = Destino(verificadas(9))
    banco.registra(d.f)
    d.fabrica = lambda **kw: Pierde(d, **kw)
    # L52-R: antes decia OK con «1 sin verificar» y la siguiente pasada «ya estaba verificada»
    assert banco.sube(d) == 1
    assert _dele(d) == [] and banco.filas()[-1]["estado"] == "FALLO" and "sigue sin verificar" in banco.filas()[-1]["motivo"]


def test_una_suma_suelta_se_dice_y_no_se_borra(banco):
    d = Destino(verificadas(8))
    banco.registra(d.f)
    vieja = nombre(AHORA - timedelta(days=30)) + ".sha256"
    d.f[vieja] = (b"0" * 64, AHORA)
    assert banco.sube(d) == 0
    assert len(_dele(d)) == 4 and vieja in d.f and "(sin su copia)" in banco.filas()[-1]["motivo"]


@pytest.mark.parametrize("contenido,por", [(b"", ".sha256 vacio"), (b"\xff\xfe", "su .sha256 no es el del registro"),
                                           (b"a" * 4097, ".sha256 ilegible")])
def test_un_sha256_que_no_es_una_suma(banco, contenido, por):
    d = Destino(verificadas(7))
    banco.registra(d.f)
    n = _dias(3)[-1]
    d.f[n + ".sha256"] = (contenido, AHORA)
    assert banco.sube(d) == 0
    assert _dele(d) == [] and f"({por})" in banco.filas()[-1]["motivo"]
    assert (f"RETR {n}.sha256" in d.ordenes) == (por == "su .sha256 no es el del registro")


@pytest.mark.parametrize("error,estropeada", [(ftplib.error_perm("550 no"), True), (ConnectionResetError(), False),
                                              (ftplib.error_temp("421 adios"), False)])
def test_si_el_destino_no_da_una_suma_la_copia_de_hoy_sigue_verificada(banco, error, estropeada):
    n = _dias(3)[-1]

    class Corta(_Falso):
        def retrbinary(self, cmd, cb, blocksize=8192):
            if cmd == f"RETR {n}.sha256":
                raise error
            super().retrbinary(cmd, cb, blocksize)

    d = Destino(verificadas(9))
    banco.registra(d.f)
    d.fabrica = lambda **kw: Corta(d, **kw)
    assert banco.sube(d) == 0
    f = banco.filas()[-1]
    assert f["estado"] == "OK"
    if estropeada:
        assert len(_dele(d)) == 4 and "(.sha256 ilegible)" in f["motivo"]
    else:
        assert _dele(d) == [] and f"({type(error).__name__}): no borro nada" in f["motivo"]


def test_una_copia_local_de_0_bytes_no_se_da_por_verificada(banco):
    banco.copia(HOY, b"")
    d = Destino(verificadas(8))
    banco.registra(d.f)
    assert banco.sube(d) == 1
    f = banco.filas()[-1]
    assert d.ordenes == [] and f["estado"] == "FALLO" and "0 bytes" in f["motivo"]
    banco.copia(HOY, b"x")  # un byte ya es una copia
    assert banco.sube(d) == 0 and banco.filas()[-1]["sha256"] == hashlib.sha256(b"x").hexdigest()
