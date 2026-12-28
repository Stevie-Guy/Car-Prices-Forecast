"""Isolated HTTP/inference tests. Fixture models are NEVER an application fallback."""
import math
import sqlite3
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

import joblib
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from sklearn.dummy import DummyRegressor
from sklearn.exceptions import InconsistentVersionWarning

from src.inference import FEATURES, build_features, predict_car, price_interval
from src.normalize_data import LISTINGS_SQL, SNAPSHOTS_SQL
from src.web_api import create_app
from src.web_model import PriceModel


CAR = dict(make="BMW", model_family="Seria 3", year=2018, mileage_km=150000,
           fuel="diesel", region="Cluj", seller_type="PrivateSeller", vat="no",
           engine_cc=None, power_hp=None)


def fixture_bundle():
    # This fitted estimator lives only in temporary test files, never models/.
    row = pd.DataFrame([build_features(CAR, 2024)], columns=FEATURES)
    estimator = DummyRegressor(strategy="mean").fit(row, [15000.0])
    return dict(pipeline=estimator, model_name="TEST FIXTURE", current_year=2024,
                metrics={"MAE_EUR": 1000.0}, data_period="TEST ONLY",
                known_categories={**{key: [CAR[key]] for key in (
                    "make", "model_family", "fuel", "region", "seller_type", "vat")},
                    "models_by_make": {"BMW": ["Seria 3"]}})


