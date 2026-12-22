# Preregistro Q54 · Preguntas del banco T54-Q1..Q5 (familia Holm propia, m = 5)

Reglas comunes en A-eventos.md. Un contraste principal por pregunta, en BTC y en ajuste; seleccion confirma el signo; ETH y SOL se
publican como replica, sin entrar en Holm. Estado del mercado (calma, medio, movido) = tercil de la volatilidad de las 24 h que acaban en
t - 60 min contra los 180 dias anteriores (minimo 90). OI siempre en contratos (Binance; ETH y SOL desde 2021-12).

## T54-Q1 · quien lo mueve
Eventos: CPI y Fed. Ventana [0,60) min. Flujo neto agresor de Binance perpetuo y de Binance spot (compra - venta, USD), con el signo del
movimiento de la ventana y dividido por la desviacion tipica del flujo neto de 60 min de ese mercado en los 30 dias anteriores. «Manda
futuros» = el cociente del perpetuo es mayor que el del spot. Principal: fraccion «manda futuros» en evento menos en control (mismo dia
y hora sin evento). Secundarios: contra fin de semana (misma hora de Nueva York, sabado y domingo, +-8 semanas); parte del volumen que es
perpetuo; cambio de la prima perpetuo - spot en el sentido del movimiento (pb).

## T54-Q2 · cerrar antes o aguantar
Evento: CPI. Rejilla: largos y cortos abiertos en t - 24, -18, -12 y -6 h. Barreras simetricas a +-1 sigma diaria (raiz de la media de la
varianza diaria de los 7 dias anteriores a la entrada), logaritmicas; plazo t + 24 h. Solo cuentan las vivas en t - 60 min. A = cerrar en
t - 60 min; B = aguantar hasta barrera o plazo. Las dos pagan una salida: el coste no cambia la diferencia (el funding del tramo se resta en B).
delta = resultado B - resultado A, en sigmas y en pb. Barrera y stop en el mismo minuto = stop. Principal: perdida media del peor 5 % de
delta en CPI menos en control. Secundarios: media de delta; P(stop entre t - 60 y t + 60 min) en CPI y en control.

## T54-Q3 · largos que salen en eventos con mercado tranquilo
Eventos: CPI, NFP y Fed. y = caida del OI en contratos (%, 0 si sube) entre t y t + 60 min cuando el precio baja en esa ventana. D = y(evento) -
media de y en sus controles que tambien bajan. Principal: D en calma menos D en movido. La caida de OI es un INDICIO de largos que se
cierran, no liquidacion observada. Liquidaciones reales (agregadas desde 2026-08-18 y propias desde 2026-11-09): solo descriptivo.

## T54-Q4 · rango previo: acumulacion o espera
Eventos: CPI, NFP y Fed. Rango = [t - 12 h, t - 5 min). Pareja: las 5 ventanas mas parecidas en ancho (ln de ancho / sigma) entre las del mismo
dia y hora de Nueva York sin evento dentro de +-26 semanas. Se compara: cambio % del OI, flujo neto spot / volumen spot, flujo neto
perpetuo / volumen, volumen contra la media de 30 dias. Principal: cambio % del OI en evento menos en pareja. «Acumulacion» exigiria
A LA VEZ mas OI y mas compra neta spot que en las parejas (IC > 0 los dos). Si no, «solo espera». No se mide si el flujo previo acierta la
direccion: excluido (R8), ya medido que no paga.

## T54-Q5 · rupturas trampa
Eventos: CPI, NFP y Fed. Nivel = maximo y minimo de [t - 24 h, t), conocidos en t. Ruptura = primer cierre de 1 min fuera del nivel en
[t, t + 60). Trampa = 240 min despues del cierre de ruptura el precio esta otra vez dentro. Principal: tasa de trampas en eventos menos en las
mismas horas sin evento (control). Rasgos de las trampas (EXPLORATORIO): cambio de OI, volumen, estado del mercado, quien manda, cuanto salio
fuera, minuto de la ruptura. El aviso «rompio» existe al cierre del minuto; el de «fue trampa», 240 min despues.
