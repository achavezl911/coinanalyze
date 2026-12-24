# `GET /api/scalp/summary`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `scalp_summary` · `app/rutas/scalp.py:50` (cuerpo hasta la 54) · decorador en la linea 49.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

69 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `absorption` | literal en app/scalp_logic.py:922 |
| `absorption_context` | literal en app/scalp_logic.py:924 |
| `absorption_context.band` | literal en app/scalp_logic.py:166 |
| `absorption_context.reference` | literal en app/scalp_logic.py:170 |
| `absorption_context.robust_z` | literal en app/scalp_logic.py:167 |
| `absorption_context.sample_count` | literal en app/scalp_logic.py:169 |
| `absorption_context.status` | literal en app/scalp_logic.py:168 |
| `absorption_context.threshold_source` | asignado en app/scalp_logic.py:726 |
| `absorption_delta_ratio` | literal en app/scalp_logic.py:923 |
| `basis_bps` | literal en app/scalp_logic.py:873 |
| `basis_detail` | literal en app/scalp_logic.py:875 |
| `basis_detail.basis_bps` | asignado en app/scalp_logic.py:287 |
| `basis_detail.reason` | asignado en app/scalp_logic.py:282 |
| `basis_detail.status` | asignado en app/scalp_logic.py:281 |
| `basis_status` | literal en app/scalp_logic.py:874 |
| `book_lag_seconds` | literal en app/scalp_logic.py:877 |
| `book_status` | literal en app/scalp_logic.py:876 |
| `confidence` | literal en app/scalp_logic.py:853 |
| `diff_3m` | literal en app/scalp_logic.py:861 |
| `evidence_coverage_pct` | literal en app/scalp_logic.py:869 |
| `expected_weight` | literal en app/scalp_logic.py:868 |
| `fut_buckets_3m` | literal en app/scalp_logic.py:879 |
| `fut_delta_1m` | literal en app/scalp_logic.py:855 |
| `fut_delta_3m` | literal en app/scalp_logic.py:856 |
| `fut_leg_status` | literal en app/scalp_logic.py:879 |
| `fut_price` | literal en app/scalp_logic.py:871 |
| `fut_volume_1m` | literal en app/scalp_logic.py:857 |
| `imbalance_l1` | literal en app/scalp_logic.py:881 |
| `imbalance_l10` | literal en app/scalp_logic.py:883 |
| `imbalance_l5` | literal en app/scalp_logic.py:882 |
| `liquidation_feed_health` | literal en app/scalp_logic.py:892 |
| `liquidations_measured` | literal en app/scalp_logic.py:890 |
| `liquidations_window` | literal en app/scalp_logic.py:891 |
| `long_liq_5m` | literal en app/scalp_logic.py:886 |
| `long_score` | literal en app/scalp_logic.py:850 |
| `measured_weight` | literal en app/scalp_logic.py:867 |
| `missing_components` | literal en app/scalp_logic.py:870 |
| `oi_chg_15m_pct` | literal en app/scalp_logic.py:901 |
| `oi_contributes_direction` | literal en app/scalp_logic.py:915 |
| `oi_directional_support` | literal en app/scalp_logic.py:912 |
| `oi_new_positioning` | literal en app/scalp_logic.py:913 |
| `oi_now` | literal en app/scalp_logic.py:903 |
| `oi_price_quadrant` | literal en app/scalp_logic.py:910 |
| `oi_price_status` | literal en app/scalp_logic.py:919 |
| `oi_reading` | literal en app/scalp_logic.py:911 |
| `oi_start` | literal en app/scalp_logic.py:902 |
| `oi_state` | literal en app/scalp_logic.py:909 |
| `oi_timeframe` | literal en app/scalp_logic.py:914 |
| `oi_window_end` | literal en app/scalp_logic.py:905 |
| `oi_window_samples` | literal en app/scalp_logic.py:906 |
| `oi_window_start` | literal en app/scalp_logic.py:904 |
| `oi_window_status` | literal en app/scalp_logic.py:907 |
| `price_move_15m_coverage` | literal en app/scalp_logic.py:918 |
| `price_move_15m_pct` | literal en app/scalp_logic.py:916 |
| `price_move_15m_status` | literal en app/scalp_logic.py:917 |
| `price_move_3m_pct` | literal en app/scalp_logic.py:878 |
| `reason` | literal en app/scalp_logic.py:854 |
| `session_vwap` | literal en app/scalp_logic.py:920 |
| `short_liq_5m` | literal en app/scalp_logic.py:887 |
| `short_score` | literal en app/scalp_logic.py:851 |
| `spot_delta_3m` | literal en app/scalp_logic.py:858 |
| `spot_fut_divergence_norm` | literal en app/scalp_logic.py:866 |
| `spot_price` | literal en app/scalp_logic.py:872 |
| `spread_bps` | literal en app/scalp_logic.py:880 |
| `state` | literal en app/scalp_logic.py:852 |
| `symbol` | literal en app/rutas/scalp.py:54 |
| `vwap_dist_pct` | literal en app/scalp_logic.py:921 |
| `wall_down_pct` | literal en app/scalp_logic.py:885 |
| `wall_up_pct` | literal en app/scalp_logic.py:884 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `futures_trades_realtime` — `sql/schema.sql:357`, 11 columnas
  - la llena `app.scalp_collector._write_combined_realtime` (INSERT) — `app/scalp_collector.py:972`
