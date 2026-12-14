"""Teste pentru src/train_models.py si src/predict_price.py (pe o baza SQLite mica, temporara).

Rulare (din radacina repo-ului):
    python -m unittest discover tests -v
"""
import sqlite3
import tempfile
import unittest
import warnings
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src.predict_price import FUEL_OPTIONS, ask_choice, ask_int, match_category
from src.train_models import (
    CAT_FEATURES,
    EUR_TO_RON,
    MAX_DAYS_ON_MARKET,
    NUM_FEATURES,
    build_models,
    data_period,
    evaluate,
    fit_model,
    known_categories,
    load_data,
)

LISTING_COLS = ["source", "listing_id", "make", "model_family", "year", "mileage_km", "fuel",
                "engine_cc", "power_hp", "vat", "region", "seller_type", "created_at", "first_seen"]


def listing(listing_id, created_at="2026-11-01T00:00:00Z", vat=None, year=2018, **kw):
    base = dict(source="autovit", listing_id=listing_id, make="BMW", model_family="Seria 3",
                year=year, mileage_km=150_000, fuel="diesel", engine_cc=1995, power_hp=190,
                vat=vat, region="Cluj", seller_type="PrivateSeller", created_at=created_at,
                first_seen="2026-11-20T00:00:00+00:00")
    base.update(kw)
    return base


def make_db(path: Path, listings: list[dict], snapshots: list[tuple]):
    conn = sqlite3.connect(path)
    conn.execute(f"CREATE TABLE listings ({', '.join(LISTING_COLS)})")
    conn.execute("CREATE TABLE snapshots (source, listing_id, scraped_at, price, currency)")
    conn.executemany(
        f"INSERT INTO listings VALUES ({', '.join('?' * len(LISTING_COLS))})",
        [tuple(row[c] for c in LISTING_COLS) for row in listings],
    )
    conn.executemany("INSERT INTO snapshots VALUES (?, ?, ?, ?, ?)", snapshots)
    conn.commit()
    conn.close()


class LoadDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        db = Path(cls.tmp.name) / "cars.db"
        listings = [
            listing("eur_multi", created_at="2026-11-01T00:00:00Z", vat=1),
            listing("ron", created_at="1970-01-01T00:00:00Z", vat=0),
            listing("old", created_at="2017-01-01T00:00:00Z"),
            listing("usd"),
            listing("too_cheap"),
            listing("too_old_car", year=1980),
        ]
        snaps = [
            ("autovit", "eur_multi", "2026-11-11T00:00:00+00:00", 20_000, "EUR"),
            ("autovit", "eur_multi", "2026-11-21T00:00:00+00:00", 19_500, "EUR"),
            ("autovit", "ron", "2026-11-11T00:00:00+00:00", 49_700, "RON"),
            ("autovit", "old", "2026-11-11T00:00:00+00:00", 9_000, "EUR"),
            ("autovit", "usd", "2026-11-11T00:00:00+00:00", 10_000, "USD"),
            ("autovit", "too_cheap", "2026-11-11T00:00:00+00:00", 100, "EUR"),
            ("autovit", "too_old_car", "2026-11-11T00:00:00+00:00", 5_000, "EUR"),
        ]
        make_db(db, listings, snaps)
        with redirect_stdout(StringIO()):
            cls.df = load_data(db)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def rows(self, listing_id):
        return self.df[self.df["listing_id"] == listing_id]

    def test_filters_currency_and_outliers(self):
        self.assertEqual(sorted(self.df["listing_id"].unique()), ["eur_multi", "old", "ron"])

    def test_ron_converted_to_eur(self):
        self.assertAlmostEqual(self.rows("ron")["price"].iloc[0], 49_700 / EUR_TO_RON)

    def test_days_on_market_uses_created_at(self):
        days = sorted(self.rows("eur_multi")["days_on_market"])
        self.assertEqual(days, [10.0, 20.0])  # nu 0 / 1 cum ar fi fost din first_seen

    def test_days_on_market_invalid_and_capped(self):
        self.assertTrue(np.isnan(self.rows("ron")["days_on_market"].iloc[0]))  # 1970 -> NaN
        self.assertEqual(self.rows("old")["days_on_market"].iloc[0], MAX_DAYS_ON_MARKET)

    def test_vat_mapping(self):
        self.assertEqual(self.rows("eur_multi")["vat"].iloc[0], "yes")
        self.assertEqual(self.rows("ron")["vat"].iloc[0], "no")  # 0 -> no
        self.assertEqual(self.rows("old")["vat"].iloc[0], "no")  # NULL -> no

    def test_each_listing_has_total_weight_one(self):
        self.assertEqual(list(self.rows("eur_multi")["weight"]), [0.5, 0.5])
        totals = self.df.groupby("listing_key")["weight"].sum()
        np.testing.assert_allclose(totals, 1.0)

    def test_known_categories(self):
        cats = known_categories(self.df)
        self.assertEqual(cats["make"], ["BMW"])
        self.assertEqual(cats["models_by_make"], {"BMW": ["Seria 3"]})

    def test_data_period(self):
        self.assertEqual(data_period(self.df), "noi-noi 2026")


