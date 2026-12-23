# Enmienda 1 · dos reglas para el dato que falta, aceptadas por el operador antes de la primera lectura

Escrita el 2026-12-23, antes de programarlas, de medir qué cambian y de que exista ningún día de la ventana futura completo. Vienen de la auditoría de REP-1 (punto 0.4) y el operador las aceptó palabra por palabra. Valen
para las dos lecturas (2027-09-24 y 2028-12-24). No cambian ninguna celda, signo, umbral, fecha, semilla ni bloque.

## Regla del mes
> A coin-month with fewer than half of its candles valid in that frame leaves that cell whole, counted as «sin dato»; a cell left with under 30 weeks is not read.

Un mes de una moneda con menos de la mitad de sus velas válidas en ese marco sale entero de esa celda y se cuenta como «sin dato»; una celda que se quede con menos de 30 semanas no se lee.
- Celdas a las que toca: las que se miden vela a vela en un marco, E1 (C1-C10, C13-C17) y E4 (C20). Las demás no tienen marco de velas con meses.
- Velas de un mes: las de ese mes que caben enteras en la ventana. Válida: la de siempre (95 % de sus minutos con los seis mercados y los dos precios). La mitad justa se queda.
- «No se lee»: la fila sale sin cifra, con sus semanas y sus meses dichos. En `confirma.py` una celda sin cifra cuenta con p = 1 y sale NO CONFIRMADA; el envoltorio (`../tconf`) no abre la lectura si una celda no llega.
- Por qué: E1 tipifica cada mes, y un mes con una sola vela no tiene desviación y vacía la celda entera (REP-1, ETH 4 h y 1 día de 2023).

## Regla del OI
> A reading is taken from its own row whatever the coverage of the trades, as with funding; a missing one stays missing, never 0.

Una lectura de posiciones abiertas se toma de su propia fila, tenga ese minuto las operaciones que tenga, igual que el funding; la que falta sigue faltando y nunca vale 0.
- `base.py` leía las dos cosas solo de los minutos con cobertura 1. Cambian el OI de Binance y el de Bybit, y el pago de funding (REP-1 ya lo leía así con su propio cargador; aquí pasa al del estudio).
- Precio del contado, compra menos venta y volumen siguen saliendo solo de los minutos con cobertura 1.

## Qué NO hace esta enmienda
- **No vuelve a dar clases.** En el código la regla del mes solo actúa sobre el tramo `futuro`: ajuste, selección y tramo ya usado salen como se publicaron. Qué les pasaría con ella se mide una vez y se publica al lado
  (`../tconff/tablas`). Si alguna celda congelada se quedara en el ajuste con menos de 30 semanas, se dice y decide el operador; aquí no se quita ni se pone ninguna.
- No añade permiso para leer por partes: la lectura sigue siendo una.

Congelado nuevo: cambian `scripts/base.py`, `scripts/empuje.py` y `scripts/e.py`; `CONGELADO.tsv` y el resto, no. Las cifras de `../rep1` se reproducen con el código de su commit (`f23e4b4b`).
