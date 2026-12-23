"""HAL-3 · K133 lee el log de Postgres como texto, tenga los bytes que tenga: ni pierde una cancelacion ni la cuenta dos veces.

La noche del 2026-12-23 K133 dijo NO MEDIDO porque zgrep contesto «binary file matches»: el corte de luz del 12-22 dejo un
tramo de ceros en el log (las del 12-18 al 12-22 habia medido, y salio ROJO). Los canales falsos y el log plantado son los
de test_k133_barridos.py; aqui se le meten bytes que no son UTF-8 en el fichero vivo, en el .1 y en el comprimido.
"""

import gzip
import random
from datetime import timedelta

import pytest
from test_k133_barridos import (
    AHORA,
    BASE,
    HOY,
    LOCK,
    LOG,
    TIMEOUT,
    _corre,
    _linea,
    _log,
    _mas,
    _siembra,
)

# La linea que deja un intento de entrar con un usuario que no es UTF-8: Postgres lo escribe tal cual en su log.
AJENA = b'%s 03:00:00.500 UTC [77] \xff\xfe\xe9@\xc3\x28 FATAL:  password authentication failed for user "\xff\xfe\xe9"\n'
CEROS = b"\0" * 4096
SUFIJOS = {".2.gz": -10, ".1": -4, "": -1}  # un dia de cada fichero


def _lee(tmp_path, sufijo):
    crudo = (tmp_path / "logs" / f"{LOG}{sufijo}").read_bytes()
    return gzip.decompress(crudo) if sufijo.endswith(".gz") else crudo


def _lineas(crudo):
    return crudo.splitlines(keepends=True)


def _pon(tmp_path, sufijo, crudo):
    (tmp_path / "logs" / f"{LOG}{sufijo}").write_bytes(gzip.compress(crudo) if sufijo.endswith(".gz") else crudo)


def _dia(d):
    return str(HOY + timedelta(days=d)).encode()


def _mide(tmp_path):
    _siembra(tmp_path, (24, BASE))
    return _corre(tmp_path, _mas(100_000_000))


