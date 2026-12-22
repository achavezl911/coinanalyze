-- Arbol fijo de K88: ver LEEME.md
CREATE TABLE IF NOT EXISTS vela_fija (
    ts timestamptz NOT NULL,
    cierre double precision NOT NULL
);

CREATE TABLE IF NOT EXISTS aviso_fijo (
    ts timestamptz NOT NULL,
    texto text NOT NULL
);