- `liquidations_realtime` — `sql/schema.sql:440`, 9 columnas
  - la llena `app.datos.liquidations_realtime.inserta` (INSERT) — `app/datos/liquidations_realtime.py:17`
  - la llena `app.datos.liquidations_realtime.restaura` (INSERT) — `app/datos/liquidations_realtime.py:26`
- `market_feed_health` — `sql/schema.sql:1521`, 7 columnas
  - la llena `app.datos.market_feed_health.latido_agregado` (UPDATE) — `app/datos/market_feed_health.py:139`
  - la llena `app.datos.market_feed_health.conectado` (INSERT) — `app/datos/market_feed_health.py:17`
  - la llena `app.datos.market_feed_health.no_sano` (INSERT) — `app/datos/market_feed_health.py:33`
  - la llena `app.datos.market_feed_health.agregado` (INSERT) — `app/datos/market_feed_health.py:75`
- `metric_baseline` — `sql/schema.sql:1465`, 14 columnas
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:1224`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:116`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:252`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:262`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:290`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:291`
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.repone` (INSERT) — `app/datos/open_interest.py:27`
  - la llena `app.datos.open_interest.quita` (DELETE) — `app/datos/open_interest.py:35`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:43`
- `orderbook_snapshot` — `sql/schema.sql:388`, 20 columnas
  - la llena `app.scalp_collector.flush_books` (INSERT) — `app/scalp_collector.py:1046`
  - la llena `app.scalp_collector._write_combined_books` (INSERT) — `app/scalp_collector.py:1110`
- `spot_trades_realtime` — `sql/schema.sql:329`, 11 columnas
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:429`
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:449`

## Funciones que la componen

25 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:629`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:325`

<details><summary>Alcanzables de forma indirecta (22)</summary>

- `app.config.realtime_leg_fresh` — `app/config.py:206`
- `app.metrics.current_nyse_start` — `app/metrics.py:63`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:544`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:110`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:591`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:567`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2591`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:503`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:515`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:559`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:84`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:928`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:150`
- `app.scalp_logic.basis_quality` — `app/scalp_logic.py:231`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:193`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:174`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2597`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:292`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:317`
- `app.setups._sign` — `app/setups.py:95`
- `app.setups.classify_oi` — `app/setups.py:162`
- `app.setups.oi_price_reading` — `app/setups.py:228`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (1)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | — | `harness/checks/K102-decide-lo-primero.sh:40`, `harness/checks/K102-mesa.py:893`, `harness/checks/K102-sobre-plantado.py:178` |

**Nadie la llama.** Sus 3 rastros son todos MENCION -comentario,
docstring o documento-. Es la forma del patron que en esta casa se ha repetido
nueve veces: algo de lo que se habla y nadie ejecuta. **Merece una mirada.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **1** — solo pide symbol (o nada): estado ambiente.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `book_lag_seconds`
- `liquidations_window`
- `oi_start`
- `oi_window_end`
- `oi_window_samples`
- `oi_window_start`
- `oi_window_status`

## Capa DECLARADA

**Declarada** en [`declarada/api-scalp-summary.md`](../declarada/api-scalp-summary.md) — pregunta del trader,
familia de ventana decidida, promesa y superficie, cada una con su cita.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.rutas.comun.validate_symbol` | 68 | **0** | 0 | **68** | [impacto](../impacto/app-rutas-comun.md) |
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.compute_scalp_summary` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_context` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.load_baselines` | 15 | **0** | 11 ↑ | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.baseline_band` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.basis_quality` | 11 | **0** | 11 ↑ | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.classify_absorption` | 11 | **0** | 11 ↑ | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.config.realtime_leg_fresh` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-config.md) |
| `app.scalp_logic._closed_5m_oi_bounds` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._closed_window_move_pct` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._first_present` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._liquidation_window_measured` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._measured_event_sum` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_bias_label` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.score_component` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.setups.classify_oi` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-setups.md) |
| `app.setups.oi_price_reading` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-setups.md) |
| `app.scalp_logic._as_utc_datetime` | 11 | **0** | 0 | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._coverage_status` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._utc_now` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.setups._sign` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-setups.md) |
| _… y 1 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.