def _ensucia(tmp_path, sufijo, linea=None):
    """Una linea ajena delante de la primera cancelacion del fichero, o en su mitad si no tiene."""
    lineas = _lineas(_lee(tmp_path, sufijo))
    en = next((i for i, x in enumerate(lineas) if b"canceling" in x), len(lineas) // 2)
    lineas.insert(en, linea or AJENA % _dia(SUFIJOS[sufijo]))
    _pon(tmp_path, sufijo, b"".join(lineas))


@pytest.mark.parametrize("sufijos", [("",), (".1",), (".2.gz",), ("", ".1", ".2.gz")], ids=["vivo", "rotado", "comprimido", "los-tres"])
@pytest.mark.parametrize(("n", "rc"), [(1, 0), (2, 1)])
def test_un_byte_que_no_es_utf8_no_para_la_medida(tmp_path, sufijos, n, rc):
    """El borde exacto: una al dia es VERDE y dos es ROJO, con los bytes raros en cualquiera de los tres ficheros."""
    _log(tmp_path, [(-10, TIMEOUT, 3), (-4, TIMEOUT, n), (-1, TIMEOUT, 1), (-1, LOCK, 2)])
    for s in sufijos:
        _ensucia(tmp_path, s, AJENA % _dia(SUFIJOS[s]) + CEROS + b"\n")
    r, salida = _mide(tmp_path)
    assert r == rc and f"cancelaciones max {n}/dia" in salida.splitlines()[0], salida
    assert f"statement_timeout {n + 1} en" in salida and "lock_timeout 2 (no decide)" in salida, salida


@pytest.mark.parametrize("raro", [b"\xff\xfe", b"\x85", b"\r", b"\x0c", b"\x1c", b"\xe2\x80\xa8", b"\x0b"])
def test_los_bytes_raros_dentro_de_la_linea_de_la_cancelacion(tmp_path, raro):
    """En el usuario de la propia linea: es una sola linea y una sola cancelacion."""
    _log(tmp_path, [(-4, TIMEOUT, 1), (-1, TIMEOUT, 1)])
    for s in (".1", ""):
        _pon(tmp_path, s, _lee(tmp_path, s).replace(b"coinalyze@coinalyze ERROR:", b"coin" + raro + b"alyze@coinalyze ERROR:"))
    rc, salida = _mide(tmp_path)
    assert rc == 0 and "cancelaciones max 1/dia" in salida.splitlines()[0] and "statement_timeout 2 en" in salida, salida


@pytest.mark.parametrize("cortada", [b"", b"2026-12-12 09:59:58.001 UTC [12] coinalyze@coin"], ids=["ceros", "linea-cortada-y-ceros"])
@pytest.mark.parametrize(("n", "rc"), [(1, 0), (2, 1)])
def test_los_ceros_de_un_corte_de_luz_no_se_llevan_la_cancelacion(tmp_path, cortada, n, rc):
    """El tramo de ceros se queda pegado a la primera linea de despues: la cancelacion es suya, con su hora."""
    _log(tmp_path, [(-4, TIMEOUT, n)])
    crudo = _lee(tmp_path, ".1")
    en = crudo.index(b"%s 10:00:00.123" % _dia(-4))
    _pon(tmp_path, ".1", crudo[:en] + cortada + CEROS + crudo[en:])
    r, salida = _mide(tmp_path)
    assert r == rc and f"cancelaciones max {n}/dia" in salida.splitlines()[0], salida


def test_dos_cancelaciones_en_la_misma_linea_separadas_por_ceros_son_dos(tmp_path):
    _log(tmp_path, [(-4, TIMEOUT, 1)])
    linea = b"%s 11:00:00.123 UTC [99] coinalyze@coinalyze %s" % (_dia(-4), TIMEOUT.encode())
    _ensucia(tmp_path, ".1", linea + CEROS + linea + b"\n")
    rc, salida = _mide(tmp_path)
    assert rc == 1 and "3 el 2026-12-12" in salida, salida


def test_una_cancelacion_que_perdio_su_hora_no_se_adivina(tmp_path):
    _log(tmp_path, [(-4, TIMEOUT, 1)])
    _ensucia(tmp_path, ".1", CEROS + b"0:00.123 UTC [99] coinalyze@coinalyze %s\n" % TIMEOUT.encode())
    rc, salida = _mide(tmp_path)
    assert rc == 2 and "el log de 140 no dio lo esperado en cancelaciones" in _linea(salida, "cancelaciones"), salida


def test_las_ultimas_lineas_con_bytes_raros_siguen_diciendo_hasta_donde_llega_el_log(tmp_path):
    """Lo unico de hoy va detras de los ceros: el log no acaba ayer."""
    _log(tmp_path, [(-4, TIMEOUT, 1)])
    ayer = b"".join(x for x in _lineas(_lee(tmp_path, "")) if not x.startswith(_dia(0)))
    _pon(tmp_path, "", ayer + CEROS + AJENA % _dia(0))
    rc, salida = _mide(tmp_path)
    assert rc == 0, salida
    _pon(tmp_path, "", ayer + CEROS)
    rc, salida = _mide(tmp_path)
    assert rc == 2 and "antes de hoy" in _linea(salida, "cancelaciones"), salida


def test_diferencial_con_bytes_raros_da_lo_mismo_que_sin_ellos(tmp_path):
    """Al azar: lineas ajenas y ceros entre las del log no cambian ni una cifra de la salida."""
    azar = random.Random(20261223)
    for caso in range(6):
        eventos = [(d, azar.choice((TIMEOUT, LOCK)), azar.randint(1, 3), azar.randint(0, 20)) for d in azar.sample(range(-12, 0), 5)]
        limpio, sucio = tmp_path / f"l{caso}", tmp_path / f"s{caso}"
        for d in (limpio, sucio):
            d.mkdir()
            _log(d, eventos)
        for s, dia in SUFIJOS.items():
            lineas = _lineas(_lee(sucio, s))
            for _ in range(8):
                lineas.insert(azar.randint(1, len(lineas) - 1), azar.choice((AJENA % _dia(dia), CEROS, b"\xff\r\x85 \x0c\n")))
            _pon(sucio, s, b"".join(lineas))
        a, b = _mide(limpio), _mide(sucio)
        assert a[0] in (0, 1) and a == b, (a, b)


def test_el_canal_caido_sigue_siendo_no_medido(tmp_path):
    _log(tmp_path, [(-4, TIMEOUT, 1)])
    _ensucia(tmp_path, "")
    _siembra(tmp_path, (24, BASE))
    rc, salida = _corre(tmp_path, _mas(100_000_000), AHORA, PROD_MUDO="1")
    assert rc == 2 and "NO MEDIDO" in _linea(salida, "cancelaciones"), salida
