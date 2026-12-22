"""Tabla unica de eventos: BLS (tsv oficial), FOMC (dos paginas de la Reserva Federal) y vencimientos de regla fija.

Salida: resultados/eventos.tsv con tipo, instante UTC, hora de Nueva York y nota.
"""
import calendar
import datetime as dt
import html
import re

from lib import INSUMOS, NY, SALIDA, escribe

MESES = {m.lower(): k for k, m in enumerate(calendar.month_name) if m}
MESES |= {m.lower(): k for k, m in enumerate(calendar.month_abbr) if m}


def _utc(fecha, hh, mm):
    return dt.datetime(fecha.year, fecha.month, fecha.day, hh, mm, tzinfo=NY).astimezone(dt.UTC)


def bls(texto):
    tipos = {"cpi": "CPI", "nfp": "NFP", "ppi": "PPI", "jolts": "JOLTS"}
    for linea in texto.splitlines()[1:]:
        clave, cuando = linea.split("\t")[:2]
        yield tipos[clave.split("-")[1]], dt.datetime.strptime(cuando, "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.UTC), ""


def fomc_actual(texto):
    """Pagina de calendarios (2021 en adelante). Un voto por escrito no es una decision de las 14:00: se descarta."""
    partes = re.split(r"(20\d{2}) FOMC Meetings", texto)
    for anio, cuerpo in zip(partes[1::2], partes[2::2], strict=True):
        for m in re.finditer(r"fomc-meeting__month[^>]*>(.*?)</div>.*?fomc-meeting__date[^>]*>(.*?)</div>", cuerpo, re.S):
            nombre, dias = (html.unescape(re.sub(r"<[^>]+>", "", g)).strip() for g in m.groups())
            if "notation" in dias.lower() or "unscheduled" in dias.lower() or "cancel" in dias.lower():
                yield None, f"{anio} {nombre} {dias}"
                continue
            nums = [int(x) for x in re.findall(r"\d+", dias)]
            trozos = nombre.lower().split("/")
            mes_fin = MESES[trozos[-1]]
            yield dt.date(int(anio), mes_fin, nums[-1]), f"{nombre} {dias}"


def fomc_2020(texto):
    plano = html.unescape(re.sub(r"<[^>]+>", " ", texto))
    for m in re.finditer(r"([A-Z][a-z]+) (\d+)(?:-(\d+))? *(\([a-z ]+\))? *Meeting - 2020", plano):
        if m.group(4):
            yield None, m.group(0)
            continue
        yield dt.date(2020, MESES[m.group(1).lower()], int(m.group(3) or m.group(2))), m.group(0)


def vencimientos():
    for anio in range(2020, 2028):
        for mm in range(1, 13):
            ult = dt.date(anio, mm, calendar.monthrange(anio, mm)[1])
            v = ult - dt.timedelta(days=(ult.weekday() - 4) % 7)
            tipo = "VTO_TRIM" if mm in (3, 6, 9, 12) else "VTO_MES"
            yield tipo, dt.datetime(v.year, v.month, v.day, 8, tzinfo=dt.UTC), "regla fija"


def eventos():
    with open(f"{INSUMOS}/calendario/bls-2020-2027.tsv", encoding="utf-8") as f:
        ev = list(bls(f.read()))
    fuera = []
    for nombre, lector in (("fomc-2020.htm", fomc_2020), ("fomc-calendars.htm", fomc_actual)):
        with open(f"{INSUMOS}/calendario/{nombre}", encoding="utf-8", errors="replace") as f:
            for fecha, nota in lector(f.read()):
                if fecha is None:
                    fuera.append(nota)
                else:
                    ev.append(("FOMC", _utc(fecha, 14, 0), nota))
    ev += list(vencimientos())
    ev.sort(key=lambda e: (e[1], e[0]))
    return ev, fuera


def main():
    ev, fuera = eventos()
    escribe(f"{SALIDA}/eventos.tsv", ["tipo", "utc", "nueva_york", "dia", "nota"],
            [(t, f"{u:%Y-%m-%dT%H:%MZ}", f"{u.astimezone(NY):%H:%M}", "LMXJVSD"[u.weekday()], n) for t, u, n in ev])
    cuenta = {}
    for t, u, _ in ev:
        k = (t, f"{u.astimezone(NY):%H:%M}" if not t.startswith("VTO") else f"{u:%H:%MZ}")
        cuenta[k] = cuenta.get(k, 0) + 1
    print(cuenta)
    print("descartados:", fuera)
    print({a: sum(1 for t, u, _ in ev if t == "FOMC" and u.year == a) for a in range(2020, 2028)})


if __name__ == "__main__":
    main()
