"""Conexion a base de datos.

Por defecto usa un fichero SQLite local (cero instalacion, `pip install` y
listo). En produccion, DATABASE_URL apunta a Postgres (Supabase/Neon, capa
gratuita). El SQL de este proyecto se escribe deliberadamente en un
subconjunto que funciona igual en los dos motores -- ver el comentario en
schema.sql.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

DEFAULT_SQLITE_PATH = Path(__file__).resolve().parent.parent / "drift_monitor.db"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_SQLITE_PATH}")

engine = create_engine(DATABASE_URL, future=True)


def init_schema() -> None:
    schema_path = Path(__file__).resolve().parent.parent / "schema.sql"
    statements = schema_path.read_text(encoding="utf-8").split(";")
    with engine.begin() as conn:
        for statement in statements:
            stripped = statement.strip()
            if stripped:
                conn.execute(text(stripped))


def reset_schema() -> None:
    """Solo para desarrollo local: tira las tablas y las vuelve a crear."""
    table_names = [
        "snapshot_drift_flags",
        "snapshot_positions",
        "portfolio_snapshots",
        "price_history",
        "instruments",
        "clients",
    ]
    with engine.begin() as conn:
        for name in table_names:
            conn.execute(text(f"DROP TABLE IF EXISTS {name}"))
    init_schema()
