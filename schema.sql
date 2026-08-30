-- Esquema en SQL estandar, compatible con SQLite (desarrollo local, cero
-- instalacion) y PostgreSQL (despliegue real en Supabase/Neon). Se evita
-- deliberadamente sintaxis exclusiva de un motor (nada de SERIAL, nada de
-- AUTOINCREMENT) para que el mismo archivo sirva en los dos.

CREATE TABLE clients (
    id              INTEGER PRIMARY KEY,
    name            TEXT NOT NULL,
    risk_score      REAL NOT NULL CHECK (risk_score >= 0 AND risk_score <= 100),
    risk_tier       TEXT NOT NULL,
    onboarded_at    TEXT NOT NULL
);

CREATE TABLE instruments (
    ticker          TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    asset_class     TEXT NOT NULL CHECK (asset_class IN ('equities', 'bonds', 'cash', 'real_estate', 'alternative')),
    expense_ratio   REAL
);

CREATE TABLE price_history (
    ticker          TEXT NOT NULL REFERENCES instruments(ticker),
    price_date      TEXT NOT NULL,
    close_price     REAL NOT NULL,
    PRIMARY KEY (ticker, price_date)
);

-- Una fila de cartera "vista en un momento dado". El drift se mide
-- comparando snapshots sucesivos del mismo cliente, no un unico estado.
CREATE TABLE portfolio_snapshots (
    id              INTEGER PRIMARY KEY,
    client_id       INTEGER NOT NULL REFERENCES clients(id),
    snapshot_date   TEXT NOT NULL,
    UNIQUE (client_id, snapshot_date)
);

CREATE TABLE snapshot_positions (
    snapshot_id     INTEGER NOT NULL REFERENCES portfolio_snapshots(id),
    ticker          TEXT NOT NULL REFERENCES instruments(ticker),
    market_value    REAL NOT NULL CHECK (market_value >= 0),
    PRIMARY KEY (snapshot_id, ticker)
);

CREATE INDEX idx_snapshots_client_date ON portfolio_snapshots(client_id, snapshot_date);
CREATE INDEX idx_price_history_ticker_date ON price_history(ticker, price_date);

-- El drift se DECIDE una sola vez, en Python (app/engine.py, la misma curva
-- de riesgo que PathFolio), en el momento en que se genera cada snapshot, y
-- se persiste aqui como hecho consumado. Esto evita duplicar la logica de la
-- curva de riesgo en SQL (que rompería la regla de "un unico sitio decide
-- los numeros" que ya sigue PathFolio) y a la vez permite que las consultas
-- analiticas (gaps-and-islands, rachas de incumplimiento) sean SQL de
-- verdad sobre datos ya calculados, en vez de recalcular la curva en cada
-- consulta.
CREATE TABLE snapshot_drift_flags (
    snapshot_id     INTEGER NOT NULL REFERENCES portfolio_snapshots(id),
    asset_class     TEXT NOT NULL,
    target_pct      REAL NOT NULL,
    actual_pct      REAL NOT NULL,
    is_drifted      INTEGER NOT NULL CHECK (is_drifted IN (0, 1)),
    PRIMARY KEY (snapshot_id, asset_class)
);
