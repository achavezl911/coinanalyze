# Diseño: lo que cambia sobre `../tconf/DISENO.md`

El diseño de la lectura futura (lista de huecos, ruta, coste) está en `../tconf/DISENO.md` y sigue valiendo. Aquí va solo lo que añade este cierre. Nada va a producción ni al bot hasta que pase la compuerta de datos de 72 h.

## 1. Lo que tiene que empezar ya

| Qué | Por qué no puede esperar | Tamaño |
|---|---|---|
| **Rehacer el OI de la cinta derivada (v2) del 2026-07-21 al 2026-11-12** con los ficheros que Binance volvió a publicar | v2 lleva la etiqueta cinco minutos antes de tiempo: coincide con la copia mala en las 99.016 lecturas que se pueden comparar. `tfluc/scripts/base.py` saca el OI de v2, no de los ficheros diarios, así que bajar otra vez los ficheros no lo arregla | 357 ficheros, 4 MB |
| **Cambiar los ficheros malos de `/datos/externo/binance-vision/metrics`** por los buenos (357, ya bajados en `tconff/metrics`) | cualquier estudio que los lea mira cinco minutos adelante | 4 MB |
| **Comprobar la etiqueta al alargar v2** más allá del 2026-11-12 | la bolsa puede volver a publicar un día; hay que guardar de qué bajada sale cada uno | una línea por día |

Las dos celdas que leen OI (C35 y C36) empiezan a mirar el 2026-11-22, después del tramo malo. No corre peligro la lectura; sí los estudios que usen el verano de 2026.

## 2. Contrato de las dos reglas

- **Mes** (`tfluc/scripts/empuje.py`, `meses_sin_dato`): entra una serie de velas, su marco y la ventana; salen los meses con menos de la mitad de sus velas válidas. La usan la lectura (`e.py`, `por_semana`) y la cuenta de `mira` (`tconf/scripts/cuentas.py`,
  `_velas`): una sola función, para que no puedan decir cosas distintas.
- **OI** (`tfluc/scripts/base.py`, `flujos`): la lectura sale de su fila; si no hay, NaN.
- En la ruta `GET /api/estudios/lecturas` de `../tconf/DISENO.md` cada celda de velas lleva además `meses_sin_dato: ["2027-05"]`. Sale de la cuenta, no de ningún resultado.

Aviso para esa ruta: «A {moneda} le falta más de la mitad de {mes} en velas de {marco}: ese mes no cuenta. **Puede** que la comprobación se quede corta; hoy lleva {n_ef} semanas de las 30 que hacen falta.»

## 3. Coste

La regla del mes, menos de un segundo por celda. Sin tablas nuevas ni cálculo en vivo.

## 4. Plan

| PR | Tamaño | Qué | Hecho cuando |
|---|---|---|---|
| 1 | S | esta rama en `main` | las pruebas de `tfluc`, `tconf`, `tconff` y `rep1` pasan, y `mira 2027-09-24` arranca |
| 2 | S | el OI de v2 desde el 2026-07-21, con los ficheros buenos | `tconff/scripts/base_propia.py` dice 0 lecturas iguales a la copia mala |
| 3 | M | la cinta derivada desde el 2026-11-13 y la lista de huecos, mes a mes | lo de `../tconf/DISENO.md`, PR 2 |

## 5. Lo que tiene que decidir el operador

1. **C9 y C10** (ETH 15 min y 1 h). Con la regla del mes, el ajuste de 2023 se les queda en 27 y 23 semanas, por debajo de 30. Hoy siguen en el congelado porque la enmienda no da ni quita clases. O se quedan, porque la selección (79 semanas) no pierde ningún mes, o salen
   por la misma razón que C11 y C12. Tiene que ser antes de la lectura.
2. **Una celda corta para toda la lectura.** La regla dice que esa celda no se lee; no dice si las otras 29 se pueden leer sin ella. Se ha dejado como estaba: se espera. La ventana tiene 39 semanas y cada mes que sale quita unas 4, así que con dos meses malos en un solo marco no se lee nada
   y habría que congelar otra fecha.
