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

from src.inference import FEATURES, build_features, predict_car, predict_car_mix, price_interval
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

    def test_empty_context_is_a_weighted_geometric_mean_over_the_mix(self):
        seen = []

        class ByRegion:
            def predict(self, frame):
                seen.append(frame.copy())
                return np.array([{"Cluj": 10000.0, "Iasi": 40000.0}.get(r, 1.0) for r in frame["region"]])

        car = build_features({**CAR, "region": None, "seller_type": None, "vat": None}, 2024)
        mix = [{"region": "Cluj", "seller_type": "PrivateSeller", "vat": "no", "weight": 0.5},
               {"region": "Iasi", "seller_type": "ProfessionalSeller", "vat": "yes", "weight": 0.25},
               {"region": "Iasi", "seller_type": "PrivateSeller", "vat": "no", "weight": 0.25}]
        self.assertAlmostEqual(predict_car_mix(ByRegion(), car, mix), 20000.0)
        self.assertEqual(len(seen[-1]), 3)
        self.assertEqual(list(seen[-1].columns), FEATURES)
        # A given field is kept; only the empty ones are collapsed from the mix.
        self.assertAlmostEqual(predict_car_mix(ByRegion(), {**car, "region": "Iasi"}, mix), 40000.0)
        self.assertEqual(set(seen[-1]["region"]), {"Iasi"})
        self.assertEqual(len(seen[-1]), 2)
        # Nothing empty, or no mix: identical to the plain prediction.
        full = build_features(CAR, 2024)
        self.assertEqual(predict_car_mix(ByRegion(), full, mix), predict_car(ByRegion(), full))
        self.assertEqual(predict_car_mix(ByRegion(), car, []), predict_car(ByRegion(), car))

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
            del payload["mileage_km"]
            self.assertIn("mileage_km", client.post("/api/predict", json=payload).json()["error"]["fields"])
            self.assertEqual(client.post("/api/predict", json={**CAR, "days_on_market": 100}).status_code, 422)

    def test_optional_engine_and_power_do_not_become_zero(self):
        with self.client() as client:
            payload = {k: v for k, v in CAR.items() if k not in ("engine_cc", "power_hp")}
            body = client.post("/api/predict", json=payload).json()
            self.assertIsNone(body["input"]["engine_cc"])
            self.assertIsNone(body["input"]["power_hp"])

    def test_region_seller_and_vat_are_optional_and_averaged_over_the_market(self):
        payload = {k: v for k, v in CAR.items() if k not in ("region", "seller_type", "vat")}
        with self.client() as client, patch("src.web_api.predict_car_mix", return_value=15000.0) as predicted:
            response = client.post("/api/predict", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        features, mix = predicted.call_args.args[1], predicted.call_args.args[2]
        for field in ("region", "seller_type", "vat"):
            self.assertIsNone(response.json()["input"][field])
            self.assertTrue(math.isnan(features[field]), field)
        # The fixture DB has one listing: Cluj, private seller, no VAT mark.
        self.assertEqual(mix, [{"region": "Cluj", "seller_type": "PrivateSeller", "vat": "no", "weight": 1.0}])
        self.assertEqual(response.json()["warnings"], [])

    def test_without_database_empty_context_uses_most_frequent_training_values(self):
        payload = {k: v for k, v in CAR.items() if k not in ("region", "seller_type", "vat")}
        with self.client(db_path=self.root / "absent.db") as client, \
                patch("src.web_api.predict_car_mix", return_value=15000.0) as predicted:
            self.assertEqual(client.post("/api/predict", json=payload).status_code, 200)
        self.assertEqual(predicted.call_args.args[2],
                         [{"region": "Cluj", "seller_type": "PrivateSeller", "vat": "no", "weight": 1.0}])

    def all_models(self, names=("TEST FIXTURE", "ALT MODEL")):
        bundle = fixture_bundle()
        path = self.root / "price_models.joblib"
        alternative = DummyRegressor(strategy="constant", constant=9000.0).fit(
            pd.DataFrame([build_features(CAR, 2024)], columns=FEATURES), [9000.0])
        pipelines = {"TEST FIXTURE": bundle["pipeline"], "ALT MODEL": alternative}
        joblib.dump({
            "best_model": "TEST FIXTURE", "current_year": 2024, "data_period": "TEST ONLY",
            "known_categories": bundle["known_categories"],
            "models": {name: {"pipeline": pipelines[name], "metrics": {"MAE_EUR": 1500.0}} for name in names},
        }, path)
        return path

    def test_any_saved_model_can_be_chosen_and_the_best_stays_default(self):
        self.model_path = self.root / "best_price_model.joblib"
        joblib.dump(fixture_bundle(), self.model_path)
        self.all_models()
        with self.client() as client:
            models = client.get("/api/metadata").json()["model"]["models"]
            self.assertEqual({m["name"]: m["default"] for m in models}, {"TEST FIXTURE": True, "ALT MODEL": False})
            default = client.post("/api/predict", json=CAR).json()
            chosen = client.post("/api/predict", json={**CAR, "model_name": "ALT MODEL"}).json()
            unknown = client.post("/api/predict", json={**CAR, "model_name": "NU EXISTA"})
        self.assertEqual((default["model"]["model_name"], default["price_eur"]), ("TEST FIXTURE", 15000.0))
        self.assertEqual((chosen["model"]["model_name"], chosen["price_eur"]), ("ALT MODEL", 9000.0))
        self.assertEqual(chosen["model"]["metrics"]["MAE_EUR"], 1500.0)
        self.assertEqual(unknown.status_code, 422)
        self.assertIn("model_name", unknown.json()["error"]["fields"])

    def test_broken_all_models_file_keeps_only_the_default_model(self):
        self.model_path = self.root / "best_price_model.joblib"
        joblib.dump(fixture_bundle(), self.model_path)
        (self.root / "price_models.joblib").write_bytes(b"not a joblib file")
        with self.client() as client:
            models = client.get("/api/metadata").json()["model"]["models"]
            self.assertEqual([m["name"] for m in models], ["TEST FIXTURE"])
            self.assertEqual(client.post("/api/predict", json=CAR).status_code, 200)

    def test_featured_models_have_a_daily_series(self):
        with patch("src.web_data.FEATURED_MIN_LISTINGS", 1), self.client() as client:
            items = client.get("/api/featured?count=4").json()["items"]
            self.assertEqual(client.get("/api/featured?count=9").status_code, 422)
        self.assertEqual(len(items), 1)
        self.assertEqual((items[0]["make"], items[0]["model_family"], items[0]["total"]), ("BMW", "Seria 3", 1))
        self.assertEqual(items[0]["series"][0]["median_price_eur"], 15000.0)

    def add_model(self, model, days, count):
        """``days`` maps a day to (price factor, first car, last car): years 2010-2019, newer = dearer."""
        with sqlite3.connect(self.db) as conn:
            for number in range(count):
                conn.execute("""INSERT INTO listings
                    (source,listing_id,title,make,model_family,year,mileage_km,fuel,region,seller_type,first_seen,last_seen)
                    VALUES ('autovit',?,'x','Dacia',?,?,?,'diesel','Cluj','PrivateSeller','2026-11-01','2026-12-12')""",
                    (f"{model}-{number}", model, 2010 + number * 10 // count, 150000 + 7919 * number % 50000))
                for day, (factor, start, stop) in days.items():
                    if start <= number < stop:
                        noise = 1 + (number * 37 % 11 - 5) / 200
                        price = 5000 * 1.15 ** (number * 10 // count) * factor * noise
                        conn.execute("""INSERT INTO snapshots(source,listing_id,scraped_at,price,currency)
                            VALUES ('autovit',?,?,?,'EUR')""", (f"{model}-{number}", day + "T10:00:00Z", price))

    def test_trends_measure_the_same_kind_of_car(self):
        first, last = "2026-11-05", "2026-12-12"
        self.add_model("Duster", {first: (1, 0, 80), last: (0.9, 0, 80)}, 80)
        self.add_model("Logan", {first: (1, 0, 80), last: (1.05, 0, 80)}, 80)
        # Prices do not move, but the older cars leave and newer ones arrive.
        self.add_model("Mixer", {first: (1, 0, 70), last: (1, 30, 100)}, 100)
        self.add_model("Spring", {first: (1, 0, 3), last: (0.5, 0, 3)}, 3)
        # A partial collection must not become the reference price.
        self.add_model("Jogger", {"2026-10-20": (3, 0, 20), first: (1, 0, 20), last: (1, 0, 20)}, 20)
        with self.client() as client:
            get = lambda query="": client.get("/api/trends" + query).json()
            names = lambda body: [item["model_family"] for item in body["items"]]
            self.assertEqual(names(get()), ["Duster", "Logan", "Mixer"])
            self.assertEqual(names(get("?make=Dacia")), ["Duster", "Jogger", "Logan", "Mixer", "Spring"])
            self.assertEqual(names(get("?order=variation"))[0], "Duster")
            self.assertEqual(names(get("?order=down"))[0], "Duster")
            self.assertEqual(names(get("?order=up"))[0], "Logan")
            self.assertEqual((len(get("?limit=1")["items"]), get("?limit=1")["total"]), (1, 3))
            self.assertEqual(names(get("?limit=2&page=2")), ["Mixer"])
            self.assertEqual((get("?limit=2&page=99")["page"], names(get("?limit=2&page=99"))), (2, ["Mixer"]))
            # A search lists every matching model, even those with few listings.
            self.assertEqual(names(get("?q=sp")), ["Spring"])
            self.assertEqual(names(get("?q=dacia%20d")), ["Duster"])
            self.assertEqual(names(get("?q=%20")), ["Duster", "Logan", "Mixer"])
            self.assertEqual(names(get("?make=Dacia&q=xyz")), [])
            dacia = {item["model_family"]: item for item in get("?make=Dacia")["items"]}
            self.assertEqual(len(dacia), 5)
            self.assertAlmostEqual(dacia["Duster"]["change_pct"], -10, delta=0.5)
            self.assertAlmostEqual(dacia["Logan"]["change_pct"], 5, delta=0.5)
            self.assertEqual(dacia["Duster"]["same_cars"], {"count": 80, "cheaper": 80, "dearer": 0})
            self.assertEqual([change["date"] for change in dacia["Duster"]["changes"]], [first])
            mixer = dacia["Mixer"]
            medians = [point["median_price_eur"] for point in mixer["series"]]
            self.assertGreater(medians[1] / medians[0], 1.3)
            self.assertLess(abs(mixer["change_pct"]), 2)
            self.assertFalse(mixer["clear"])
            self.assertIsNone(dacia["Spring"]["change_pct"])
            self.assertEqual([point["date"] for point in dacia["Jogger"]["series"]], [first, last])
            self.assertFalse(dacia["Jogger"]["reliable"])
            self.assertEqual(client.get("/api/trends?order=nope").status_code, 422)
            explored = client.get("/api/explore?make=Dacia&model_family=Duster").json()["trend"]
            self.assertAlmostEqual(explored["change_pct"], dacia["Duster"]["change_pct"])
            self.assertIsNone(client.get("/api/explore?make=Dacia").json()["trend"])

    def test_change_can_be_measured_from_any_earlier_day(self):
        days = {"2026-11-05": (1, 0, 80), "2026-11-18": (0.8, 0, 80), "2026-12-12": (0.9, 0, 80)}
        self.add_model("Duster", days, 80)
        with self.client() as client:
            trend = client.get("/api/explore?make=Dacia&model_family=Duster").json()["trend"]
        self.assertEqual([change["date"] for change in trend["changes"]], ["2026-11-05", "2026-11-18"])
        self.assertAlmostEqual(trend["changes"][0]["change_pct"], -10, delta=0.5)
        self.assertAlmostEqual(trend["changes"][1]["change_pct"], 12.5, delta=0.5)
        self.assertTrue(all(change["clear"] for change in trend["changes"]))
        self.assertEqual(trend["change_pct"], trend["changes"][0]["change_pct"])

    def test_similar_listings_endpoint(self):
        self.add_model("Duster", {"2026-12-12": (1, 0, 10)}, 10)
        with self.client() as client:
            car = "?make=Dacia&model_family=Duster&fuel=petrol&year=2020&mileage_km=50000"
            self.assertEqual(client.get("/api/similar" + car).status_code, 200)
            self.assertLessEqual(len(client.get("/api/similar" + car + "&limit=2").json()["items"]), 2)
            self.assertEqual(client.get("/api/similar?make=Dacia").status_code, 422)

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
        with self.client() as client, patch("src.web_api.predict_car_mix", side_effect=ValueError("secret/path")):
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