class EvaluateTests(unittest.TestCase):
    def test_unweighted(self):
        m = evaluate([1000, 2000], [1100, 1800])
        self.assertEqual(m["MAE_EUR"], 150.0)
        self.assertEqual(m["MAPE_pct"], 10.0)

    def test_weights_change_result(self):
        # al doilea exemplu are ponderea 3x -> MAE = (100*1 + 200*3) / 4 = 175
        self.assertEqual(evaluate([1000, 2000], [1100, 1800], [1, 3])["MAE_EUR"], 175.0)


class ModelsSmokeTest(unittest.TestCase):
    def test_all_models_fit_and_predict_with_weights(self):
        rng = np.random.default_rng(0)
        n = 300
        X = pd.DataFrame({
            "car_age": rng.integers(0, 20, n).astype(float),
            "mileage_km": rng.integers(0, 300_000, n).astype(float),
            "engine_cc": np.where(rng.random(n) < 0.2, np.nan, 1995.0),
            "power_hp": np.where(rng.random(n) < 0.2, np.nan, 150.0),
            "days_on_market": rng.integers(0, 100, n).astype(float),
            "make": rng.choice(["BMW", "Dacia"], n),
            "model_family": rng.choice(["Seria 3", "Logan"], n),
            "fuel": rng.choice(["diesel", "petrol"], n),
            "region": rng.choice(["Cluj", "Iasi"], n),
            "seller_type": "PrivateSeller",
            "vat": rng.choice(["yes", "no"], n),
        })[NUM_FEATURES + CAT_FEATURES]
        y = pd.Series(30_000 - 1_000 * X["car_age"] - 0.03 * X["mileage_km"])
        w = pd.Series(rng.choice([1.0, 0.5], n))
        unseen = X.head(2).assign(make="Marca Inexistenta", model_family="Model Inexistent")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for name, model in build_models().items():
                with self.subTest(model=name):
                    fit_model(model, X, y, w)
                    preds = model.predict(pd.concat([X.head(5), unseen]))
                    self.assertTrue(np.all(np.isfinite(preds)))
                    self.assertTrue(np.all(preds > 0))


class MatchCategoryTests(unittest.TestCase):
    KNOWN = ["BMW", "Volkswagen", "Dacia", "Mercedes-Benz"]

    def test_case_insensitive_match_returns_canonical(self):
        self.assertEqual(match_category("  bmw ", self.KNOWN), ("BMW", []))

    def test_typo_gives_suggestion(self):
        value, suggestions = match_category("Volkswagn", self.KNOWN)
        self.assertIsNone(value)
        self.assertIn("Volkswagen", suggestions)

    def test_unknown_without_suggestions(self):
        self.assertEqual(match_category("zzzz", self.KNOWN), (None, []))

    def test_number_suggests_series_first(self):
        value, suggestions = match_category("5", ["Seria 3", "Seria 5", "X5", "M5", "i5"])
        self.assertIsNone(value)
        self.assertEqual(suggestions[0], "Seria 5")
        self.assertIn("X5", suggestions)

    def test_prefix_suggestion(self):
        self.assertIn("Volkswagen", match_category("volks", self.KNOWN)[1])


class InputTests(unittest.TestCase):
    def run_input(self, func, answers, *args, **kwargs):
        with patch("builtins.input", side_effect=answers), patch("builtins.print"):
            return func(*args, **kwargs)

    def test_ask_int_accepts_thousand_separators(self):
        for typed in ["180.000", "180 000", "180,000"]:
            self.assertEqual(self.run_input(ask_int, [typed], "Rulaj", 1, 0, 1_000_000), 180_000)

    def test_ask_int_default_and_reprompt_on_invalid(self):
        self.assertEqual(self.run_input(ask_int, [""], "An", 2019, 1990, 2026), 2019)
        self.assertEqual(self.run_input(ask_int, ["abc", "1980", "2015"], "An", 2019, 1990, 2026), 2015)

    def test_ask_int_optional_enter_is_unknown(self):
        self.assertTrue(np.isnan(self.run_input(ask_int, [""], "CP", None, 20, 1200, optional=True)))

    def test_ask_choice_by_number_name_or_default(self):
        self.assertEqual(self.run_input(ask_choice, ["2"], "Combustibil", FUEL_OPTIONS), "petrol")
        self.assertEqual(self.run_input(ask_choice, ["motorina"], "Combustibil", FUEL_OPTIONS), "diesel")
        self.assertEqual(self.run_input(ask_choice, ["gpl"], "Combustibil", FUEL_OPTIONS), "petrol-lpg")
        self.assertEqual(self.run_input(ask_choice, ["", ], "Combustibil", FUEL_OPTIONS), "diesel")


if __name__ == "__main__":
    unittest.main()
