# DISENO · qué se construiría para T49, T48 y T39

Árbol mirado: `1babdb4e`. Solo rutas, tablas y contratos de datos; las pantallas van al final (T37). Nada de esto llega a producción ni al bot antes de la puerta de 72 h.
Lo medido (`INFORME.md`) manda sobre el diseño: **ninguna pieza dice hacia dónde irá el precio**, así que ninguna suma puntos a una decisión ni manda avisos al teléfono.

## 1 · Lo que ya existe y se reutiliza

| Mapa o pieza | Lo que hay hoy | Lo que falta |
|---|---|---|
| Libro por precio y hora | `GET /api/libro/mapa` (`app/rutas/libro.py:79`, `app/libro_lectura.py:298`). Ya da `tramos_sin_dato` y su regla: «dentro de cubre, un nivel que no sale vale 0 conocido; fuera de cubre, FALTA DATO» | Lee solo `libro_foto` (`app/libro_lectura.py:162`), que guarda 3 días (`app/config.py:314`). `libro_minuto` (`sql/schema.sql:3815`, 400 días, `app/config.py:317`) se escribe cada minuto (`app/libro_minuto.py:19`) y **ninguna ruta la lee** |
| Volumen ejecutado | `GET /api/orderflow/footprint` y `/perfil` (`app/rutas/orderflow.py:25`, `:48`); celdas por minuto 30 días y por hora 400 (`app/config.py:295`, `:299`) | Nada: compra, venta y neto salen de la misma respuesta |
| Órdenes grandes | `GET /api/orderflow/grandes-capa` (`app/rutas/orderflow.py:234`), alineada celda a celda con el footprint | El umbral nuevo (D-1 de `BALLENA.md`) |
| Liquidaciones reales | `liquidations_realtime`, una a una, con precio de ejecución solo en Binance (`sql/schema.sql:440`), 400 días (`app/config.py:265`) | Una ruta por precio y hora. `/api/liquidations` (`app/rutas/series.py:1153`) solo da sumas por tiempo |
| Punto verde | Aviso ABS, solo registro (`app/bot/seguimiento.py:48-49`, `:341-348`) | Umbral Q, tabla de zonas y ruta |
| Lectura de un rango | `app/rango.py`: ventana que elige la persona, pruebas que votan y dicen «N/D» | El micro rango confirmado solo, como contexto |

## 2 · Tablas

**`ballena_zona`** (nueva). Una fila por zona pasiva, la escribe quien ya escribe `orderflow_minuto` (`sql/schema.sql:3397`).

| Columna | Qué es |
|---|---|
| `symbol`, `tipo` (perp, spot), `lado` (compra, venta), `abierta_ts` | clave; cierre de la primera ventana de 5 min |
| `conocida_ts` | cuándo se supo de verdad. Todo lector juzga con esta hora, nunca con `abierta_ts` |
| `bajo`, `alto` | la zona: extremos de la primera ventana; no se mueven |
| `usd`, `umbral_usd`, `ultima_ts` | lo absorbido (con lo que se le sumó en la hora siguiente), el Q vigente y su última suma |
| `repartido_usd` | puntos contrarios posteriores con la zona entera al otro lado |
| `venues`, `venues_mudas` | qué bolsas entraron y cuáles faltaron en la ventana |
| `estado` | `viva`, `mitad_repartida`, `sin_dato` |

Tamaño: unas 6 filas al día con las tres monedas y los dos mercados; menos de 5 kB al día. Q va en `orderflow_umbral` como un nivel más (D-2).

**`libro_reposicion`** (captura nueva, sección 4).

## 3 · Rutas y contratos

Reglas comunes, las de OF-1: ventana en UTC, `desde`/`hasta` en borde de vela, 422 que dice el tope, 503 si se agota el tiempo, números como texto decimal. Y tres más:
1. **Cuatro estados por celda, nunca un número suelto**: `valor`, `cero_medido`, `sin_dato` (con motivo y bolsa), `fuera_de_alcance` (solo libro).
2. `sin_dato` se manda como tramo (`tramos_sin_dato`), no como celdas a 0. Un hueco de una bolsa en una suma de varias deja la suma en `sin_dato`.
3. Toda respuesta lleva fuente, hora del último dato, bolsas que entraron y n.

| Ruta | Parámetros | Devuelve |
|---|---|---|
| `GET /api/libro/mapa` (se amplía) | los de hoy | igual, más `fuente`: `libro_foto` o `libro_minuto`, y el tope de la ventana según la fuente |
| `GET /api/liquidaciones/mapa` (nueva) | `symbol`, `desde`, `hasta`, `marco`, `paso` | por vela y nivel: `largos_usd`, `cortos_usd`, `n`; `precio_de`: `ejecucion` o `orden`; `tramos_sin_dato`; aviso fijo «solo Binance y Bybit» |
| `GET /api/ballena/zonas` (nueva) | `symbol`, `tipo`, `desde`, `hasta` | las filas de `ballena_zona`, `Q`, desde cuándo rige, días y bolsas que entraron, `bolsas_mudas` ahora, `texto` |
| `GET /api/rango/micro` (nueva) | `symbol` | `confirmado_ts`, `bajo`, `alto`, `posicion`, `ancho_pct`, `estado`; **sin etiqueta de compra o venta** |

