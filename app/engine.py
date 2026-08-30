"""Motor puro de calculo: asignacion objetivo, drift y concentracion.

Ninguna funcion de este archivo toca la base de datos ni la red. Es la misma
separacion que engine.js en PathFolio: la logica que decide numeros se puede
probar con datos de mentira, sin levantar nada, y el mismo codigo que prueban
los tests es el que corre en produccion.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TypedDict

_CONFIG_PATH = Path(__file__).resolve().parent.parent / "risk_curve.json"


class TargetAllocation(TypedDict):
    equities: float
    bonds: float
    cash: float


def load_config(path: Path = _CONFIG_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def target_allocation(risk_score: float, config: dict) -> TargetAllocation:
    """Interpola la curva de riesgo en el punto exacto de risk_score.

    Misma idea que riskCurve en PathFolio: los puntos de anclaje se
    interpolan linealmente, asi que cada valor entre 0 y 100 da una
    asignacion distinta en vez de colapsar a tres cubos fijos.
    """
    curve = config["riskCurve"]
    score = max(0.0, min(100.0, risk_score))

    for lower, upper in zip(curve, curve[1:]):
        if lower["score"] <= score <= upper["score"]:
            if score == lower["score"]:
                return {"equities": lower["equities"], "bonds": lower["bonds"], "cash": lower["cash"]}
            if score == upper["score"]:
                return {"equities": upper["equities"], "bonds": upper["bonds"], "cash": upper["cash"]}
            span = upper["score"] - lower["score"]
            t = (score - lower["score"]) / span
            return {
                "equities": lower["equities"] + t * (upper["equities"] - lower["equities"]),
                "bonds": lower["bonds"] + t * (upper["bonds"] - lower["bonds"]),
                "cash": lower["cash"] + t * (upper["cash"] - lower["cash"]),
            }

    # score fuera de rango no deberia pasar tras el clamp, pero se cubre
    # explicitamente en vez de dejar que la funcion devuelva None en silencio.
    edge = curve[0] if score <= curve[0]["score"] else curve[-1]
    return {"equities": edge["equities"], "bonds": edge["bonds"], "cash": edge["cash"]}


def risk_tier(risk_score: float, config: dict) -> str:
    for tier, max_score in config["tierMaxScore"].items():
        if risk_score <= max_score:
            return tier
    return "arriesgado"


class DriftResult(TypedDict):
    asset_class: str
    target_pct: float
    actual_pct: float
    delta_pct: float
    is_drifted: bool


def compute_drift(
    target: TargetAllocation,
    actual: dict[str, float],
    threshold_pct: float,
) -> list[DriftResult]:
    """Compara asignacion real vs. objetivo, clase de activo por clase de activo.

    `actual` puede traer clases que no estan en `target` (p.ej. real_estate,
    alternative) si el cliente tiene tramos opcionales igual que PathFolio
    permite; esas clases se comparan contra un objetivo de 0 porque la curva
    base no reserva hueco para ellas.
    """
    classes = set(target) | set(actual)
    results: list[DriftResult] = []
    for asset_class in sorted(classes):
        target_pct = target.get(asset_class, 0.0) * 100
        actual_pct = actual.get(asset_class, 0.0) * 100
        delta = actual_pct - target_pct
        results.append(
            {
                "asset_class": asset_class,
                "target_pct": round(target_pct, 2),
                "actual_pct": round(actual_pct, 2),
                "delta_pct": round(delta, 2),
                "is_drifted": abs(delta) > threshold_pct,
            }
        )
    return results


class ConcentrationFlag(TypedDict):
    ticker: str
    weight_pct: float


def concentration_flags(
    holdings: dict[str, float],
    threshold_pct: float,
) -> list[ConcentrationFlag]:
    """Senala posiciones individuales que superan el umbral de concentracion.

    `holdings` es {ticker: peso_fraccional_sobre_el_total_de_la_cuenta}.
    """
    flags: list[ConcentrationFlag] = []
    for ticker, weight in holdings.items():
        weight_pct = weight * 100
        if weight_pct > threshold_pct:
            flags.append({"ticker": ticker, "weight_pct": round(weight_pct, 2)})
    return sorted(flags, key=lambda f: f["weight_pct"], reverse=True)
