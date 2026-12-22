# Preregistro C · Correlacion y adelanto entre activos (T56) con lo externo diario (T34b)

Escrito antes de calcular ningun resultado. Reglas comunes (muestras, purga, bloques, Holm, clases, coste) en A-eventos.md.

## C1 · ¿La correlacion reciente sirve para la proxima semana? (familia Holm C1, m = 3)
Correlacion diaria (dia UTC) de rendimientos de 5 min, transformada de Fisher z, pares BTC-ETH, BTC-SOL y ETH-SOL. Principal: error absoluto
medio de predecir la z media de los 7 dias siguientes con la media de los 30 dias anteriores MENOS el error de predecirla con la media
de toda la historia anterior (minimo 90 dias). Origen: un dia de cada 7. Negativo = la rodante de 30 dias aporta. Descriptivo: nivel por ano,
con IC; beta contra BTC; correlacion de ETH/BTC con BTC (1 dia); por tercil de volatilidad y por dia de la semana.

## C2 · Adelanto (familia Holm C2, 3 pares x 5 escalas = 15)
A = corr(x en t, y en t + 1) - corr(y en t, x en t + 1), calculada cada dia y promediada por dias (cada dia pesa igual); x = el que se supone
que va delante (BTC en BTC-ETH y BTC-SOL; ETH en ETH-SOL). Escalas: 1 s (solo en 12 meses fijados: marzo y septiembre de 2021, 2022 y 2023 en
ajuste; 2024-03, 2024-09 y 2025-03 en seleccion; 2025-09, 2026-03 y 2026-09 en el tramo usado), 1, 5, 15 y 60 min (toda la rejilla; a 60 min, correlacion por
mes en vez de por dia). Un segundo sin operaciones conserva el ultimo precio (rendimiento 0 real: no hubo cambio) solo a esta escala.
Control barajado: el mismo calculo emparejando cada dia de x con otro dia de y del mismo mes (100 barajas); su media tiene que ser 0.
Clase maxima: DESCRIPTOR. Un adelanto menor que lo que tarda una orden (1 s de decision y red, supuesto) es descriptor por definicion.

## C3 · ¿Se puede cobrar el adelanto? (familia Holm C3, m = 8; puede dar CANDIDATA)
Aviso: |rendimiento de 1 min de BTC| >= 4 sigma (sigma de 1 min de las 24 h anteriores) y ETH (o SOL) ha hecho menos de la mitad de beta x ese
movimiento (beta de 7 dias, 5 min). Separacion minima 30 min. Se entra en el cierre conocido al avisar, en el sentido de BTC, y se sale a 1, 5, 15 y
60 min. 2 activos x 4 salidas. Neto = bruto - 12,5 pb. Control: la misma regla con el movimiento propio de ETH o SOL sin movimiento de BTC.
En los 12 meses de segundos se repite con retraso de 1, 5 y 30 s (descriptivo).

## C4 · Dolar, Nasdaq y BTC (T34b; familia Holm C4, m = 7)
Serie: external_macro_observation.psv, 2024-10-14 en adelante, ~545 dias de mercado. Valores tal como se leen el 2026-12-22 (la fuente puede
haberlos corregido). No hay ajuste largo: todo es una sola muestra, se parte en 4 tramos seguidos de igual numero de dias y se publica el
signo en cada uno; bloques de 20 dias de mercado para el IC. Potencia: con n = 545 y 80 % se detecta |corr| >= 0,12; con ~130
dias por celda de la tabla 2 x 2 y desviacion tipica diaria s, una diferencia de medias de 0,35 s frente al resto.
Cuando se conoce cada dato: cierre de Nasdaq, S&P y VIX del dia d, a las 00:00 UTC de d + 1. Dolar amplio (tipos de mediodia de Nueva York; publicacion
semanal, los lunes por la tarde con la semana anterior): el valor del dia d se da por conocido el MARTES 00:00 UTC de la semana siguiente.
Rendimiento de BTC del mismo dia: de cierre a cierre de la bolsa (16:00 de Nueva York) para Nasdaq; de mediodia a mediodia para el dolar.
- C4a corr(BTC, Nasdaq) mismo dia. C4b corr(BTC, dolar) mismo dia.
- C4c hipotesis del dueno: media de BTC (cierre a cierre) en dias con Nasdaq Y dolar bajando, menos media del resto. Se publica la tabla 2 x 2.
- C4d y C4e: coeficientes de Nasdaq y de dolar juntos en una regresion (rendimientos tipificados) del mismo dia; el contraste es sobre el del dolar.
- C4f prediccion: BTC en las 24 h desde las 00:00 UTC de d + 1 contra el Nasdaq de d.
- C4g prediccion: BTC en los 7 dias desde el martes de publicacion contra el cambio semanal del dolar ya publicado (~110 semanas).
- C4h prediccion conjunta: BTC en las 24 h siguientes al dia con Nasdaq bajando y dolar bajando en la ultima semana publicada, menos el resto.
  (C4d y C4e cuentan como un contraste.) Descriptivo: S&P, VIX, 2 anos, 10 anos real, moneda estable. Control: bloques de 20 dias barajados.
Contemporaneo = DESCRIPTOR como mucho. Prediccion: CANDIDATA solo con neto > 0 tras coste; con esta muestra lo maximo es «posible, sin calibrar».
