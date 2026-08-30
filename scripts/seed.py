"""Genera clientes sinteticos, carteras iniciales e historico de precios,
y calcula snapshots mensuales de cartera durante 12 meses.

Datos sinteticos, igual que PathFolio en su Fase 1: sin clientes reales, sin
conexion a ningun broker. Lo que SI es real (si hay TWELVE_DATA_API_KEY en el
entorno) es el historico de precios -- para que el drift que se observa
ocurra por movimientos de mercado de verdad, no por numeros inventados. Sin
clave, cae a series sinteticas y lo dice en el log: la honestidad sobre que
dato es real y cual no es la misma que ya practica PathFolio con sus tramos
"Estimacion".

Metodologia de cartera: cada posicion se fija en unidades en el momento de
alta (valor_inicial / precio_inicial) y su valor en cada snapshot posterior
es unidades * precio_de_ese_dia. Los pesos DERIVAN del mercado, no se fuerzan
-- el mismo principio que simulatePortfolio() en PathFolio, que sustituyo a
una suma ponderada de rentabilidades diarias precisamente porque esa suma
asume un rebalanceo diario irreal. Aqui no se rebalancea nunca tras el alta:
es la forma mas simple de generar drift real y observable.
"""

import csv
import os
import random
import sys
from datetime import date, timedelta
from pathlib import Path

import requests
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import engine, reset_schema
from app.engine import compute_drift, load_config, risk_tier, target_allocation

RNG_SEED = 42
N_CLIENTS = 40
SNAPSHOT_MONTHS = 24
CACHE_DIR = Path(__file__).resolve().parent.parent / "price_cache"
API_KEY = os.getenv("TWELVE_DATA_API_KEY")

EQUITY_TICKERS = {
    "SPY": "SPDR S&P 500 ETF Trust",
    "QQQ": "Invesco QQQ Trust",
    "VT": "Vanguard Total World Stock ETF",
    "XLK": "Technology Select Sector SPDR",
    "XLE": "Energy Select Sector SPDR",
}
BOND_TICKERS = {
    "GOVT": "iShares U.S. Treasury Bond ETF",
    "LQD": "iShares iBoxx Investment Grade Corporate Bond ETF",
    "BND": "Vanguard Total Bond Market ETF",
}
CASH_TICKER = "CASH"

CLIENT_FIRST_NAMES = [
    "Ana", "Luis", "Marta", "Javier", "Elena", "Carlos", "Sofia", "Diego",
    "Lucia", "Pablo", "Nuria", "Ivan", "Cristina", "Alvaro", "Marina", "Hugo",
]
CLIENT_LAST_NAMES = [
    "Garcia", "Martinez", "Lopez", "Sanchez", "Fernandez", "Gomez", "Ruiz",
    "Diaz", "Moreno", "Alvarez",
]


def fetch_price_series(ticker: str) -> dict[str, float]:
    """Devuelve {fecha_iso: cierre}. Usa cache local; si no hay clave de API,
    genera un paseo aleatorio determinista (semilla fija) y lo marca como tal.
    """
    cache_path = CACHE_DIR / f"{ticker}.csv"
    if cache_path.exists():
        with open(cache_path, newline="", encoding="utf-8") as f:
            return {row["date"]: float(row["close"]) for row in csv.DictReader(f)}

    if API_KEY:
        print(f"  descargando {ticker} de Twelve Data...")
        resp = requests.get(
            "https://api.twelvedata.com/time_series",
            params={
                "symbol": ticker,
                "interval": "1month",
                "outputsize": SNAPSHOT_MONTHS + 1,
                "apikey": API_KEY,
            },
            timeout=15,
        )
        data = resp.json()
        values = data.get("values")
        if not values:
            print(f"  aviso: Twelve Data no devolvio precios para {ticker} ({data.get('message', 'sin detalle')}); uso serie sintetica")
        else:
            series = {row["datetime"][:10]: float(row["close"]) for row in values}
            _write_cache(cache_path, series)
            return series

    print(f"  sin API key o sin datos: generando serie sintetica para {ticker}")
    series = _synthetic_series(ticker)
    _write_cache(cache_path, series)
    return series


