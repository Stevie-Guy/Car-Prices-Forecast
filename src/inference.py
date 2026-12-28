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
        **{field: values[field] for field in FEATURES[5:]},
    }


def predict_car(pipeline, car: dict) -> float:
    """Pipeline already inverts log1p. Match the CLI's clipping, never invent a price."""
    row = pd.DataFrame([{key: car[key] for key in FEATURES}], columns=FEATURES)
    predicted = float(pipeline.predict(row)[0])
    if not math.isfinite(predicted):
        raise ValueError("Modelul nu a produs un preț finit.")
    return float(np.clip(predicted, 100, 300_000))


def price_interval(price: float, mae: float) -> dict:
    """Legacy CLI heuristic, explicitly NOT a calibrated prediction interval."""
    low, high = max(500.0, price - mae), price + mae
    return {
        "low_eur": low, "high_eur": high,
        "method": "estimare ± MAE globală; limita inferioară este de minimum 500 EUR",
        "available": low <= high,
    }
