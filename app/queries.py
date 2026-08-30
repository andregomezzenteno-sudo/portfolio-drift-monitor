"""Las 4 consultas cabecera del panel. Todo el SQL vive aqui, visible y
legible -- a proposito, sin ORM que lo esconda, porque en un proyecto pensado
para demostrar SQL el propio SQL es la pieza que hay que poder leer.
"""

from sqlalchemy import text
from sqlalchemy.engine import Connection


def latest_drift_by_client(conn: Connection) -> list[dict]:
    """Vista 1: desviacion actual de cada cliente frente a su objetivo, en
    el snapshot mas reciente de cada uno."""
    rows = conn.execute(
        text(
            """
            WITH latest_snapshot AS (
                SELECT client_id, MAX(snapshot_date) AS snapshot_date
                FROM portfolio_snapshots
                GROUP BY client_id
            )
            SELECT
                c.id AS client_id,
                c.name,
                c.risk_tier,
                s.snapshot_date,
                df.asset_class,
                df.target_pct,
                df.actual_pct,
                df.is_drifted
            FROM latest_snapshot ls
            JOIN portfolio_snapshots s
                ON s.client_id = ls.client_id AND s.snapshot_date = ls.snapshot_date
            JOIN clients c ON c.id = ls.client_id
            JOIN snapshot_drift_flags df ON df.snapshot_id = s.id
            ORDER BY c.id, df.asset_class
            """
        )
    ).mappings()
    return [dict(r) for r in rows]


def concentration_alerts(conn: Connection, threshold_pct: float = 25.0) -> list[dict]:
    """Vista 2: posiciones individuales que pesan mas de threshold_pct del
    valor total de la cuenta, en el snapshot mas reciente de cada cliente.
    Usa una funcion de ventana para el peso relativo -- SUM(...) OVER
    (PARTITION BY snapshot_id) -- en vez de dos pasadas separadas."""
    rows = conn.execute(
        text(
            """
            WITH latest_snapshot AS (
                SELECT client_id, MAX(snapshot_date) AS snapshot_date
                FROM portfolio_snapshots
                GROUP BY client_id
            ),
            latest_positions AS (
                SELECT sp.snapshot_id, sp.ticker, sp.market_value, s.client_id
                FROM snapshot_positions sp
                JOIN portfolio_snapshots s ON s.id = sp.snapshot_id
                JOIN latest_snapshot ls ON ls.client_id = s.client_id AND ls.snapshot_date = s.snapshot_date
            ),
            weighted AS (
                SELECT
                    client_id,
                    ticker,
                    market_value,
                    100.0 * market_value / SUM(market_value) OVER (PARTITION BY snapshot_id) AS weight_pct
                FROM latest_positions
            )
            SELECT c.id AS client_id, c.name, w.ticker, w.weight_pct
            FROM weighted w
            JOIN clients c ON c.id = w.client_id
            WHERE w.weight_pct > :threshold
            ORDER BY w.weight_pct DESC
            """
        ),
        {"threshold": threshold_pct},
    ).mappings()
    return [dict(r) for r in rows]


def aum_by_risk_tier(conn: Connection) -> list[dict]:
    """Vista 3: patrimonio total gestionado, agregado por perfil de riesgo,
    en el snapshot mas reciente de cada cliente."""
    rows = conn.execute(
        text(
            """
            WITH latest_snapshot AS (
                SELECT client_id, MAX(snapshot_date) AS snapshot_date
                FROM portfolio_snapshots
                GROUP BY client_id
            ),
            latest_totals AS (
                SELECT s.client_id, SUM(sp.market_value) AS total_value
                FROM snapshot_positions sp
                JOIN portfolio_snapshots s ON s.id = sp.snapshot_id
                JOIN latest_snapshot ls ON ls.client_id = s.client_id AND ls.snapshot_date = s.snapshot_date
                GROUP BY s.client_id
            )
            SELECT
                c.risk_tier,
                COUNT(*) AS n_clients,
                ROUND(CAST(SUM(lt.total_value) AS NUMERIC), 2) AS total_aum,
                ROUND(CAST(AVG(lt.total_value) AS NUMERIC), 2) AS avg_aum
            FROM latest_totals lt
            JOIN clients c ON c.id = lt.client_id
            GROUP BY c.risk_tier
            ORDER BY total_aum DESC
            """
        )
    ).mappings()
    return [dict(r) for r in rows]


def persistent_drift_streaks(conn: Connection) -> list[dict]:
    """Vista 4, la de mas enjundia en SQL: para cada cliente y clase de
    activo, cuantos snapshots CONSECUTIVOS lleva fuera de objetivo justo
    hasta el snapshot mas reciente (una racha que ya se corrigio en el
    pasado no cuenta). Tecnica clasica "gaps and islands": la resta entre
    dos numeraciones de fila -- una global y otra dentro de cada grupo de
    is_drifted -- es constante mientras la racha no se interrumpe, así que
    agrupar por esa resta aísla cada racha."""
    rows = conn.execute(
        text(
            """
            WITH numbered AS (
                SELECT
                    s.client_id,
                    df.asset_class,
                    s.snapshot_date,
                    df.is_drifted,
                    ROW_NUMBER() OVER (
                        PARTITION BY s.client_id, df.asset_class
                        ORDER BY s.snapshot_date
                    ) AS rn_all,
                    ROW_NUMBER() OVER (
                        PARTITION BY s.client_id, df.asset_class, df.is_drifted
                        ORDER BY s.snapshot_date
                    ) AS rn_within_flag
                FROM portfolio_snapshots s
                JOIN snapshot_drift_flags df ON df.snapshot_id = s.id
            ),
            islands AS (
                SELECT
                    client_id,
                    asset_class,
                    is_drifted,
                    (rn_all - rn_within_flag) AS island_id,
                    snapshot_date
                FROM numbered
            ),
            streaks AS (
                SELECT
                    client_id,
                    asset_class,
                    island_id,
                    COUNT(*) AS streak_length,
                    MAX(snapshot_date) AS streak_end_date
                FROM islands
                WHERE is_drifted = 1
                GROUP BY client_id, asset_class, island_id
            ),
            latest_snapshot AS (
                SELECT client_id, MAX(snapshot_date) AS snapshot_date
                FROM portfolio_snapshots
                GROUP BY client_id
            )
            SELECT c.id AS client_id, c.name, st.asset_class, st.streak_length, st.streak_end_date
            FROM streaks st
            JOIN latest_snapshot ls
                ON ls.client_id = st.client_id AND ls.snapshot_date = st.streak_end_date
            JOIN clients c ON c.id = st.client_id
            ORDER BY st.streak_length DESC
            """
        )
    ).mappings()
    return [dict(r) for r in rows]
