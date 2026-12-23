-- deploy/140/roles.sql · el rol de LECTURA del arnes (F1 X2) y, al final, el log del rol del bot (LOG-1).
-- El de lectura lo ejecuta el dueno EN 140 COMO ROOT, una vez, ANTES de
-- desplegar el PR que trae su bloque de GRANT (sql/schema.sql, al final). Desde el nodo, envuelto en
-- `pct exec 140 -- sh -c '...'`. Sin secretos: entra por el socket con `peer` (pg_hba.conf: `local all all peer`).
--
--   useradd --system --no-create-home --shell /usr/sbin/nologin coinalyze_ro
--   runuser -u postgres -- psql -X -v ON_ERROR_STOP=1 -d coinalyze -f /opt/coinalyze/current/deploy/140/roles.sql
--
-- El rol nace SIN ningun permiso sobre las tablas: los GRANT los da el despliegue al aplicar sql/schema.sql.
-- Rehacerlo es idempotente. Hecho por el dueno en 140 el 2026-12-05 (uid 996).
-- Marcha atras: runuser -u postgres -- psql -d coinalyze -c "DROP OWNED BY coinalyze_ro" -c "DROP ROLE coinalyze_ro"
--               y userdel coinalyze_ro.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'coinalyze_ro') THEN
        CREATE ROLE coinalyze_ro LOGIN CONNECTION LIMIT 4;
    END IF;
END
$$;
ALTER ROLE coinalyze_ro LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION CONNECTION LIMIT 4;
ALTER ROLE coinalyze_ro SET default_transaction_read_only = on;
ALTER ROLE coinalyze_ro SET statement_timeout = '60s';
ALTER ROLE coinalyze_ro SET lock_timeout = '5s';
ALTER ROLE coinalyze_ro SET idle_in_transaction_session_timeout = '120s';
GRANT pg_read_all_stats TO coinalyze_ro;

-- LOG-1 · el rol del bot y de su vigia (peer, "coinalyze-ai"; lo crea el operador, aqui solo se ajusta si existe). Una fila
-- rechazada imprime sus valores en el log («Failing row contains (...)», «Key (...)=(...)», el trozo de un JSON invalido):
-- con terse el log guarda el mensaje y la sentencia, sin DETAIL, HINT ni CONTEXT. Solo este rol: los demas los conservan.
-- Esta linea es para una maquina hecha desde cero. En la que ya corre lo pone, y lo deshace, `coin-op log-bot-calla`: este
-- fichero no se ejecuta a mano para eso. Vale para las sesiones NUEVAS: despues, `systemctl restart coinalyze-bot`. K127.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'coinalyze-ai') THEN
        ALTER ROLE "coinalyze-ai" SET log_error_verbosity = terse;
    END IF;
END
$$;
