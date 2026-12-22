# T42 C6 · Retencion de ohlcv, futures_trades_agg, orderflow_minuto y su cobertura (SOLO INFORME)

Leido en main 0653b3f (2026-12-16). No se cambia nada: esto es lo que hay y lo que haria falta.

| tabla | retencion en el codigo | archivo (tools/archivo/archiva.sh:56, lista TABLAS) | contraste con lo publico (informe C6) |
|---|---|---|---|
| ohlcv 1min | `HARD_DATA_RETENTION_DAYS` (app/config.py:218, 14 por omision; el instalador deploy/proxmox/install.sh, retirado en L60, ponia 14) por app/datos/ohlcv.py:97-102, llamada en app/daily_agg.py:747. 5min y 4hour: `HTF_DATA_RETENTION_DAYS` = 1500 (app/config.py:219); daily nunca | NO | el corte trae 1min desde 2026-08-18 (119 dias): el valor efectivo en 140 no es 14 (no visible desde el UCS; app/daily_agg.py:987 dice 90) |
| futures_trades_agg | 168 h: app/scalp_collector.py:1723 con `SCALP_MINUTE_RETENTION_HOURS` (app/config.py:195, tope le=168) | NO | el corte empieza el 2026-12-09 19:25Z: sin solape con lo publico |
| orderflow_minuto (+ _hecha) | 400 dias: app/orderflow.py:1444 y :1446 con `ORDERFLOW_MINUTE_RETENTION_DAYS` (app/config.py:237) | NO | igual que lo publico salvo minutos de reconexion |
| orderflow_cobertura | minutos completos (`segundos = 60`) a 30 dias: app/orderflow.py:1437 con `ORDERFLOW_CELL_RETENTION_DAYS` (app/config.py:231); los incompletos no se borran | SI (archiva.sh:49, carpeta celdas) | marca las reconexiones que explican el error |

Que haria falta para no perder historia (decide el dueno; ninguna cambia aqui):

1. **orderflow_minuto**: empezo el 2026-11-10 18:00Z; con 400 dias la primera poda cae hacia 2027-12-15. Anadir
   `orderflow_minuto` y `orderflow_minuto_hecha` a TABLAS de archiva.sh (y a restaura) antes de esa fecha, o subir el dia.
   Es la tabla que coincide con lo publico (error < 1e-9 x volumen fuera de reconexiones) y cubre 9 mercados, 6 de ellos
   sin historia publica en este UCS.
2. **ohlcv 1min**: no se archiva; su historia de Binance la repone el archivo publico de velas de 1 min (mediana
   prod/publico = 1,0; P95 del error de dCVD 0,02-0,03 % del volumen). Si se quiere la copia propia: anadir ohlcv con
   filtro `interval = '1min'` a archiva.sh antes de la poda, o fijar `HARD_DATA_RETENTION_DAYS` (tope 365) a la vista.
3. **futures_trades_agg**: 168 h y tope de configuracion 168: solo archivandola se conserva. Lo que guarda (compra/venta
   USD por minuto y bolsa, Binance y Bybit) ya esta en orderflow_minuto: archivar orderflow_minuto basta.
4. **orderflow_cobertura**: ya se archiva; mantenerlo, porque sin ella no se distingue un minuto de reconexion.
