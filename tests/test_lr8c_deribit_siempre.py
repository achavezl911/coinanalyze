"""LR8-C · deribit_perp se lee siempre de su servidor historico: una respuesta corta nunca es un minuto de ceros, tampoco en lo de hoy.

Los dobles contestan por los dos servidores; lo que tiene que salir lo cuenta `a_mano`, que no usa nada de la herramienta."""
from __future__ import annotations

import random
from datetime import timedelta
from decimal import Decimal as D

import pytest
from test_lr2_copia import base, todo  # noqa: F401 -- base es una fixture
from test_lr8_deribit_historico import HIST, Deribit, V, mercado
from test_lr8r_paginas import _al_azar, paginas, reales, verdad  # noqa: F401 -- paginas y reales son fixtures
from test_orderflow_repone_pg import MIN, M, R, bd, dsn, ms  # noqa: F401 -- bd y dsn son fixtures

H = timedelta(hours=1)


def lee(red, minutos: int, ahora):
    """Los minutos que se darian por enteros con la fuente que toca a esa hora, y el motivo si se para."""
    out, motivo = {}, None
    fuente = R.fuente_de(V, M, ahora, R.DiasUsdm())
    try:
        for s, acc in R.por_minuto(fuente(red, V, "BTC", ms(M), ms(M + minutos * MIN)), ms(M) // 1000, ms(M) // 1000 + 60 * minutos,
                                   D(1), D(10**9), V):
            out[M + (s - ms(M) // 1000) // 60 * MIN] = (acc.celdas, acc.ops)
    except R.Pendiente as p:
        motivo = str(p)
    return out, motivo


class Corto(Deribit):
    """Contesta corto: le quita unas cuantas operaciones a las paginas que tocan, al principio, en medio o al final, y dice lo que dice
    `hay_mas` (la verdad, True o False)."""

    def __init__(self, ops, ahora, tope, rnd, donde, hay_mas, cada):
        super().__init__(ops, ahora, tope)
        self.rnd, self.donde, self.hay_mas, self.cada, self.cortas = rnd, donde, hay_mas, cada, 0

    def json(self, url, params, pausa=0.0):
        x = (r := super().json(url, params, pausa))["result"]
        n = len(x["trades"])
        if params["sorting"] == "asc" and n and self.rnd.random() < self.cada:
            k = self.rnd.randint(1, n)
            a = {"principio": 0, "medio": self.rnd.randint(0, n - k), "final": n - k}[self.donde]
            x["trades"] = x["trades"][:a] + x["trades"][a + k:]
            x["has_more"] = x["has_more"] if self.hay_mas is None else self.hay_mas
            self.cortas += 1
        return r


@pytest.mark.parametrize("hay_mas", [True, False, None])
@pytest.mark.parametrize("donde", ["principio", "medio", "final"])
def test_1_mil_respuestas_cortas_ni_un_minuto_falso(donde, hay_mas):
    """112 casos por forma, 1.008 en total: lo pedido, de hace dos horas."""
    rnd = random.Random(f"{donde}{hay_mas}")
    cortas = parados = 0
    for _ in range(112):
        n = rnd.randint(1, 10)
        ops = _al_azar(rnd, n)
        red = Corto(ops, M + 2 * H, rnd.choice((9, 20, 40, 1000)), rnd, donde, hay_mas, rnd.choice((0.3, 1)))
        dados, motivo = lee(red, n, M + 2 * H)
        bien = verdad(ops, M, n)
        assert dados == {t: bien[t] for t in dados}, (motivo, red.hosts())
        assert motivo is not None or dados == bien
        cortas, parados = cortas + bool(red.cortas), parados + (motivo is not None)
    assert cortas > 60 and parados > 25


def test_1_seis_de_diez_minutos_a_cero():
    """El caso del informe: contesta los cuatro primeros minutos y dice que no hay mas."""
    ops = mercado(M - 10 * MIN, 40)

    def corta(host, p, r):
        r["result"] = {"trades": [x for x in r["result"]["trades"] if x["timestamp"] < ms(M + 4 * MIN)], "has_more": False}
        return r

    dados, motivo = lee(Deribit(ops, M + 2 * H, rompe=corta), 10, M + 2 * H)
    assert dados == {t: x for t, x in verdad(ops, M, 10).items() if t in dados} and len(dados) <= 4
    assert "se acaba en la operacion" in motivo


@pytest.mark.parametrize("hace", [H, 23 * H, 72 * H])
def test_1_las_paginas_grabadas_dan_lo_mismo_a_cualquier_edad(reales, hace):  # noqa: F811
    red = Deribit(reales, M + hace, revuelve=False)
    assert lee(red, 21, M + hace) == (verdad(reales, M, 21), None) and red.hosts() == {HIST}
