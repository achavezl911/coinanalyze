# Registro R · Replica y robustez (sesion de continuacion)

Escrito despues de leer los resultados de la sesion anterior y ANTES de calcular nada de lo que sigue. Por eso todo es EXPLORATORIO: ninguna
de estas cuentas puede subir una clase. Solo pueden confirmar la cifra publicada o bajarla y ponerle un aviso en el informe.

## R0 · Replica con otro codigo y otra fuente (scripts/verifica.py, no importa nada del estudio)
Precio, volumen y flujo de Binance salen de las velas hechas con la cinta (derivados/v2), no de las velas publicas que usa la rejilla. Calendario de la Fed escrito
a mano. Se repite en ajuste + seleccion: rejilla minuto a minuto; barras de 1 s sumadas a 1 min contra la rejilla; A1 (CPI, NFP y Fed en BTC, 0-15 y
0-60 min); movimiento mediano a 60 min; stop tocado en CPI; rupturas y trampas; C1 BTC-ETH; T56-Q1 (completa y espejo); T56-Q4; T56-Q5; B1 volumen por hora
en BTC; C4a, C4b y C4c. «Coincide» = la diferencia no pasa de un cuarto de la mitad del ancho del IC publicado (o del 2 % donde no hay IC).
T56-Q4 y Q5 usan otro emparejado (el mas parecido, con reemplazo): ahi se exige caer dentro del IC publicado.

## R1 · 10.000 replicas en todas partes
El encargo fija 10.000 y ocho sitios usaban 2.000 o 4.000. Se suben todos. Cambian solo limites de intervalos secundarios.

## R2 · Trampas con el nivel a la misma distancia (T54-Q5)
El control publicado son horas sin evento con SU maximo y minimo de 24 h, que pueden estar mas lejos o mas cerca. Aqui, en cada fecha de control se plantan dos
niveles a la misma distancia (en sigmas de 60 min) a la que estaban los del evento. Se compara tasa de trampas y frecuencia de rupturas.

## R3 · Correlacion en rafaga con la misma franja horaria (T56-Q4)
La pareja se busca ademas dentro de la misma franja de 4 h UTC. Y se mide si la rafaga y su pareja quedan de verdad con la misma varianza de BTC.

## R4 · Dolar y Nasdaq (T34b)
(a) Diferencia de BTC entre dias con Nasdaq bajando y dolar bajando, y dias con Nasdaq bajando y dolar subiendo, con su IC; y lo mismo con el Nasdaq subiendo.
(b) El dolar publicado se da por conocido un dia mas tarde (miercoles 00:00 UTC), por las semanas con lunes festivo: C4g y C4h.
(c) Correlacion rodante de 60 dias de mercado de BTC con Nasdaq, S&P, VIX, dolar y ETH/BTC: minimo, mediana, maximo y parte de las ventanas con el signo contrario.

## R5 · Un solo voto por fecha de control (T54-Q2 y Q5)
Una fecha de control puede servir a varios eventos vecinos y se contaba una vez por evento. Se repite contando cada fecha una vez.
