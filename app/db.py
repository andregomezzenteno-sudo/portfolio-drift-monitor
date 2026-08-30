"""Conexion a base de datos.

Por defecto usa un fichero SQLite local (cero instalacion, `pip install` y
listo). En produccion, DATABASE_URL apunta a Postgres (Neon, capa gratuita).
El SQL de este proyecto se escribe deliberadamente en un subconjunto que
funciona igual en los dos motores -- ver el comentario en schema.sql.

Neon entrega dos cadenas de conexion para la misma base de datos: una
agrupada (con sufijo -pooler, para el trafico normal de la app) y otra
directa (sin -pooler, para DDL/migraciones). `neon link` las escribe en
.env.local como DATABASE_URL y DATABASE_URL_UNPOOLED -- la agrupada no
soporta bien las sentencias DDL de creacion de esquema, asi que init_schema
usa la directa explicitamente.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()
load_dotenv(".env.local", override=True)

DEFAULT_SQLITE_PATH = Path(__file__).resolve().parent.parent / "drift_monitor.db"


def _normalize(url: str) -> str:
    """SQLAlchemy usa psycopg2 por defecto para 'postgresql://'; este
    proyecto usa psycopg (v3) en su lugar, asi que se fuerza el driver
    explicitamente."""
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


DATABASE_URL = _normalize(os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_SQLITE_PATH}"))
DATABASE_URL_UNPOOLED = _normalize(os.getenv("DATABASE_URL_UNPOOLED", DATABASE_URL))

engine = create_engine(DATABASE_URL, future=True)
_ddl_engine = create_engine(DATABASE_URL_UNPOOLED, future=True)


def init_schema() -> None:
    schema_path = Path(__file__).resolve().parent.parent / "schema.sql"
    statements = schema_path.read_text(encoding="utf-8").split(";")
    with _ddl_engine.begin() as conn:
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
    with _ddl_engine.begin() as conn:
        for name in table_names:
            conn.execute(text(f"DROP TABLE IF EXISTS {name}"))
    init_schema()
