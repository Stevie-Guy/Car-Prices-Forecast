"""Small shared inference core. No training, filesystem writes, or HTTP dependencies."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

FEATURES = [
    "car_age", "mileage_km", "engine_cc", "power_hp", "days_on_market",
    "make", "model_family", "fuel", "region", "seller_type", "vat",
]
LIMITS = {
    "year": {"min": 1990, "max": 2026},
    "mileage_km": {"min": 0, "max": 1_000_000},
    "engine_cc": {"min": 500, "max": 8000},
    "power_hp": {"min": 20, "max": 1200},
}


def build_features(values: dict, current_year: int) -> dict:
    """HTTP year -> training age; unknown numeric specifications remain NaN."""
    return {
        "car_age": float(current_year - values["year"]),
        "mileage_km": float(values["mileage_km"]),
        "engine_cc": np.nan if values.get("engine_cc") is None else float(values["engine_cc"]),
        "power_hp": np.nan if values.get("power_hp") is None else float(values["power_hp"]),
        "days_on_market": 0.0,
        # Optional categories left empty become NaN; the pipelines impute them as "unknown".
        **{field: np.nan if values.get(field) is None else values[field] for field in FEATURES[5:]},
    }


def predict_car(pipeline, car: dict) -> float:
    """Pipeline already inverts log1p. Match the CLI's clipping, never invent a price."""
    row = pd.DataFrame([{key: car[key] for key in FEATURES}], columns=FEATURES)
    predicted = float(pipeline.predict(row)[0])
    if not math.isfinite(predicted):
        raise ValueError("Modelul nu a produs un preț finit.")
    return float(np.clip(predicted, 100, 300_000))


CONTEXT_FIELDS = ("region", "seller_type", "vat")


def predict_car_mix(pipeline, car: dict, mix: list[dict]) -> float:
    """Like predict_car, but every empty context field (region, seller, VAT) is filled from
    the market mix and the predictions are combined as a weighted geometric mean (the
    models learn log(price)). Training never saw these fields missing together, so
    feeding NaN makes some models (the neural network) extrapolate wildly."""
    missing = [field for field in CONTEXT_FIELDS if _is_missing(car.get(field))]
    if not missing or not mix:
        return predict_car(pipeline, car)
    weights = {}
    for entry in mix:  # collapse the mix onto the fields that are actually empty
        key = tuple(entry[field] for field in missing)
        weights[key] = weights.get(key, 0.0) + entry["weight"]
    rows = [{**car, **dict(zip(missing, key))} for key in weights]
    for row in rows:
        for field in missing:
            if row[field] is None:
                row[field] = np.nan
    frame = pd.DataFrame([{key: row[key] for key in FEATURES} for row in rows], columns=FEATURES)
    predicted = np.asarray(pipeline.predict(frame), dtype=float)
    w = np.fromiter(weights.values(), dtype=float)
    if not np.all(np.isfinite(predicted)) or np.any(predicted <= 0):
        raise ValueError("Modelul nu a produs un preț finit.")
    price = float(np.exp(np.sum(w * np.log(predicted)) / w.sum()))
    return float(np.clip(price, 100, 300_000))


def _is_missing(value) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def price_interval(price: float, mae: float) -> dict:
    """Legacy CLI heuristic, explicitly NOT a calibrated prediction interval."""
    low, high = max(500.0, price - mae), price + mae
    return {
        "low_eur": low, "high_eur": high,
        "method": "estimare ± MAE globală; limita inferioară este de minimum 500 EUR",
        "available": low <= high,
    }
