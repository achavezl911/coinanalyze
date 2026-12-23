# Lo que se congela tras ajuste y seleccion

Escrito despues de ver ajuste y seleccion y ANTES de abrir el tramo ya usado. Ninguna celda es CANDIDATA ni DESCRIPTOR; se congela lo que mandaba el preregistro (C1-C3) y dos cosas mas
vistas despues (C4 y C5).

| Id | Hipotesis (C1-C4, contra el rango al azar; C5, contra la tasa base) | Ajuste | Seleccion | Signo que se espera |
|---|---|---|---|---|
| C1 | r12 agrupado de los springs (Q1) | -0,06 [-0,33; +0,22] | -0,20 [-0,58; +0,17] | positivo |
| C2 | r12 agrupado de los upthrusts (Q2) | +0,47 [+0,18; +0,76] | +0,25 [-0,21; +0,71] | positivo |
| C3 | r12 con volumen bajo menos con alto (Q3) | +0,33 [-0,34; +0,97] | +0,52 [-0,81; +1,70] | positivo |
| C4 | r12 del upthrust de D1 en 1h | +1,13 [+0,60; +1,71] | +0,67 [+0,09; +1,31] | positivo |
| C5 | r12 tras un climax en 1h, los dos lados, en la direccion de la teoria (girar) | -0,53 [-0,80; -0,23] | -0,48 [-0,88; +0,02] | NEGATIVO: el precio sigue, no gira |

- **C4 esta elegida A POSTERIORI**: es la celda de F1 que mas cerca se quedo (pasa Holm en ajuste; en seleccion p = 0,032 suelta y no pasa). Elegir la mejor de doce hincha su tamano; por eso no cuenta como
  hallazgo y solo vale lo que diga con datos nuevos. Con barreras no paga en ninguno de los dos tramos (-4,5 y -10,7 pb netos).
- **C5 tambien es A POSTERIORI**, y va contra la teoria: salio en la parte descriptiva de las fases. Seguir el movimiento tras el climax con las barreras de siempre no paga (-2,9 y -7,1 pb netos).
- Definiciones, codigo y umbrales: los del preregistro, sin tocar.
- Tramo ya usado (2025-07..2026-12-21): `usado.py`, una sola vez, solo estas cinco. No decide.
- Confirmacion: datos desde 2026-12-23T00:00Z, `confirma.py`, UNA lectura el **2029-07-01** (30 meses). Por que tan tarde: con los casos por anio que hay, ver una mejora de medio sigma en C2 pide unos dos anios y
  ver en C4 algo del tamano que se vio, unos dos y medio (C5, uno y medio). C3 no llegara: solo uno de cada cinco avisos tiene volumen bajo.

## Veredicto de cada una, fijado hoy

- **CONFIRMA:** Holm entre las cinco < 0,05 y el signo de la tabla. Que ademas PAGUE exige el neto con barreras > 0 con su IC fuera del 0.
- **REFUTA:** el extremo de arriba del IC queda por debajo de la mitad de lo visto (C2: 0,24; C4: 0,33; C5, al reves: el de abajo por encima de -0,24) o, donde no se vio nada, de lo que cuesta operar en 1h (C1: 0,19; C3: 0,19).
- **INCONCLUSO:** lo demas. No se alarga ni se repite.
