# Lo que se congela tras ajuste y seleccion (antes de abrir el tramo ya usado)

Todo lo demas (F1, F2, F3, F4, F6 y el resto de F5) salio RUIDO o SIN CALIBRAR: no se congela y no se vuelve a mirar.

| Id | Hipotesis | Ajuste | Seleccion | Signo que se espera |
|---|---|---|---|---|
| C1 | S1 de la tendencia E en 3m (la etiqueta sigue igual 10 velas despues, menos lo que da el azar) | -0,043 | -0,031 | negativo |
| C2 | S1 de E en 9m | -0,048 | -0,031 | negativo |
| C3 | S1 de E en 15m | -0,049 | -0,036 | negativo |
| C4 | S1 de la tendencia D en 3m | -0,039 | -0,042 | negativo |
| C5 | S1 de D en 9m | -0,022 | -0,033 | negativo |
| C6 | MAG de `choch` en 3m (recorrido en 30 min tras cerrar mas alla del ultimo pivote contra la tendencia), contra A y B | -0,033 | -0,037 | negativo |

- Definiciones, codigo y umbrales: los del preregistro comun, F7 y F5, sin tocar.
- Definicion de tendencia para la pantalla, por la regla escrita antes de medir (mayor mejora media de S1 en ajuste entre los marcos
  calibrados): **D** (+0,004 de media frente a -0,036 de E).
- Tramo ya usado (2025-07-01..2026-12-15): `usado.py`, una sola vez, Holm entre las seis. No decide.
- Confirmacion: datos desde 2026-12-23T00:00Z, `confirma.py`, una sola vez.