Forma común para superponer mapas: el mismo `marco` y el mismo `paso` que el footprint. Escala de color: un solo tono de claro a oscuro para cantidades y dos tonos con gris en medio para el neto;
empieza en 0, se corta en el percentil 99 de lo que se ve (97 en el volumen ejecutado) y lo dice («5,8 M o más»). En círculos, el **área** es el tamaño. Muestras: `mapas/`.

## 4 · Qué empezar a guardar YA (lo que no se guarda se pierde)

| Id | Qué | Para qué | Tamaño al día |
|---|---|---|---|
| **CAP-1** | Por minuto, bolsa y moneda, con los dos lados en la misma fila, a menos de 10 pb del precio: monedas **añadidas** y **retiradas** del libro, número de cambios y segundos con libro válido. Sale de los cambios que `app/libro.py:360` y sus hermanas ya aplican en memoria; hoy se tiran | Única forma de ver reposición y cancelación. Con la cinta: retirado menos ejecutado = cancelado | 38.880 filas; de 6,0 a 7,3 MB con índice (contado sobre el 14-dic), de 2,4 a 2,9 GB a 400 días; con una fila por lado sería el doble |
| **CAP-2** | La bolsa que calla, minuto a minuto, junto a la suma (`venues_mudas`) | Que una bolsa muda no parezca una ballena que se va | despreciable |

Las **paredes lejanas que se quitan** no necesitan captura nueva: ya se ven con `libro_minuto`, minuto a minuto, donde el libro llega (unos 80 niveles de 10 USD en BTC spot). El 20 de diciembre
cinco compras en espera de unos 7 M se fueron de Binance spot sin que el precio llegara a ellas (lo más cerca, a unos 270 USD de media en un minuto) (`E_ESCALERA_CASO.tsv`). CAP-1 es para lo que pasa pegado al precio,
donde en un minuto se ejecuta, se quita y se repone, y una foto no distingue las tres cosas.

No hace falta capturar más: el libro por minuto (unos 9 MB comprimidos al día), el flujo y las liquidaciones ya se guardan. El libro de futuros de OKX llega a unos 10 pb y el de Binance a unos 27:
fuera de ahí el mapa dirá `fuera_de_alcance`. Ampliar ese alcance es otra captura y no se pide: ninguna medida lo justifica.

## 5 · Textos, con su palabra de duda

Los números son ejemplos del día de muestra. Sin «institucional», sin «la ballena salió».

- **Zona nueva:** «Compra pasiva grande, estimada · BTC futuros. Vendieron 46 M USD netos a mercado en 5 minutos y el precio no bajó (46.515 a 46.707). No sabemos si es una sola mano.»
- **Al abrirla:** «Medido: estas zonas aguantan igual que una puesta al azar (62 % contra 61 %, 2020 a 2023). Lo que sí suele venir después es más movimiento, en cualquier sentido.»
- **Mitad repartida:** «Más arriba ya se vendió de forma parecida más de la mitad de lo que se compró aquí. Puede ser otra mano: los datos son anónimos.»
- **Pared retirada:** «Había compras en espera por 35 M USD entre 45.800 y 45.980 en Binance. Ya no están y el precio no llegó: ahí no se compró nada.» Si el precio se alejó y el libro guardado
  ya no alcanza ese nivel, no se dice que se quitó: «el libro no llega a ese precio».
- **Bolsa muda:** «Falta Binance desde las 13:02. La cifra está incompleta: que no se vea no quiere decir que se haya ido.»
- **Hueco en un mapa:** «sin dato» sobre el rayado; al tocarlo, la bolsa y las horas que faltan.
- **Zona cargada:** «Aquí se negoció mucho en los últimos 7 días. Medido: aguanta igual que un nivel cualquiera.»
- **Micro rango:** «El precio lleva 24 h entre 46.570 y 48.209 y ha ido y vuelto. No sabemos por dónde saldrá; cerca de un borde sale más por ese borde (unas 7 de cada 10 veces).»

## 6 · Coste de calcularlo en vivo