class InferenceTests(unittest.TestCase):
    def test_missing_values_age_and_new_ad_semantics(self):
        row = build_features(CAR, 2024)
        self.assertEqual(row["car_age"], 6)
        self.assertEqual(row["days_on_market"], 0)
        self.assertTrue(math.isnan(row["engine_cc"]))
        self.assertTrue(math.isnan(row["power_hp"]))
        self.assertEqual(list(row), FEATURES)
        self.assertEqual(row["vat"], "no")

    def test_shared_inference_equals_direct_pipeline(self):
        bundle = fixture_bundle()
        car = build_features(CAR, bundle["current_year"])
        direct = np.clip(bundle["pipeline"].predict(pd.DataFrame([car], columns=FEATURES))[0], 100, 300000)
        self.assertEqual(predict_car(bundle["pipeline"], {**car, "_year": 2018}), direct)

    def test_nonfinite_output_is_not_clipped_to_fake_price(self):
        for bad in (np.nan, np.inf, -np.inf):
            estimator = unittest.mock.Mock()
            estimator.predict.return_value = [bad]
            with self.assertRaises(ValueError):
                predict_car(estimator, build_features(CAR, 2024))

    def test_margin_preserves_legacy_rule_and_flags_inverted_edge(self):
        margin = price_interval(1000, 800)
        self.assertEqual((margin["low_eur"], margin["high_eur"]), (500, 1800))
        self.assertTrue(margin["available"])
        self.assertFalse(price_interval(100, 10)["available"])


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = self.root / "cars.db"
        with sqlite3.connect(self.db) as conn:
            conn.execute(LISTINGS_SQL)
            conn.execute(SNAPSHOTS_SQL)
            conn.execute("""INSERT INTO listings
                (source,listing_id,title,make,model_family,year,mileage_km,fuel,region,seller_type,first_seen,last_seen)
                VALUES ('autovit','1','BMW','BMW','Seria 3',2018,150000,'diesel','Cluj','PrivateSeller','2026-12-01','2026-12-12')""")
            conn.execute("""INSERT INTO snapshots(source,listing_id,scraped_at,price,currency)
                VALUES ('autovit','1','2026-12-12T10:00:00Z',15000,'EUR')""")
        self.model_path = self.root / "test-only.joblib"
        joblib.dump(fixture_bundle(), self.model_path)

    def client(self, model_path=None, db_path=None):
        return TestClient(create_app(db_path=db_path or self.db,
                                    model_path=model_path or self.model_path,
                                    report_path=self.root / "absent-report.json"))

    def test_real_http_adapter_matches_same_fixture_inference(self):
        # Verifies adapter only, not the missing production artifact's accuracy.
        with self.client() as client:
            response = client.post("/api/predict", json=CAR)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        expected = predict_car(fixture_bundle()["pipeline"], build_features(CAR, 2024))
        self.assertEqual(body["price_eur"], expected)
        self.assertEqual(body["input"]["engine_cc"], None)
        self.assertEqual(body["model"]["current_year"], 2024)
        self.assertNotIn("confidence", body["interval"])

    def test_canonical_categories_and_explicit_unknown_confirmation(self):
        with self.client() as client:
            canonical = client.post("/api/predict", json={**CAR, "make": " bmw "})
            self.assertEqual(canonical.json()["input"]["make"], "BMW")
            typo = {**CAR, "make": "BMM"}
            bad = client.post("/api/predict", json=typo)
            self.assertEqual(bad.status_code, 422)
            self.assertEqual(bad.json()["error"]["code"], "unknown_categories")
            self.assertIn("BMW", bad.json()["error"]["fields"]["make"]["suggestions"])
            allowed = client.post("/api/predict", json={**typo, "allow_unknown_categories": True})
            self.assertEqual(allowed.status_code, 200)
            self.assertEqual(allowed.json()["input"]["make"], "BMM")
            self.assertTrue(allowed.json()["warnings"])

    def test_bounds_types_and_missing_fields(self):
        cases = [("year", 2025), ("year", 1989), ("mileage_km", -1), ("mileage_km", 1000001),
                 ("engine_cc", 0), ("power_hp", 19), ("power_hp", 1201), ("vat", "da"),
                 ("year", "2018"), ("year", True), ("make", "  ")]
        with self.client() as client:
            for field, value in cases:
                with self.subTest(field=field, value=value):
                    response = client.post("/api/predict", json={**CAR, field: value})
                    self.assertEqual(response.status_code, 422, response.text)
                    self.assertIn(field, response.json()["error"]["fields"])
            payload = dict(CAR)
            del payload["region"]
            self.assertIn("region", client.post("/api/predict", json=payload).json()["error"]["fields"])
            self.assertEqual(client.post("/api/predict", json={**CAR, "days_on_market": 100}).status_code, 422)

    def test_optional_engine_and_power_do_not_become_zero(self):
        with self.client() as client:
            payload = {k: v for k, v in CAR.items() if k not in ("engine_cc", "power_hp")}
            body = client.post("/api/predict", json=payload).json()
            self.assertIsNone(body["input"]["engine_cc"])
            self.assertIsNone(body["input"]["power_hp"])

    def test_missing_model_keeps_real_db_exploration_available(self):
        with self.client(model_path=self.root / "missing.joblib") as client:
            health = client.get("/api/health").json()
            self.assertFalse(health["model"]["available"])
            self.assertTrue(health["database"]["available"])
            response = client.post("/api/predict", json=CAR)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("price_eur", response.json())
            metadata = client.get("/api/metadata").json()
            self.assertEqual(metadata["category_source"], "database")
            self.assertIn("BMW", metadata["categories"]["make"])
            self.assertEqual(metadata["dataset"]["total_listings"], 1)
            self.assertEqual(client.get("/api/explore").status_code, 200)

    def test_metadata_prioritizes_loaded_bundle(self):
        with self.client() as client:
            body = client.get("/api/metadata").json()
            self.assertEqual(body["category_source"], "model")
            self.assertEqual(body["limits"]["year"]["max"], 2024)
            self.assertEqual(body["model"]["metrics"]["MAE_EUR"], 1000)
            self.assertIsNone(body["report"])

    def test_older_model_without_categories_labels_db_fallback(self):
        bundle = fixture_bundle()
        del bundle["known_categories"]
        joblib.dump(bundle, self.model_path)
        with self.client() as client:
            metadata = client.get("/api/metadata").json()
            self.assertEqual(metadata["category_source"], "database")
            self.assertTrue(metadata["model"]["available"])
            self.assertTrue(metadata["category_warning"])
            predicted = client.post("/api/predict", json=CAR)
            self.assertEqual(predicted.status_code, 200)
            self.assertTrue(predicted.json()["warnings"])

    def test_model_family_must_belong_to_selected_make(self):
        bundle = fixture_bundle()
        bundle["known_categories"]["model_family"].append("Golf")
        bundle["known_categories"]["models_by_make"]["Volkswagen"] = ["Golf"]
        joblib.dump(bundle, self.model_path)
        with self.client() as client:
            response = client.post("/api/predict", json={**CAR, "model_family": "Golf"})
            self.assertEqual(response.status_code, 422)
            self.assertIn("model_family", response.json()["error"]["fields"])
            metadata = client.get("/api/metadata").json()
            self.assertEqual(metadata["limits"]["year"]["max"], 2024)
            self.assertEqual(metadata["exploration_limits"]["year"]["max"], 2026)

    def test_missing_database_does_not_break_model(self):
        with self.client(db_path=self.root / "missing.db") as client:
            self.assertFalse(client.get("/api/health").json()["database"]["available"])
            self.assertEqual(client.get("/api/explore").status_code, 503)
            self.assertEqual(client.post("/api/predict", json=CAR).status_code, 200)
            self.assertEqual(client.get("/api/metadata").status_code, 200)
        self.assertFalse((self.root / "missing.db").exists())

    def test_composite_identity_pagination_and_filter_errors(self):
        with self.client() as client:
            self.assertEqual(client.get("/api/listings/autovit/1").status_code, 200)
            self.assertEqual(client.get("/api/listings/autoro/1").status_code, 404)
            for query in ("page=0", "page_size=101", "sort=secret", "year_min=2020&year_max=2010"):
                self.assertEqual(client.get("/api/explore?" + query).status_code, 422)
            self.assertEqual(client.get("/api/explore", params={"make": "' OR 1=1 --"}).json()["total"], 0)
            text = client.get("/api/listings/autovit/1").text
            for forbidden in ("seller_name", "seller_id", "short_description", str(self.root)):
                self.assertNotIn(forbidden, text)

    def test_load_once_per_application_lifespan(self):
        with patch("src.web_model.joblib.load", wraps=joblib.load) as loader:
            with self.client() as client:
                client.get("/api/health")
                client.get("/api/metadata")
                client.post("/api/predict", json=CAR)
            self.assertEqual(loader.call_count, 1)

    def test_broken_bundle_does_not_leak_paths_or_return_fake_prediction(self):
        self.model_path.write_text("invalid pickle")
        with self.client() as client:
            health = client.get("/api/health").json()
            self.assertEqual(health["model"]["status"], "incompatible")
            response = client.post("/api/predict", json=CAR)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn(str(self.root), response.text)

    def test_invalid_bundle_metadata_is_rejected(self):
        for invalid in ({"known_categories": {"models_by_make": ["not a map"]}},
                        {"metrics": {"MAE_EUR": float("nan")}},
                        {"current_year": True}, {"data_period": {"bad": "shape"}}):
            with self.subTest(invalid=invalid):
                joblib.dump({**fixture_bundle(), **invalid}, self.model_path)
                service = PriceModel(self.model_path)
                self.assertIsNone(service.bundle)
                self.assertEqual(service.status, "incompatible")

    def test_pipeline_failure_has_safe_error(self):
        with self.client() as client, patch("src.web_api.predict_car", side_effect=ValueError("secret/path")):
            response = client.post("/api/predict", json=CAR)
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["error"]["code"], "inference_failed")
            self.assertNotIn("secret", response.text)

    def test_version_mismatch_is_rejected(self):
        def incompatible(_):
            warnings.warn(InconsistentVersionWarning(estimator_name="TEST", current_sklearn_version="1.7.2", original_sklearn_version="0.1"))
            return fixture_bundle()
        with patch("src.web_model.joblib.load", side_effect=incompatible):
            model = PriceModel(self.model_path)
        self.assertIsNone(model.bundle)
        self.assertEqual(model.status, "incompatible")


if __name__ == "__main__":
    unittest.main()