def _synthetic_series(ticker: str) -> dict[str, float]:
    rng = random.Random(f"{RNG_SEED}-{ticker}")
    price = 100.0
    today = date.today()
    dates = [today - timedelta(days=30 * i) for i in range(SNAPSHOT_MONTHS, -1, -1)]
    monthly_drift = 0.011 if ticker in EQUITY_TICKERS else 0.0015
    monthly_vol = 0.06 if ticker in EQUITY_TICKERS else 0.012
    series = {}
    for d in dates:
        price *= 1 + rng.gauss(monthly_drift, monthly_vol)
        series[d.isoformat()] = round(price, 2)
    return series


def _write_cache(path: Path, series: dict[str, float]) -> None:
    CACHE_DIR.mkdir(exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["date", "close"])
        for d, price in sorted(series.items()):
            writer.writerow([d, price])


def pick_equity_sleeve(rng: random.Random) -> dict[str, float]:
    """Devuelve {ticker: peso_dentro_del_bloque_de_renta_variable}.
    1 de cada 5 clientes queda deliberadamente concentrado en un solo valor
    (escenario realista: empleado con mucho stock de su empresa, o alguien
    que persiguio una moda sectorial) para que la alerta de concentracion
    tenga casos reales que detectar, no solo casos limpios.
    """
    if rng.random() < 0.2:
        ticker = rng.choice(list(EQUITY_TICKERS))
        return {ticker: 1.0}
    tickers = rng.sample(list(EQUITY_TICKERS), k=rng.choice([2, 3]))
    weights = [rng.random() + 0.3 for _ in tickers]
    total = sum(weights)
    return {t: w / total for t, w in zip(tickers, weights)}


def pick_bond_sleeve(rng: random.Random) -> dict[str, float]:
    tickers = rng.sample(list(BOND_TICKERS), k=rng.choice([1, 2]))
    weights = [rng.random() + 0.3 for _ in tickers]
    total = sum(weights)
    return {t: w / total for t, w in zip(tickers, weights)}


