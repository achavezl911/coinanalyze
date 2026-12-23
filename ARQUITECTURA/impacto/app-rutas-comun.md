# Impacto · `app/rutas/comun.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

13 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`validate_symbol`](#validate-symbol) | 26 | 71 | **0** | 0 | **71** |
| [`rechaza_parametros_desconocidos`](#rechaza-parametros-desconocidos) | 150 | 37 | **0** | 0 | **37** |
| [`_utc_iso`](#-utc-iso) | 143 | 35 | **0** | 0 | **35** |
| [`records`](#records) | 35 | 22 | **0** | 14 ↑ | **22** |
| [`_orderflow`](#-orderflow) | 167 | 22 | **0** | 0 | **22** |
| [`ventana_por_defecto`](#ventana-por-defecto) | 184 | 13 | **0** | 0 | **13** |
| [`mask_gapped_series_rows`](#mask-gapped-series-rows) | 39 | 4 | **0** | 0 | **4** |
| [`ventana_pedida`](#ventana-pedida) | 358 | 4 | **0** | 0 | **4** |
| [`daily_data`](#daily-data) | 221 | 3 | **0** | 0 | **3** |
| [`declara_ventana`](#declara-ventana) | 401 | 3 | **0** | 0 | **3** |
| [`fin_servido`](#fin-servido) | 391 | 3 | **0** | 0 | **3** |
| [`latest_snapshot`](#latest-snapshot) | 194 | 3 | **0** | 0 | **3** |
| [`scalp_persistence`](#scalp-persistence) | 475 | 2 | **0** | 0 | **2** |

## validate_symbol

`app/rutas/comun.py:26` · clave completa `app.rutas.comun.validate_symbol`

**Radio exacto: 71 rutas** de 108 · **cota superior: 71** (igual al exacto)

### Por llamada — 71 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/ai/context`](../rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](../rutas/api-ai-context-bundle.md)
- [`/api/ai/context/liq-burst`](../rutas/api-ai-context-liq-burst.md)
- [`/api/baselines`](../rutas/api-baselines.md)
- [`/api/colas`](../rutas/api-colas.md)
- [`/api/context-metadata`](../rutas/api-context-metadata.md)
- [`/api/cross-asset`](../rutas/api-cross-asset.md)
- [`/api/cvd`](../rutas/api-cvd.md)
- [`/api/cvd-matrix`](../rutas/api-cvd-matrix.md)
- [`/api/cvd/divergence`](../rutas/api-cvd-divergence.md)
- [`/api/cvd/spot`](../rutas/api-cvd-spot.md)
- [`/api/daily`](../rutas/api-daily.md)
- [`/api/dashboard/state`](../rutas/api-dashboard-state.md)
- [`/api/data-confidence`](../rutas/api-data-confidence.md)
- [`/api/delta-profile`](../rutas/api-delta-profile.md)
- [`/api/desk/state`](../rutas/api-desk-state.md)
- [`/api/divergences`](../rutas/api-divergences.md)
- [`/api/entradas`](../rutas/api-entradas.md)
- [`/api/estructura/cerrada`](../rutas/api-estructura-cerrada.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/external-macro`](../rutas/api-external-macro.md)
- [`/api/flow/spot-vs-perp`](../rutas/api-flow-spot-vs-perp.md)
- [`/api/funding-context`](../rutas/api-funding-context.md)
- [`/api/hypothesis`](../rutas/api-hypothesis.md)
- [`/api/level/breakout`](../rutas/api-level-breakout.md)
- [`/api/liquidation-map`](../rutas/api-liquidation-map.md)
- [`/api/liquidations`](../rutas/api-liquidations.md)
- [`/api/macro-context`](../rutas/api-macro-context.md)
- [`/api/market-impact`](../rutas/api-market-impact.md)
- [`/api/market-memory`](../rutas/api-market-memory.md)
- [`/api/mesa/decide`](../rutas/api-mesa-decide.md)
- [`/api/mesa/entradas`](../rutas/api-mesa-entradas.md)
- [`/api/ohlcv`](../rutas/api-ohlcv.md)
- [`/api/oi`](../rutas/api-oi.md)
- [`/api/oi-context`](../rutas/api-oi-context.md)
- [`/api/passive-flow`](../rutas/api-passive-flow.md)
- [`/api/positioning`](../rutas/api-positioning.md)
- [`/api/price-barriers`](../rutas/api-price-barriers.md)
- [`/api/profile`](../rutas/api-profile.md)
- [`/api/quality/feeds`](../rutas/api-quality-feeds.md)
- [`/api/range/validate`](../rutas/api-range-validate.md)
- [`/api/rango/estructura`](../rutas/api-rango-estructura.md)
- [`/api/reference-levels`](../rutas/api-reference-levels.md)
- [`/api/scalp/absorption`](../rutas/api-scalp-absorption.md)
- [`/api/scalp/alerts`](../rutas/api-scalp-alerts.md)
- [`/api/scalp/basis`](../rutas/api-scalp-basis.md)
- [`/api/scalp/delta-matrix`](../rutas/api-scalp-delta-matrix.md)
- [`/api/scalp/execution-cost`](../rutas/api-scalp-execution-cost.md)
- [`/api/scalp/liquidation-levels`](../rutas/api-scalp-liquidation-levels.md)
- [`/api/scalp/liquidations`](../rutas/api-scalp-liquidations.md)
- [`/api/scalp/orderbook`](../rutas/api-scalp-orderbook.md)
- [`/api/scalp/signals`](../rutas/api-scalp-signals.md)
- [`/api/scalp/summary`](../rutas/api-scalp-summary.md)
- [`/api/setup`](../rutas/api-setup.md)
- [`/api/signals/execution`](../rutas/api-signals-execution.md)
- [`/api/signals/ledger`](../rutas/api-signals-ledger.md)
- [`/api/signals/outcomes`](../rutas/api-signals-outcomes.md)
- [`/api/signals/replay`](../rutas/api-signals-replay.md)
- [`/api/signals/visibility`](../rutas/api-signals-visibility.md)
- [`/api/snapshot`](../rutas/api-snapshot.md)
- [`/api/structure`](../rutas/api-structure.md)
- [`/api/structure-detail`](../rutas/api-structure-detail.md)
- [`/api/swing-score`](../rutas/api-swing-score.md)
- [`/api/trend-matrix`](../rutas/api-trend-matrix.md)
- [`/api/verdicts`](../rutas/api-verdicts.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)
- [`/api/volatility`](../rutas/api-volatility.md)
- [`/api/volume-profile`](../rutas/api-volume-profile.md)
- [`/api/whale/delta`](../rutas/api-whale-delta.md)
- [`/api/wyckoff`](../rutas/api-wyckoff.md)
- [`/api/zone/analysis`](../rutas/api-zone-analysis.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 71 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## rechaza_parametros_desconocidos

`app/rutas/comun.py:150` · clave completa `app.rutas.comun.rechaza_parametros_desconocidos`

**Radio exacto: 37 rutas** de 108 · **cota superior: 37** (igual al exacto)

### Por llamada — 37 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/carry/matriz`](../rutas/api-carry-matriz.md)
- [`/api/colas`](../rutas/api-colas.md)
- [`/api/entradas`](../rutas/api-entradas.md)
- [`/api/estructura/cerrada`](../rutas/api-estructura-cerrada.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/flujo/neto`](../rutas/api-flujo-neto.md)
- [`/api/libro/cobertura`](../rutas/api-libro-cobertura.md)
- [`/api/libro/fotos`](../rutas/api-libro-fotos.md)
- [`/api/libro/honda`](../rutas/api-libro-honda.md)
- [`/api/libro/mapa`](../rutas/api-libro-mapa.md)
- [`/api/libro/referencia`](../rutas/api-libro-referencia.md)
- [`/api/libro/ultimo`](../rutas/api-libro-ultimo.md)
- [`/api/mesa/entradas`](../rutas/api-mesa-entradas.md)
- [`/api/orderflow/cinta`](../rutas/api-orderflow-cinta.md)
- [`/api/orderflow/cobertura`](../rutas/api-orderflow-cobertura.md)
- [`/api/orderflow/footprint`](../rutas/api-orderflow-footprint.md)
- [`/api/orderflow/grandes`](../rutas/api-orderflow-grandes.md)
- [`/api/orderflow/grandes-ahora`](../rutas/api-orderflow-grandes-ahora.md)
- [`/api/orderflow/grandes-capa`](../rutas/api-orderflow-grandes-capa.md)
- [`/api/orderflow/grandes-spot`](../rutas/api-orderflow-grandes-spot.md)
- [`/api/orderflow/grandes-zona`](../rutas/api-orderflow-grandes-zona.md)
- [`/api/orderflow/indicadores`](../rutas/api-orderflow-indicadores.md)
- [`/api/orderflow/ordenes`](../rutas/api-orderflow-ordenes.md)
- [`/api/orderflow/perfil`](../rutas/api-orderflow-perfil.md)
- [`/api/orderflow/referencia`](../rutas/api-orderflow-referencia.md)
- [`/api/orderflow/sesiones`](../rutas/api-orderflow-sesiones.md)
- [`/api/orderflow/tamanos`](../rutas/api-orderflow-tamanos.md)
- [`/api/orderflow/tpo`](../rutas/api-orderflow-tpo.md)
- [`/api/orderflow/vwap`](../rutas/api-orderflow-vwap.md)
- [`/api/posicion`](../rutas/api-posicion.md)
- [`/api/rango/estructura`](../rutas/api-rango-estructura.md)
- [`/api/signals/execution`](../rutas/api-signals-execution.md)
- [`/api/signals/ledger`](../rutas/api-signals-ledger.md)
- [`/api/signals/outcomes`](../rutas/api-signals-outcomes.md)
- [`/api/signals/replay`](../rutas/api-signals-replay.md)
- [`/api/signals/visibility`](../rutas/api-signals-visibility.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 38 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _utc_iso

`app/rutas/comun.py:143` · clave completa `app.rutas.comun._utc_iso`

**Radio exacto: 35 rutas** de 108 · **cota superior: 35** (igual al exacto)

### Por llamada — 35 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/flujo/neto`](../rutas/api-flujo-neto.md)
- [`/api/level/breakout`](../rutas/api-level-breakout.md)
- [`/api/libro/cobertura`](../rutas/api-libro-cobertura.md)
- [`/api/libro/fotos`](../rutas/api-libro-fotos.md)
- [`/api/libro/honda`](../rutas/api-libro-honda.md)
- [`/api/libro/mapa`](../rutas/api-libro-mapa.md)
- [`/api/libro/referencia`](../rutas/api-libro-referencia.md)
- [`/api/libro/ultimo`](../rutas/api-libro-ultimo.md)
- [`/api/orderflow/cinta`](../rutas/api-orderflow-cinta.md)
- [`/api/orderflow/cobertura`](../rutas/api-orderflow-cobertura.md)
- [`/api/orderflow/footprint`](../rutas/api-orderflow-footprint.md)
- [`/api/orderflow/grandes`](../rutas/api-orderflow-grandes.md)
- [`/api/orderflow/grandes-ahora`](../rutas/api-orderflow-grandes-ahora.md)
- [`/api/orderflow/grandes-capa`](../rutas/api-orderflow-grandes-capa.md)
- [`/api/orderflow/grandes-spot`](../rutas/api-orderflow-grandes-spot.md)
- [`/api/orderflow/grandes-zona`](../rutas/api-orderflow-grandes-zona.md)
- [`/api/orderflow/indicadores`](../rutas/api-orderflow-indicadores.md)
- [`/api/orderflow/ordenes`](../rutas/api-orderflow-ordenes.md)
- [`/api/orderflow/perfil`](../rutas/api-orderflow-perfil.md)
- [`/api/orderflow/referencia`](../rutas/api-orderflow-referencia.md)
- [`/api/orderflow/sesiones`](../rutas/api-orderflow-sesiones.md)
- [`/api/orderflow/tamanos`](../rutas/api-orderflow-tamanos.md)
- [`/api/orderflow/tpo`](../rutas/api-orderflow-tpo.md)
- [`/api/orderflow/vwap`](../rutas/api-orderflow-vwap.md)
- [`/api/range/validate`](../rutas/api-range-validate.md)
- [`/api/scalp/signals`](../rutas/api-scalp-signals.md)
- [`/api/signals/execution`](../rutas/api-signals-execution.md)
- [`/api/signals/ledger`](../rutas/api-signals-ledger.md)
- [`/api/signals/outcomes`](../rutas/api-signals-outcomes.md)
- [`/api/signals/replay`](../rutas/api-signals-replay.md)
- [`/api/signals/visibility`](../rutas/api-signals-visibility.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)
- [`/api/zone/analysis`](../rutas/api-zone-analysis.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 40 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## records

`app/rutas/comun.py:35` · clave completa `app.rutas.comun.records`

**Radio exacto: 22 rutas** de 108 · **cota superior: 29** (mas ancha)

### Por llamada — 22 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/cvd`](../rutas/api-cvd.md)
- [`/api/cvd/divergence`](../rutas/api-cvd-divergence.md)
- [`/api/cvd/spot`](../rutas/api-cvd-spot.md)
- [`/api/daily`](../rutas/api-daily.md)
- [`/api/dashboard/state`](../rutas/api-dashboard-state.md)
- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/liquidations`](../rutas/api-liquidations.md)
- [`/api/ohlcv`](../rutas/api-ohlcv.md)
- [`/api/oi`](../rutas/api-oi.md)
- [`/api/scalp/liquidation-levels`](../rutas/api-scalp-liquidation-levels.md)
- [`/api/scalp/orderbook`](../rutas/api-scalp-orderbook.md)
- [`/api/scalp/signals`](../rutas/api-scalp-signals.md)
- [`/api/setup`](../rutas/api-setup.md)
- [`/api/signals/execution`](../rutas/api-signals-execution.md)
- [`/api/signals/ledger`](../rutas/api-signals-ledger.md)
- [`/api/signals/outcomes`](../rutas/api-signals-outcomes.md)
- [`/api/signals/replay`](../rutas/api-signals-replay.md)
- [`/api/signals/visibility`](../rutas/api-signals-visibility.md)
- [`/api/snapshot`](../rutas/api-snapshot.md)
- [`/api/stream`](../rutas/api-stream.md)
- [`/api/verdicts`](../rutas/api-verdicts.md)
- [`/api/whale/delta`](../rutas/api-whale-delta.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 14 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (14 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `pipeline_heartbeat` — la escribe `app.db.heartbeat`

Y esas tablas las leen:

- [`/api/ai/context`](../rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](../rutas/api-ai-context-bundle.md)
- [`/api/cvd`](../rutas/api-cvd.md)
- [`/api/cvd/spot`](../rutas/api-cvd-spot.md)
- [`/api/data-confidence`](../rutas/api-data-confidence.md)
- [`/api/desk/state`](../rutas/api-desk-state.md)
- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/liquidations`](../rutas/api-liquidations.md)
- [`/api/mesa/decide`](../rutas/api-mesa-decide.md)
- [`/api/ohlcv`](../rutas/api-ohlcv.md)
- [`/api/oi`](../rutas/api-oi.md)
- [`/api/quality/feeds`](../rutas/api-quality-feeds.md)
- [`/api/whale/delta`](../rutas/api-whale-delta.md)
- [`/metrics`](../rutas/metrics.md)

**7 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/ai/context`](../rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](../rutas/api-ai-context-bundle.md)
- [`/api/data-confidence`](../rutas/api-data-confidence.md)
- [`/api/desk/state`](../rutas/api-desk-state.md)
- [`/api/mesa/decide`](../rutas/api-mesa-decide.md)
- [`/api/quality/feeds`](../rutas/api-quality-feeds.md)
- [`/metrics`](../rutas/metrics.md)

<sub>k=0 es exacto. La cota k<=2 sube por 24 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _orderflow

`app/rutas/comun.py:167` · clave completa `app.rutas.comun._orderflow`

**Radio exacto: 22 rutas** de 108 · **cota superior: 22** (igual al exacto)

### Por llamada — 22 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/flujo/neto`](../rutas/api-flujo-neto.md)
- [`/api/libro/cobertura`](../rutas/api-libro-cobertura.md)
- [`/api/libro/fotos`](../rutas/api-libro-fotos.md)
- [`/api/libro/honda`](../rutas/api-libro-honda.md)
- [`/api/libro/mapa`](../rutas/api-libro-mapa.md)
- [`/api/libro/referencia`](../rutas/api-libro-referencia.md)
- [`/api/orderflow/cinta`](../rutas/api-orderflow-cinta.md)
- [`/api/orderflow/cobertura`](../rutas/api-orderflow-cobertura.md)
- [`/api/orderflow/footprint`](../rutas/api-orderflow-footprint.md)
- [`/api/orderflow/grandes`](../rutas/api-orderflow-grandes.md)
- [`/api/orderflow/grandes-ahora`](../rutas/api-orderflow-grandes-ahora.md)
- [`/api/orderflow/grandes-capa`](../rutas/api-orderflow-grandes-capa.md)
- [`/api/orderflow/grandes-spot`](../rutas/api-orderflow-grandes-spot.md)
- [`/api/orderflow/grandes-zona`](../rutas/api-orderflow-grandes-zona.md)
- [`/api/orderflow/indicadores`](../rutas/api-orderflow-indicadores.md)
- [`/api/orderflow/ordenes`](../rutas/api-orderflow-ordenes.md)
- [`/api/orderflow/perfil`](../rutas/api-orderflow-perfil.md)
- [`/api/orderflow/referencia`](../rutas/api-orderflow-referencia.md)
- [`/api/orderflow/sesiones`](../rutas/api-orderflow-sesiones.md)
- [`/api/orderflow/tamanos`](../rutas/api-orderflow-tamanos.md)
- [`/api/orderflow/tpo`](../rutas/api-orderflow-tpo.md)
- [`/api/orderflow/vwap`](../rutas/api-orderflow-vwap.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 22 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## ventana_por_defecto

`app/rutas/comun.py:184` · clave completa `app.rutas.comun.ventana_por_defecto`

**Radio exacto: 13 rutas** de 108 · **cota superior: 13** (igual al exacto)

### Por llamada — 13 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/libro/cobertura`](../rutas/api-libro-cobertura.md)
- [`/api/libro/fotos`](../rutas/api-libro-fotos.md)
- [`/api/libro/mapa`](../rutas/api-libro-mapa.md)
- [`/api/orderflow/cobertura`](../rutas/api-orderflow-cobertura.md)
- [`/api/orderflow/footprint`](../rutas/api-orderflow-footprint.md)
- [`/api/orderflow/grandes`](../rutas/api-orderflow-grandes.md)
- [`/api/orderflow/grandes-capa`](../rutas/api-orderflow-grandes-capa.md)
- [`/api/orderflow/grandes-zona`](../rutas/api-orderflow-grandes-zona.md)
- [`/api/orderflow/indicadores`](../rutas/api-orderflow-indicadores.md)
- [`/api/orderflow/perfil`](../rutas/api-orderflow-perfil.md)
- [`/api/orderflow/sesiones`](../rutas/api-orderflow-sesiones.md)
- [`/api/orderflow/tpo`](../rutas/api-orderflow-tpo.md)
- [`/api/orderflow/vwap`](../rutas/api-orderflow-vwap.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 13 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## mask_gapped_series_rows

`app/rutas/comun.py:39` · clave completa `app.rutas.comun.mask_gapped_series_rows`

**Radio exacto: 4 rutas** de 108 · **cota superior: 4** (igual al exacto)

### Por llamada — 4 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/cvd`](../rutas/api-cvd.md)
- [`/api/cvd/spot`](../rutas/api-cvd-spot.md)
- [`/api/ohlcv`](../rutas/api-ohlcv.md)
- [`/api/oi`](../rutas/api-oi.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## ventana_pedida

`app/rutas/comun.py:358` · clave completa `app.rutas.comun.ventana_pedida`

**Radio exacto: 4 rutas** de 108 · **cota superior: 4** (igual al exacto)

### Por llamada — 4 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/delta-profile`](../rutas/api-delta-profile.md)
- [`/api/flow/spot-vs-perp`](../rutas/api-flow-spot-vs-perp.md)
- [`/api/rango/estructura`](../rutas/api-rango-estructura.md)
- [`/api/zone/analysis`](../rutas/api-zone-analysis.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## daily_data

`app/rutas/comun.py:221` · clave completa `app.rutas.comun.daily_data`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/daily`](../rutas/api-daily.md)
- [`/api/dashboard/state`](../rutas/api-dashboard-state.md)
- [`/api/setup`](../rutas/api-setup.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## declara_ventana

`app/rutas/comun.py:401` · clave completa `app.rutas.comun.declara_ventana`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/delta-profile`](../rutas/api-delta-profile.md)
- [`/api/flow/spot-vs-perp`](../rutas/api-flow-spot-vs-perp.md)
- [`/api/zone/analysis`](../rutas/api-zone-analysis.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## fin_servido

`app/rutas/comun.py:391` · clave completa `app.rutas.comun.fin_servido`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/delta-profile`](../rutas/api-delta-profile.md)
- [`/api/flow/spot-vs-perp`](../rutas/api-flow-spot-vs-perp.md)
- [`/api/zone/analysis`](../rutas/api-zone-analysis.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## latest_snapshot

`app/rutas/comun.py:194` · clave completa `app.rutas.comun.latest_snapshot`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/dashboard/state`](../rutas/api-dashboard-state.md)
- [`/api/setup`](../rutas/api-setup.md)
- [`/api/snapshot`](../rutas/api-snapshot.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## scalp_persistence

`app/rutas/comun.py:475` · clave completa `app.rutas.comun.scalp_persistence`

**Radio exacto: 2 rutas** de 108 · **cota superior: 2** (igual al exacto)

### Por llamada — 2 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/dashboard/state`](../rutas/api-dashboard-state.md)
- [`/api/mesa/decide`](../rutas/api-mesa-decide.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

