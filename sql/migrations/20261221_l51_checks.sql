-- L51: dos reglas del esquema que dejaban entrar filas malas (Z2-22 y Z2-23). No borra ni repara ninguna fila.
-- Se puede repetir. sql/schema.sql trae lo mismo, asi que un despliegue normal ya la aplica.

-- Z2-22 · el disparador de entrada_registro rechaza lo registrado antes del cierre de su vela. Las filas que ya
-- estan no se miran: la tabla es de solo anadir. Cambiar la funcion no bloquea la tabla.
CREATE OR REPLACE FUNCTION entrada_registro_al_insertar()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    previo record;
BEGIN
    -- El reloj de la BASE, no el del cliente: lo que el cliente mande en registered_at se pisa.
    NEW.registered_at := clock_timestamp();
    -- L51 cierre >>>
    -- Z2-22: ningun estado se registra antes de que cierre su vela; el instante igual vale. Se compara SIN
    -- redondear: retraso_s va a milisegundos y un adelanto de 0,4 ms se guardaria como 0. No es EN001: el
    -- cliente lo convertiria en una SOMBRA «tardio», y un adelanto no es un retraso.
    IF NEW.vela_cierre > NEW.registered_at THEN
        RAISE EXCEPTION 'entrada_registro: % antes del cierre de su vela: cierra %, registrado %',
            NEW.estado, NEW.vela_cierre, NEW.registered_at
            USING ERRCODE = '23514';
    END IF;
    -- <<< L51 cierre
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

-- L51 cadencia >>>
-- Z2-23 · un hueco de cadencia (missing_interval) exige su cadencia, y positiva. El CHECK de clase de data_gap da
-- NULL si la cadencia falta, y un CHECK que da NULL deja pasar la fila. Este no puede dar NULL. Se suma al viejo.
-- Dos transacciones, para que el AccessExclusive del ADD no dure lo que dura leer la tabla: el ADD va NOT VALID (no
-- lee filas) y VALIDATE lee con ShareUpdateExclusive (se sigue leyendo y escribiendo). Con filas viejas que no
-- cumplen no falla: las cuenta, avisa y la deja NOT VALID; el siguiente despliegue lo intenta de nuevo. Una fila
-- vieja mala no admite ningun UPDATE hasta corregirla. No va por esquema_ddl(): compararia «NOT VALID» con la ya
-- validada, y la quitaria y pondria en cada despliegue. Validada, solo se mira el catalogo.
BEGIN;
SET LOCAL lock_timeout = '10s';
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'data_gap'::regclass
                   AND conname = 'data_gap_cadencia_positiva_check') THEN
        ALTER TABLE data_gap ADD CONSTRAINT data_gap_cadencia_positiva_check CHECK (
            feed_class <> 'cadence' OR evidence_type <> 'missing_interval'
            OR (expected_cadence IS NOT NULL AND expected_cadence > interval '0 seconds')
        ) NOT VALID;
    END IF;
END
$$;
COMMIT;
BEGIN;
SET LOCAL lock_timeout = '10s';
DO $$
DECLARE
    malas bigint;
    primeras bigint[];
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'data_gap'::regclass
               AND conname = 'data_gap_cadencia_positiva_check' AND convalidated) THEN
        RETURN;
    END IF;
    SELECT count(*), (array_agg(id ORDER BY id))[1:10] INTO malas, primeras FROM data_gap
    WHERE feed_class = 'cadence' AND evidence_type = 'missing_interval'
      AND (expected_cadence IS NULL OR expected_cadence <= interval '0 seconds');
    IF malas > 0 THEN
        RAISE WARNING 'L51: % huecos de cadencia sin cadencia positiva en data_gap (primeros id: %); '
            'data_gap_cadencia_positiva_check queda NOT VALID', malas, primeras;
        RETURN;
    END IF;
    ALTER TABLE data_gap VALIDATE CONSTRAINT data_gap_cadencia_positiva_check;
END
$$;
COMMIT;
-- <<< L51 cadencia