def main() -> None:
    print("Reiniciando esquema...")
    reset_schema()

    print("Descargando/generando historico de precios...")
    price_series: dict[str, dict[str, float]] = {}
    for ticker in list(EQUITY_TICKERS) + list(BOND_TICKERS):
        price_series[ticker] = fetch_price_series(ticker)

    # snapshot_dates: las fechas mensuales comunes a TODAS las series (misma
    # logica que alignSeriesSet() en PathFolio: solo se comparan fechas
    # presentes en todo lo que se vaya a mezclar).
    common_dates = set.intersection(*(set(s.keys()) for s in price_series.values()))
    snapshot_dates = sorted(common_dates)
    if len(snapshot_dates) < 2:
        raise RuntimeError("No hay suficientes fechas comunes entre series de precios")
    print(f"  {len(snapshot_dates)} fechas de snapshot comunes: {snapshot_dates[0]} .. {snapshot_dates[-1]}")

    config = load_config()
    rng = random.Random(RNG_SEED)

    # Todas las filas se acumulan en listas y se insertan por lotes
    # (executemany) al final de cada tabla, en vez de una sentencia por fila:
    # contra una base local en SQLite la diferencia no se nota, pero contra
    # Neon por red cada round-trip cuesta decenas de milisegundos y miles de
    # sentencias sueltas tardarian minutos en vez de segundos.
    instrument_rows = [
        {"t": ticker, "n": name, "c": "equities" if ticker in EQUITY_TICKERS else "bonds", "e": 0.001}
        for ticker, name in {**EQUITY_TICKERS, **BOND_TICKERS}.items()
    ]
    instrument_rows.append({"t": CASH_TICKER, "n": "Efectivo", "c": "cash", "e": None})

    price_rows = [
        {"t": ticker, "d": d, "p": price}
        for ticker, series in price_series.items()
        for d, price in series.items()
    ]

    client_rows = []
    snapshot_rows = []
    position_rows = []
    drift_flag_rows = []

    print(f"Generando {N_CLIENTS} clientes sinteticos...")
    for client_id in range(1, N_CLIENTS + 1):
        name = f"{rng.choice(CLIENT_FIRST_NAMES)} {rng.choice(CLIENT_LAST_NAMES)}"
        risk_score = round(rng.uniform(0, 100), 1)
        tier = risk_tier(risk_score, config)
        client_rows.append({"id": client_id, "n": name, "s": risk_score, "t": tier, "d": snapshot_dates[0]})

        target = target_allocation(risk_score, config)
        total_aum = round(rng.uniform(20_000, 500_000), 2)
        equity_sleeve = pick_equity_sleeve(rng)
        bond_sleeve = pick_bond_sleeve(rng)

        # unidades fijadas en el alta (snapshot_dates[0]); el valor de
        # cada posicion en snapshots posteriores es unidades * precio.
        units: dict[str, float] = {}
        for ticker, sleeve_weight in equity_sleeve.items():
            euros = total_aum * target["equities"] * sleeve_weight
            units[ticker] = euros / price_series[ticker][snapshot_dates[0]]
        for ticker, sleeve_weight in bond_sleeve.items():
            euros = total_aum * target["bonds"] * sleeve_weight
            units[ticker] = euros / price_series[ticker][snapshot_dates[0]]
        cash_euros = total_aum * target["cash"]

        for snap_index, d in enumerate(snapshot_dates):
            snap_id = client_id * 1000 + snap_index
            snapshot_rows.append({"id": snap_id, "c": client_id, "d": d})

            actual_by_class: dict[str, float] = {"equities": 0.0, "bonds": 0.0, "cash": 0.0}
            snapshot_total = cash_euros
            position_values = {}
            for ticker, u in units.items():
                value = u * price_series[ticker][d]
                position_values[ticker] = value
                snapshot_total += value
            position_values[CASH_TICKER] = cash_euros

            for ticker, value in position_values.items():
                position_rows.append({"s": snap_id, "t": ticker, "v": round(value, 2)})
                asset_class = "cash" if ticker == CASH_TICKER else (
                    "equities" if ticker in EQUITY_TICKERS else "bonds"
                )
                actual_by_class[asset_class] += value

            actual_fractions = {k: v / snapshot_total for k, v in actual_by_class.items()}
            drift = compute_drift(target, actual_fractions, config["driftThresholdPct"])
            for row in drift:
                drift_flag_rows.append(
                    {
                        "s": snap_id,
                        "a": row["asset_class"],
                        "t": row["target_pct"],
                        "ac": row["actual_pct"],
                        "d": 1 if row["is_drifted"] else 0,
                    }
                )

    print(
        f"Insertando por lotes: {len(instrument_rows)} instrumentos, {len(price_rows)} precios, "
        f"{len(client_rows)} clientes, {len(snapshot_rows)} snapshots, {len(position_rows)} posiciones, "
        f"{len(drift_flag_rows)} flags de drift..."
    )
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO instruments (ticker, name, asset_class, expense_ratio) VALUES (:t, :n, :c, :e)"),
            instrument_rows,
        )
        conn.execute(
            text("INSERT INTO price_history (ticker, price_date, close_price) VALUES (:t, :d, :p)"),
            price_rows,
        )
        conn.execute(
            text("INSERT INTO clients (id, name, risk_score, risk_tier, onboarded_at) VALUES (:id, :n, :s, :t, :d)"),
            client_rows,
        )
        conn.execute(
            text("INSERT INTO portfolio_snapshots (id, client_id, snapshot_date) VALUES (:id, :c, :d)"),
            snapshot_rows,
        )
        conn.execute(
            text("INSERT INTO snapshot_positions (snapshot_id, ticker, market_value) VALUES (:s, :t, :v)"),
            position_rows,
        )
        conn.execute(
            text(
                "INSERT INTO snapshot_drift_flags "
                "(snapshot_id, asset_class, target_pct, actual_pct, is_drifted) "
                "VALUES (:s, :a, :t, :ac, :d)"
            ),
            drift_flag_rows,
        )

    print("Listo.")


if __name__ == "__main__":
    main()
