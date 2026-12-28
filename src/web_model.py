"""Load one explicitly configured, trusted local sklearn bundle per application."""
from __future__ import annotations

import math
import warnings
from pathlib import Path

import joblib
from sklearn.exceptions import InconsistentVersionWarning


class PriceModel:
    def __init__(self, path: Path):
        self.bundle = None
        self.status = "missing"
        self.message = (
            "Modelul de estimare nu este instalat. Este necesar un bundle de încredere "
            "best_price_model.joblib, împreună cu versiunile mediului de antrenare. "
            "Explorarea datelor rămâne disponibilă."
        )
        if not path.is_file():
            return
        try:
            # Pickle/joblib is executable: this path is operator-controlled, never an upload.
            # Reject sklearn version mismatch instead of silently serving uncertain inference.
            with warnings.catch_warnings():
                warnings.simplefilter("error", InconsistentVersionWarning)
                bundle = joblib.load(path)
            self._validate(bundle)
            self.bundle = bundle
            self.status = "ready"
            self.message = "Modelul local este încărcat."
        except Exception:
            self.status = "incompatible"
            self.message = (
                "Modelul local nu poate fi încărcat sau este incompatibil. Verifică integritatea "
                "bundle-ului și folosește exact mediul Python/scikit-learn al antrenării. "
                "Nu s-a generat nicio estimare."
            )

    @staticmethod
    def _validate(bundle):
        if not isinstance(bundle, dict) or not callable(getattr(bundle.get("pipeline"), "predict", None)):
            raise ValueError("Invalid pipeline")
        year = bundle.get("current_year")
        if isinstance(year, bool) or not isinstance(year, int) or not 1990 <= year <= 2100:
            raise ValueError("Invalid reference year")
        if not isinstance(bundle.get("model_name"), str) or not bundle["model_name"].strip():
            raise ValueError("Invalid model name")
        metrics = bundle.get("metrics")
        if not isinstance(metrics, dict):
            raise ValueError("Missing metrics")
        mae = metrics.get("MAE_EUR")
        if isinstance(mae, bool) or not isinstance(mae, (float, int)) or not math.isfinite(mae) or mae < 0:
            raise ValueError("Invalid MAE")
        if any(not isinstance(v, (float, int)) or not math.isfinite(v) for v in metrics.values()):
            raise ValueError("Invalid metric")
        if bundle.get("data_period") is not None and not isinstance(bundle["data_period"], str):
            raise ValueError("Invalid data period")
        categories = bundle.get("known_categories")
        if categories is not None:
            if not isinstance(categories, dict):
                raise ValueError("Invalid categories")
            for key, values in categories.items():
                if key == "models_by_make" and (not isinstance(values, dict) or any(not isinstance(k, str) for k in values)):
                    raise ValueError("Invalid make-model mapping")
                groups = values.values() if key == "models_by_make" else [values]
                if any(not isinstance(group, list) or any(not isinstance(v, str) for v in group) for group in groups):
                    raise ValueError("Invalid category values")

    def metadata(self) -> dict:
        bundle = self.bundle or {}
        return {
            "available": self.bundle is not None, "status": self.status, "message": self.message,
            "model_name": bundle.get("model_name"), "current_year": bundle.get("current_year"),
            "data_period": bundle.get("data_period"), "metrics": bundle.get("metrics"),
        }
