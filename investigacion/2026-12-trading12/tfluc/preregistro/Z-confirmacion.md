# Z · Qué queda congelado y cómo se confirma

Escrito después de medir ajuste, selección y robustez, y ANTES de abrir el tramo 2025-07..2026-12 y de que exista el dato futuro.

**Lo congelado** está celda a celda en `CONGELADO.tsv`: solo lo que pasó Holm en ajuste Y selección con el mismo signo y además su prueba de robustez. No hay ninguna CANDIDATA:
todo son DESCRIPTORES (reparto, tamaño del movimiento), ninguno es una regla para ganar.
- Fuera, aunque pasaron Holm: el punto medio de la cuota de información (cotas de 18 a 98: no identifica nada), «en las velas grandes el contado pesa más» (R4: lo fabrica el corte),
  «tras tocar la zona se mueve más» (R2: eran precios sin visitar), GB contra trasplante (no gana al espejo), libro a 5 % y 4 h (R1). SOL en 1 día no pasó Holm.
- Los muros (T55-Q3 y Q5) tienen una sola muestra de 10 días: SIN CALIBRAR, no se congelan.

**Tramo ya usado (2025-07..2026-12-15).** Se mira UNA vez y solo para estas celdas más las seis de F2 (banda de 0,2 %, que no existe antes). No decide clase: se publica como «tramo ya
usado». `comun.anota` tira cualquier otra fila antes de escribirla o enseñarla. G ya se midió en todos sus tramos a la vez, como decía su preregistro; no pasó nada, no congela nada.

**Confirmación con dato futuro: `scripts/confirma.py`.** Dato desde 2026-12-23T00:00Z. Dos lecturas, cada una UNA vez:
- **L1, 2027-09-24**, dato hasta 2027-09-23: E1 (17), E2c y R3 (los segundos de 2027-03 y 2027-06), E4 BTC, E5 (3), T50-Q1, libro cargado a 5 min y 1 h con su R1 (4 + 4). 32 celdas.
- **L2, 2028-12-24**, dato hasta 2028-12-23: libro a 1 % y 4 h con su R1, y zona ya barrida (T58-Q4) con su R2. 4 celdas. Va más tarde porque con nueve meses no habría potencia: con el error
  típico de la selección, 24 meses dan ~80 % para un efecto como el visto.

**Regla.** Mismo código, mismos umbrales, semilla 32052, bloques iguales. Una celda se CONFIRMA si el signo es el de `CONGELADO.tsv` y su p de Holm (sobre las celdas de su lectura) < 0,05; si
no, se retira de la pantalla. Una celda con robustez (F1 con R1, T58-Q4 con R2, E2c con R3) solo se confirma si pasan las dos. Antes de leer se comprueba que las series cubren el 95 % de
los minutos de la ventana; si no, no se lee y no se gasta. Cada lectura queda sellada en `preregistro/LEIDO.tsv`; una segunda se niega.
**Ensayo.** `confirma.py ensayo` hace pasar la selección (2024-01..2025-06) por la maquinaria del futuro y exige las mismas cifras que las publicadas.