| Cálculo | Cada | Filas que lee | A qué hora se sabe |
|---|---|---|---|
| Q y U | día | 7 días × 1.440 min × bolsas: 50.000 filas como mucho por moneda y mercado (Q); el histograma ya sumado (U) | 01:15Z a más tardar, y rige desde que se publica |
| ¿Hay punto? | 5 min | 5 min × 9 bolsas × 3 monedas = 135 filas y 6 velas | cierre de la ventana + unos 90 s, que es cuando un minuto se da por escuchado (`app/orderflow_lectura.py:601`) |
| Inventario | con cada punto | las zonas de 7 días: unas 50 filas | igual |
| Mapa de liquidaciones | petición | un día: unas 3.800 filas de BTC | hasta el último evento recibido |
| Micro rango | hora | 1.440 velas por moneda | la hora en punto + el cierre de la vela |

**Servir cada mapa**, un día de BTC (contado en la muestra de producción del 14 de diciembre; `C_TAMANOS.tsv`). La respuesta es la de los prototipos, comprimida:

| Mapa | Tabla | Se guarda | Filas de un día de BTC | Tabla entera, MB al día | Respuesta |
|---|---|---|---|---|---|
| Órdenes en espera, reciente | `libro_foto` | 3 días | 155.000 fotos | 109 | 36 kB |
| Órdenes en espera, histórico | `libro_minuto` | 400 días | 13.000 fotos | 9 | 36 kB |
| Volumen ejecutado, por minuto | `orderflow_celda` | 30 días | 545.000 | 21 | 5 kB |
| Volumen ejecutado, por hora | `orderflow_celda_hora` | 400 días | 73.000 | 3,3 | 5 kB |
| Liquidaciones reales | `liquidations_realtime` | 400 días | 3.800 | 0,2 | 2 kB |
| Órdenes grandes | `orderflow_orden` | 400 días | 10.700 | 1,0 | 3 kB |
| Inventario estimado | `ballena_zona` (nueva), sale de `orderflow_minuto` | 400 días | unas 2 (12.900 en origen) | menos de 0,01 | menos de 1 kB |

Los MB son de fichero comprimido, no de disco en la base: `libro_minuto` es la cuenta de 9 bolsas × 3 monedas × 1.440 minutos con el peso medio de una foto. El caro es el volumen por minuto: para un
día entero se pide por hora, como ya hace el footprint. No necesita proceso nuevo: cabe en el recolector de order flow y en la vuelta horaria que ya corre. Son filas contadas, no tiempos de producción.

## 7 · Plan de PR (los D-1 a D-5 de `BALLENA.md` van primero)

| PR | Talla | Qué | Hecho cuando |
|---|---|---|---|
| CAP-1 | M | `libro_reposicion` y su escritura junto al minuto del libro | 24 h seguidas con ≥ 95 % de los minutos en las 9 bolsas; con un libro de juguete, añadido − retirado = profundidad final − inicial, exacto; el colector no usa más de un 5 % extra de CPU |
| T49-1 | M | `ballena_zona`: detector y estado, tras D-1 y D-2 | Con los mismos 7 días, las zonas son las de `scripts/puntos.py`; al cortar los datos en 20 instantes, nada anterior cambia; una bolsa muda deja `sin_dato`, no `mitad_repartida` |
| T49-2 | S | `GET /api/ballena/zonas` con sus textos; ABS del bot lee Q y sigue solo en registro | Ningún texto afirma una salida; la prueba calla una bolsa y la respuesta la nombra |
| T48-1 | S | `/api/libro/mapa` lee `libro_minuto` más atrás de 3 días | Un día de hace 10 días responde en < 2 s; el hueco del 19 de diciembre sale como tramo |
| T48-1b | S | `paredes_retiradas` en `/api/libro/mapa`: niveles de al menos U que estaban y ya no, con el precio más cercano al que llegó | El caso del 20 de diciembre sale con sus cinco peldaños y sus horas; un nivel que solo quedó fuera de alcance no sale como retirado |
| T48-2 | M | `GET /api/liquidaciones/mapa` | La suma de las celdas es la suma de los eventos, al centavo; un silencio del canal sale en `tramos_sin_dato` |
| T48-3 | S | Contrato común de los cuatro estados y su prueba en las cinco rutas | Quitar 1, 5, 30 y 120 min al azar: ni una celda del hueco vuelve con 0 |
| T39-1 | S | `GET /api/rango/micro`, solo descripción | Coincide con `scripts/rango.py` en 30 días; la respuesta no lleva ningún campo de dirección |

Orden: CAP-1 cuanto antes (cada día sin ella se pierde); D-1 y D-2; T48-1, T48-1b, T48-2 y T48-3; T49-1 y T49-2; T39-1 al final. **No se haría**: avisos al teléfono de punto verde, caducidad de zonas,
etiqueta de acumulación en el rango, ni «la misma ballena» por tamaño de orden, cadencia, grupos de 1 ms o bolsa. Lo medido no lo sostiene.

## 8 · Cuándo se retira una frase

`scripts/confirma.py futuro` dice en su fecha si «después suele haber más movimiento» sigue siendo cierto con datos nuevos. Si no, se quita del texto de la zona. No se prueba otro umbral.
