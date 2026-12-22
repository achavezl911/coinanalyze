# F · T55: desequilibrio del libro y órdenes que desaparecen

**Dato, mirado antes de medir (solo su forma).** Profundidad pública del perpetuo BTC de Binance por bandas, cada ~30 s: ±1 % a ±5 % desde 2023-01-01; la banda de ±0,2 %
existe solo desde 2026-01-16, así que no tiene ajuste ni selección. ETH y SOL no están. Libro propio: la primera foto de cada minuto por bolsa, 2026-12-06..21 (16 días), niveles en
monedas. Con fotos NO se ven cancelaciones: que un nivel falte en la foto siguiente puede ser cancelación, ejecución o que salió del alcance guardado.

`I_x` = (compra − venta) / (compra + venta), en USD, acumulado hasta ±x %. Se mira cada 5 min con la última foto de los 2 min anteriores. Estado `cargado de compras` =
`I_x` >= percentil 90 de los 30 días anteriores; `cargado de ventas` = <= percentil 10. Aviso = entrar en el estado tras 60 min fuera de él.

**Familia F1 (12), BTC.** Bandas 1 % y 5 %; horizontes 5 min, 1 h y 4 h; dos lecturas: (a) dirección: r(cargado de compras) menos r(cargado de ventas), pb, cada lado contra su
celda (trimestre x hora x finde); (b) magnitud: |r| en sigmas de M1, los dos estados juntos menos la celda. Ajuste 2023, selección 2024-01..2025-06. Para CANDIDATA, el
neto de operar a favor del lado cargado tiene que pasar por sí solo.
**F2, banda de 0,2 %.** Las mismas seis cuentas, 2026-01-16..12-15: `usado`, SIN CALIBRAR por construcción.
**F3, libro propio (descriptivo).** Por bolsa y moneda: hasta dónde llega lo guardado, `I` a 0,1 %, 0,5 % y 1 % donde llegue, acuerdo de signo entre bolsas en el mismo minuto,
cuánto dura el signo, y correlación con el cambio del precio a 5 y 60 min.

**Muro** = nivel guardado cuyo valor es >= U, el umbral semanal de «orden grande» de T41 por activo y tipo de mercado, el último publicable antes de la muestra (2026-11-12):
BTC 2.363.219 / 491.484, ETH 1.477.615 / 135.928, SOL 346.404 / 86.330 USD (futuros / contado). APARECE en la foto en que llega a U habiendo, en la foto anterior, la mitad o
menos de eso (los dos valores conocidos). DESAPARECE en la primera foto en que vale menos de la mitad de lo que valía al aparecer. TOCADO = el precio llega al nivel: mínimo o máximo
del minuto del perpetuo de Binance, llevado a la bolsa del muro por la razón de sus precios medios. Si desaparece en el mismo minuto en que lo tocan, cuenta como tocado. Nivel que
sale del alcance guardado o foto que falta = censurado, no es «desapareció». Hacen falta velas de 1 min: los muros se miden 2026-12-06..15 (10 días); el resto del libro, 16 días.

## Banco T55 (familia propia de 5)
- **Q1.** BTC, `I_1` cargado de compras: P(acumulación) = el OI en contratos sube Y el flujo neto de futuros es comprador en las 4 h siguientes, menos la celda. Hipótesis: en el
  tercil movido. Los otros terciles, descriptivos.
- **Q2.** Largos de BTC cada 4 h, 1:1 a sigma de 1 día, 24 h. Si `I_1` entra en `cargado de ventas` con el largo abierto: salir contra seguir. Control: salir a la misma edad sin
  aviso (trimestre x edad).
- **Q3.** Las nueve bolsas y las tres monedas: fracción de muros que desaparece en 60 min SIN haber sido tocada (sobre los no censurados), menos la de los niveles corrientes que
  aparecen igual de repente (al menos el doble que en la foto anterior) pero valen U/2 o menos y al menos la mediana de su foto. Estratos: bolsa x moneda x lado x distancia (0-10, 10-25,
  25-50, 50-100, más pb). Como mucho 20 corrientes por muro, al azar. Bloque = 6 horas. Descriptivo: tamaño, distancia y vida de los que desaparecen y los que no.
- **Q4.** BTC, empujón de compra de 5 min (la definición de T50-Q2): venta disponible a 1 % (`v1`) antes, al acabar y 5 min después. `Repuesta` si a los 5 min hay al menos lo de antes.
  Hipótesis: cambio del precio en los 60 min siguientes, repuesta menos no repuesta. Descriptivo: cuánto se consume y cuánto vuelve.
- **Q5.** Mismo muro (bolsa, moneda, lado, nivel) que desaparece y vuelve a aparecer entre 5 min y 24 h después con tamaño a razón <= 1,5. De los tocados estando en pie, FRENA = en los 15 min
  desde el toque el precio no lo pasa por más de 5 pb. P(frena | segunda o posterior aparición) menos P(frena | primera), estratos bolsa x moneda x lado. Bloque = 6 horas.
La palabra «spoofing» solo como sospecha estimada; aquí no se afirma de ninguna orden.
