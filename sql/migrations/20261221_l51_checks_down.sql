-- Vuelta atras de L51. No toca ninguna fila. OJO: re-aplicar sql/schema.sql vuelve a poner las dos reglas.

-- Z2-22 · la funcion de antes, sin la comparacion con el cierre de la vela.
CREATE OR REPLACE FUNCTION entrada_registro_al_insertar()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    previo record;
BEGIN
    -- El reloj de la BASE, no el del cliente: lo que el cliente mande en registered_at se pisa.
    NEW.registered_at := clock_timestamp();
    NEW.retraso_s := round(extract(epoch FROM (NEW.registered_at - NEW.vela_cierre))::numeric, 3);
    PERFORM pg_advisory_xact_lock(hashtext(
        'entrada_registro|' || NEW.version || '|' || NEW.symbol || '|' || NEW.familia || '|'
        || NEW.perfil || '|' || NEW.lado || '|' || NEW.clave));
    IF NEW.estado = 'DISPARADO' AND NEW.retraso_s > NEW.tope_retraso_s THEN
        RAISE EXCEPTION 'entrada_registro: DISPARADO tardio: % s desde el cierre de su vela, tope % s',
            NEW.retraso_s, NEW.tope_retraso_s
            USING ERRCODE = 'EN001';
    END IF;
    IF NEW.estado IN ('VIGILANDO', 'DISPARADO') THEN
        SELECT registro_id, estado, caduca_en INTO previo
          FROM entrada_registro
         WHERE version = NEW.version AND symbol = NEW.symbol AND familia = NEW.familia
           AND perfil = NEW.perfil AND lado = NEW.lado AND clave = NEW.clave
           AND episodio <> NEW.episodio
         ORDER BY vela_cierre DESC, registro_id DESC
         LIMIT 1;
        IF FOUND AND (previo.estado = 'VIGILANDO'
                      OR (previo.estado = 'DISPARADO' AND previo.caduca_en > NEW.vela_cierre)) THEN
            RAISE EXCEPTION 'entrada_registro: ya hay un episodio vivo en esta clave (registro %, %)',
                previo.registro_id, previo.estado
                USING ERRCODE = 'EN002';
        END IF;
    END IF;
    RETURN NEW;
END
$$;

-- Z2-23 · quita solo la restriccion nueva; el CHECK de clase de data_gap no se toco.
BEGIN;
SET LOCAL lock_timeout = '10s';
ALTER TABLE data_gap DROP CONSTRAINT IF EXISTS data_gap_cadencia_positiva_check;
COMMIT;
