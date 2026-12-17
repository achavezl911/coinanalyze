# Preregistro W4 · T46 · colas y barreras: stops y objetivos FIJOS frente a ESCALADOS por sigma

Escrito ANTES de simular ninguna operacion (hasta aqui solo se ha medido la replica del HAR de #33/#34a).
Nada de esto es una senal: las entradas son mecanicas y sin direccion. Es diseno; nada va a produccion.

## Datos
Velas de 1 min del perpetuo USDT de Binance (Binance Vision) de BTC, ETH y SOL y su funding. Sigma de M1: HAR sobre
ln RV diaria (r^2 de 5 min, dia/7 d/30 d, expansivo, reentreno mensual, minimo 365 dias), la de #33/#34a.

## Definiciones (cerradas)
- **Sigma al entrar:** `sigma(d,h) = raiz( exp(f_har(d) + s2(d)/2) * h/24 )`, con `f_har(d)` la prevision de ln RV del dia UTC
  `d` hecha con datos hasta `d-1` y `s2` la varianza residual del entrenamiento (correccion de Jensen). Vale para toda
  entrada del dia `d` (nunca usa informacion posterior a la entrada). Sin prevision ese dia: la entrada no existe.
- **Entradas (identicas para todos los esquemas):** ventanas SIN solape de horizonte h que empiezan en multiplos de h
  desde las 00:00Z; en cada una, un LARGO y un CORTO al precio de apertura del primer minuto. Ventana con algun minuto
  ausente: excluida (N efectivo). Horizonte principal 4 h; secundario 24 h.
- **Multiplicadores (se fijan ANTES de mirar ningun resultado, solo con sigmas de ajuste+seleccion):** son el control
  del dueno expresado en sigmas de BTC: `k_sl = 0,5 % / M` y `k_tp = 1,0 % / M`, con `M` = mediana de `sigma(d, 4 h)` de BTC
  en los dias con prevision hasta 2025-06-30. Los mismos `k` para todo activo y horizonte.
- **Esquemas:** ESCALADO: TP = `k_tp*sigma(d,h)`, SL = `k_sl*sigma(d,h)`. FIJO: TP = `k_tp*m(Y-1)`, SL = `k_sl*m(Y-1)`, donde
  `m(Y-1)` es la mediana de `sigma(d,h)` del activo en el ano natural anterior (>= 180 dias con prevision; si no, ese
  ano no entra en ningun esquema): un porcentaje constante dentro del ano, puesto solo con el pasado, que coincide con
  el escalado en el dia mediano. CONTROL (aparte, solo 4 h): +1 % / -0,5 % literal. Secundario ESCALADO+TAMANO: barreras
  escaladas con nominal `N0 * min(3, m(Y-1)/sigma(d,h))` (riesgo en USD constante en el stop).
- **Salida:** primer toque con velas de 1 min desde el minuto de entrada. Las dos barreras en la misma vela = SL (R5;
  se publica la otra cota, ambiguas = TP). El stop se ejecuta al precio del stop, o a la apertura de la vela si abre mas
  alla (hueco). El objetivo, a su precio. Sin toque: vencimiento al cierre del ultimo minuto.
- **Costes (R4):** comision 11 pb ida y vuelta (5,5 pb por lado, tomador; NO incluye diferencial ni deslizamiento);
  diferencial = 1 tick/precio por ida y vuelta, con el tick inferido cada mes de los precios; deslizamiento: 0 para
  200 USD y 1 tick mas para 1.000 USD (SUPUESTO, no medido: no hay libro historico); funding real pagado o cobrado
  por lado en los instantes de pago estrictamente dentro de la operacion; sin funding conocido, la operacion sale de las
  cifras netas (nunca vale 0). Estres: +2 pb. Tamano principal 1.000 USD; 200 USD aparte.
- **Medidas:** frecuencias TP/SL/vencimiento y ambiguas; esperanza bruta y neta CON vencimientos; perdida media del
  peor 5 % de las operaciones (ES5, en pb del nominal N0); excursion adversa y favorable de la ventana entera (P95 y
  P99, en pb y en sigmas, con la referencia del paseo gaussiano 1,96 y 2,58).
- **Muestras:** los anos evaluables empiezan en 2022 (2021 solo calibra el FIJO). Ajuste 2022-01..2023-12; seleccion
  2024-01..2025-06; SELLADO 2025-07-01..2026-12-15. T46 es hipotesis NUEVA: el sellado se mira UNA vez, al final, con
  todo congelado. Antes de eso solo ajuste+seleccion.
- **Remuestreo:** bootstrap pareado por bloques de mes natural comunes a activos y lados, 10.000 replicas, semilla 32052.

## Hipotesis (familia de Holm «T46», 6 pruebas; decide SOLO la principal)
- **P (principal, la del dueno): el ESCALADO reduce la perdida media del peor 5 % frente al FIJO sin empeorar la
  esperanza neta.** Estadisticos a 4 h, 1.000 USD, largos y cortos juntos: `D` = media entre activos de
  `ln(ES5_escalado / ES5_fijo)` y `dE` = media entre activos de `E_neta(escalado) - E_neta(fijo)` en pb.
  CONFIRMA si IC95(D) < 0 entero, todos los activos con `D_i < 0` y el limite inferior de IC95(dE) > -2 pb.
  REFUTA si IC95(D) > 0 entero con todos los activos `D_i > 0`, o si el limite superior de IC95(dE) < -2 pb.
  Si no: INCONCLUSO. p de `D` bilateral por remuestreo.
- S1 lo mismo a 24 h. S2 lo mismo con la forma 1 sigma / 2 sigma (SL 1, TP 2) a 4 h.
- S3 (tamano): ESCALADO+TAMANO frente a FIJO, mismos estadisticos y criterio.
- S4 (calibracion): la diferencia de P(SL primero) entre el tercil alto y el bajo de sigma (cortes del ano anterior) es
  menor en valor absoluto con ESCALADO que con FIJO: `|dif_fijo| - |dif_escalado| > 0` con IC95 que excluye 0.
- S5 (cola en unidades de riesgo): ES5 del resultado neto dividido por `sigma(d,h)`, escalado frente a fijo.

## Prediccion escrita antes de medir (para que conste si el dato la desmiente)
Con nominal fijo y stops que coinciden en el dia mediano, espero que P se REFUTE en su parte de cola: toda operacion
parada pierde lo mismo con el stop fijo, y con el escalado pierde mas justo cuando sigma es alta, asi que si mas del
5 % de las operaciones acaba en stop, el peor 5 % del escalado tiene que ser mayor en pb (desigualdad de Jensen). La
esperanza bruta sin senal es ~0 en los dos, y la neta ~ -costes. Lo que el escalado deberia dar es S4 (frecuencia de
stop estable entre regimenes) y S5 (cola estable en sigmas); S3 deberia igualar la cola del fijo salvo costes.
Si esto se cumple, la consecuencia para T46 es de DISENO: «escalar el stop» no reduce por si solo la cola en USD; la
reduce el tamano, y el escalado sirve para que las probabilidades de toque sean comparables entre regimenes.

## Lo que NO se hace
No se optimizan multiplicadores sobre resultados; no se anaden esquemas ni horizontes tras ver datos (lo que se anada
sera EXPLORATORIO). No se usa flujo, OI ni funding para decidir entradas (R6).
