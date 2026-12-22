# Preregistro común de T50, T55 y T58

Escrito antes de ver ningún resultado. La sesión anterior (tflu) dejó cinco guiones de preparación y ninguna medida. Lo que no está aquí ni en los otros
documentos de esta carpeta es EXPLORATORIO y no decide.

**Tiempo.** Rejilla de 1 minuto UTC. El minuto `i` se conoce entero en `i + 1`. Un aviso en `e` usa solo minutos `< e` y quien le hace caso entra o sale a la
apertura de `e`. El OI de Binance es una foto en su marca `T`; para avisar se usa como lo publica v2 (hasta 5 min más tarde, prudente); para EXPLICAR un
movimiento ya pasado se alinea con la foto (`T`).

**Muestras.** Ajuste hasta 2023-12; selección 2024-01..2025-06; `usado` 2025-07..fin del dato, tramo YA GASTADO por estudios anteriores: se mira una vez, solo
para lo congelado, y no decide. Donde hacen falta los seis mercados (tres de futuros, tres de contado) el ajuste es solo 2023. Purga: un caso cuyo horizonte cruza
el final de su tramo se quita.

**Vara.** `scripts/vara.py`, la misma cuenta que T47: sigma prevista M1 con días anteriores, remuestreo por bloques (10.000 réplicas, semilla 32052, IC 95 %),
control por estratos, Holm al 5 % por familia y tramo. Bloque: mes para horizontes de hasta 3 días; semana en E; día en lo que solo tiene días sueltos.
`n_ef` = casos que no se pisan (las tres monedas juntas).

**Costes.** 11 pb ida y vuelta + 1 de diferencial + 0,5 de deslizamiento = 12,5 pb, y el funding pagado aparte; estrés +2 pb. Objetivo y stop en el mismo minuto =
stop. Un minuto sin dato es NaN, nunca 0.

**Clases.** CANDIDATA: ventaja NETA que pasa Holm en ajuste Y selección con el mismo signo. DESCRIPTOR: pasa Holm en los dos con el mismo signo pero informa de
magnitud, volatilidad, reparto o contexto, no de ganancia. RUIDO: lo demás. SIN CALIBRAR: n < 30, n_ef < 30 o sin ajuste/selección. Aquí nadie da SEÑAL.

**Sesiones.** `finde` = sábado y domingo UTC; `eeuu` = 09:30-16:00 de Nueva York en laborable; `madrugada` = 06:00-12:00Z en laborable; `resto` = lo demás.

**Ya medido y que no se repite.** #39 (la diferencia contado-futuros no anticipa a 4 h), T32 (ninguna precedencia entre mercados por minutos se sostiene), #34c
(ratio de cuentas a 1-4 h), flujo/OI/funding para dirección a 15-60 min.
