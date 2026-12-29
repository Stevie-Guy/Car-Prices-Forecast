"""Isolated stdlib-only tests; never open or modify the repository database.

Run: python3 -B -m unittest discover -s tests -p 'test_web_data.py' -v
"""

import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from src.normalize_data import LISTINGS_SQL, SNAPSHOTS_SQL
from src.web_data import MarketData


LISTING_FIELDS = {
    "source", "listing_id", "title", "make", "model_family", "year", "mileage_km",
    "fuel", "region", "seller_type", "engine_cc", "power_hp", "vat", "price_eur",
    "scraped_at", "url",
}
PRIVATE_VALUE = "DO_NOT_EXPOSE_PRIVATE_DATA"
DAY_ONE = "2026-10-20"
DAY_TWO = "2026-11-05"
DAY_THREE = "2026-12-12"


class DatabaseCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        # URI metacharacters/spaces must not accidentally become connection options.
        self.path = Path(self.temp.name) / "market data ?#.db"
        self.conn = sqlite3.connect(self.path)
        self.addCleanup(self.conn.close)
        self.conn.execute(LISTINGS_SQL)
        self.conn.execute(SNAPSHOTS_SQL)
        self.conn.execute(
            "CREATE INDEX idx_snapshot_listing ON snapshots (source, listing_id, scraped_at)"
        )
        self.conn.commit()
        self.market = MarketData(self.path)

    def listing(self, listing_id, source="autovit", **changes):
        values = {
            "source": source, "listing_id": listing_id, "title": f"Car {listing_id}",
            "make": "BMW", "model_family": "Seria 3", "year": 2020,
            "mileage_km": 50_000, "fuel": "diesel", "region": "Cluj",
            "seller_type": "professional", "engine_cc": 1995, "power_hp": 190,
            "vat": 1, "first_seen": DAY_ONE, "last_seen": DAY_THREE,
            "seller_id": PRIVATE_VALUE, "seller_name": PRIVATE_VALUE,
            "short_description": PRIVATE_VALUE, "url": PRIVATE_VALUE,
        }
        values.update(changes)
        self.conn.execute(
            f"INSERT INTO listings ({','.join(values)}) VALUES ({','.join('?' for _ in values)})",
            list(values.values()),
        )
        self.conn.commit()

    def snapshot(self, listing_id, price, currency="EUR", source="autovit", at=None):
        result = self.conn.execute(
            "INSERT INTO snapshots (source, listing_id, scraped_at, price, currency, search_url) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (source, listing_id, at or DAY_ONE + "T08:00:00Z", price, currency, PRIVATE_VALUE),
        )
        self.conn.commit()
        return result.lastrowid

    def one(self, listing_id, price=10_000, **attributes):
        self.listing(listing_id, **attributes)
        self.snapshot(listing_id, price, source=attributes.get("source", "autovit"))

    def populate(self):
        self.listing("shared")
        self.listing(
            "shared", source="autoro", make="Dacia", model_family="Logan", year=2019,
            fuel="petrol", region="București", mileage_km=None, engine_cc=None,
            power_hp=None, vat=0, seller_type="private",
        )
        self.listing("third", model_family="Seria 5", year=2010)
        self.snapshot("shared", 8000, at=DAY_ONE + "T08:00:00Z")
        self.snapshot("shared", 10_000, at=DAY_ONE + "T10:00:00Z")
        # Equal timestamp: greater snapshots.id wins, not maximum/minimum price.
        self.snapshot("shared", 11_000, at=DAY_ONE + "T10:00:00Z")
        self.snapshot("shared", 200_000, at=DAY_ONE + "T11:00:00Z")
        # Lexically later than 09:30Z, but chronologically earlier (08:00Z).
        self.snapshot("shared", 49_700, " lei ", at=DAY_TWO + "T10:00:00+02:00")
        self.snapshot("shared", 12_000, at=DAY_TWO + "T09:30:00Z")
        self.snapshot("shared", "not a number", at=DAY_TWO + "T12:00:00Z")
        # A whole later day containing only bad data must not appear in the chart/history.
        self.snapshot("shared", float("inf"), at=DAY_THREE + "T12:00:00Z")
        self.snapshot("shared", 4000, source="autoro")
        self.snapshot("shared", 24_850, "RON", source="autoro", at=DAY_TWO + "T09:00:00Z")
        self.snapshot("third", 15_000, "EURO")


class HealthAndMetadataTests(DatabaseCase):
    def test_empty_database_has_exact_contracts(self):
        self.assertEqual(set(self.market.health()), {"available", "message"})
        self.assertTrue(self.market.health()["available"])
        self.assertEqual(self.market.metadata(), {
            "total_listings": 0, "total_snapshots": 0, "start_date": None,
            "end_date": None, "collection_days": [], "sources": [],
        })
        self.assertEqual(self.market.categories(), {
            "make": [], "model_family": [], "fuel": [], "region": [],
            "seller_type": [], "vat": [], "models_by_make": {},
        })
        result = self.market.explore(page=999)
        self.assertEqual(set(result), {"items", "total", "page", "page_size", "series", "trend", "policy"})
        self.assertIsNone(result["trend"])
        self.assertEqual((result["items"], result["series"], result["total"], result["page"]), ([], [], 0, 1))
        self.assertIsNone(self.market.listing_history("autovit", "missing"))

    def test_metadata_is_raw_counts_not_the_filtered_population(self):
        self.populate()
        self.listing("invalid-year", year=1700)
        self.snapshot("invalid-year", 1, at="not a date")
        self.assertEqual(self.market.metadata(), {
            "total_listings": 4, "total_snapshots": 12,
            "start_date": DAY_ONE, "end_date": DAY_THREE,
            "collection_days": [DAY_ONE, DAY_TWO, DAY_THREE],
            "sources": [{"source": "autoro", "count": 1}, {"source": "autovit", "count": 3}],
        })
        self.assertEqual(self.market.explore()["total"], 3)

    def test_missing_database_is_not_created_and_methods_raise_sqlite_errors(self):
        path = Path(self.temp.name) / "not-created.db"
        market = MarketData(path)
        self.assertFalse(market.health()["available"])
        self.assertIsInstance(market.health()["message"], str)
        self.assertNotIn(str(path), market.health()["message"])
        for action in (market.metadata, market.categories, market.explore,
                       lambda: market.listing_history("a", "b")):
            with self.subTest(action=action):
                with self.assertRaises(sqlite3.Error):
                    action()
        self.assertFalse(path.exists())

    def test_broken_database_and_incomplete_schema_are_safe_for_health(self):
        corrupt_path = Path(self.temp.name) / "broken.db"
        corrupt_path.write_bytes(b"not a sqlite database")
        corrupt = MarketData(corrupt_path)
        self.assertFalse(corrupt.health()["available"])
        with self.assertRaises(sqlite3.Error):
            corrupt.metadata()
        self.conn.execute("DROP TABLE snapshots")
        self.conn.commit()
        self.assertFalse(self.market.health()["available"])
        with self.assertRaises(sqlite3.Error):
            self.market.explore()

    def test_schema_check_detects_missing_public_columns_even_when_empty(self):
        self.conn.execute("ALTER TABLE listings DROP COLUMN power_hp")
        self.conn.commit()
        self.assertFalse(self.market.health()["available"])

    def test_static_cache_is_defensive_and_invalidates_on_database_changes(self):
        metadata = self.market.metadata()
        categories = self.market.categories()
        metadata["total_listings"] = 999
        metadata["sources"].append({"source": "invented", "count": 1})
        categories["make"].append("invented")
        categories["models_by_make"]["invented"] = ["fake"]
        self.assertEqual(self.market.metadata()["total_listings"], 0)
        self.assertEqual(self.market.metadata()["sources"], [])
        self.assertEqual(self.market.categories()["make"], [])
        self.assertEqual(self.market.categories()["models_by_make"], {})
        self.one("new")
        self.assertEqual(self.market.metadata()["total_listings"], 1)
        self.assertEqual(self.market.categories()["make"], ["BMW"])

    def test_static_cache_invalidates_on_wal_changes(self):
        self.conn.execute("PRAGMA journal_mode=WAL").fetchall()
        # A writer creates WAL/SHM before read-only readers on the system SQLite.
        self.one("wal-initial")
        self.assertEqual(self.market.metadata()["total_listings"], 1)
        self.assertEqual(self.market.categories()["make"], ["BMW"])
        original_mtime = self.path.stat().st_mtime_ns
        self.one("wal-new", make="Dacia")
        self.assertEqual(self.path.stat().st_mtime_ns, original_mtime)
        self.assertEqual(self.market.metadata()["total_listings"], 2)
        self.assertEqual(self.market.categories()["make"], ["BMW", "Dacia"])

    def test_by_year_uses_the_last_collection_and_skips_rare_years(self):
        for index in range(20):
            year = 2015 if index < 10 else 2018
            self.listing(f"y{index}", year=year)
            self.snapshot(f"y{index}", 50_000, at=DAY_ONE + "T08:00:00Z")
            self.snapshot(f"y{index}", (index % 10 + 1) * 1000 + (year - 2015) * 1000, at=DAY_TWO + "T08:00:00Z")
        for index in range(9):
            self.one(f"rare{index}", year=2020)
            self.snapshot(f"rare{index}", 9000, at=DAY_TWO + "T08:00:00Z")
        trend = self.market.explore(make="BMW", model_family="Seria 3")["trend"]
        self.assertEqual([(p["year"], p["median_price_eur"], p["listing_count"]) for p in trend["by_year"]],
                         [(2015, 5500, 10), (2018, 8500, 10)])
        self.assertAlmostEqual(trend["by_year"][0]["low_eur"], 1900)
        self.assertAlmostEqual(trend["by_year"][0]["high_eur"], 9100)
        only = self.market.explore(make="BMW", model_family="Seria 3", year_min=2018)["trend"]
        self.assertEqual([p["year"] for p in only["by_year"]], [2018])
        self.assertIsNone(self.market.explore(make="BMW")["trend"])

    def test_median_power_ignores_listings_without_it(self):
        for listing_id, power in (("a", 100), ("b", 150), ("c", 190), ("d", None)):
            self.one(listing_id, power_hp=power)
        trend = self.market.explore(make="BMW", model_family="Seria 3")["trend"]
        self.assertEqual(trend["median_power_hp"], 150)
        self.conn.execute("UPDATE listings SET power_hp = NULL")
        self.conn.commit()
        self.assertIsNone(self.market.explore(make="BMW", model_family="Seria 3")["trend"]["median_power_hp"])

    def test_vat_categories_follow_training_presence_with_null_as_no(self):
        self.assertEqual(self.market.categories()["vat"], [])
        self.one("yes-only", vat=1)
        self.assertEqual(self.market.categories()["vat"], ["yes"])
        self.assertEqual(self.market.listing_history("autovit", "yes-only")["listing"]["vat"], 1)
        self.one("null-is-no", vat=None)
        self.assertEqual(self.market.categories()["vat"], ["yes", "no"])
        self.assertIsNone(self.market.listing_history("autovit", "null-is-no")["listing"]["vat"])
        self.conn.execute("DELETE FROM snapshots WHERE listing_id = 'yes-only'")
        self.conn.execute("DELETE FROM listings WHERE listing_id = 'yes-only'")
        self.conn.commit()
        self.assertEqual(self.market.categories()["vat"], ["no"])

    def test_categories_are_actual_nonempty_strings_and_include_raw_outliers(self):
        self.populate()
        self.listing("raw-only", make="Outlier Make", model_family="Only DB", year=1700)
        self.listing("blank", make=" ", model_family="", fuel=None, region="", seller_type=None, vat=None)
        self.listing("orphan-model", make=None, model_family="Unassigned")
        self.listing("whitespace", make="\t\n", model_family="\t", fuel="\n", region="\u00a0")
        result = self.market.categories()
        self.assertEqual(set(result), {
            "make", "model_family", "fuel", "region", "seller_type", "vat", "models_by_make",
        })
        self.assertEqual(result["make"], ["BMW", "Dacia", "Outlier Make"])
        self.assertEqual(result["model_family"], ["Logan", "Only DB", "Seria 3", "Seria 5", "Unassigned"])
        self.assertEqual(result["vat"], ["yes", "no"])
        self.assertEqual(result["models_by_make"], {
            "BMW": ["Seria 3", "Seria 5"], "Dacia": ["Logan"], "Outlier Make": ["Only DB"],
        })
        for key in ("make", "model_family", "fuel", "region", "seller_type", "vat"):
            self.assertTrue(all(isinstance(v, str) and v.strip() for v in result[key]))


class ObservationsTests(DatabaseCase):
    def test_daily_latest_valid_composite_identity_and_sql_median(self):
        self.populate()
        result = self.market.explore()
        self.assertEqual(result["total"], 3)
        self.assertEqual([(r["source"], r["listing_id"]) for r in result["items"]], [
            ("autovit", "shared"), ("autoro", "shared"), ("autovit", "third"),
        ])
        self.assertEqual([r["price_eur"] for r in result["items"]], [12_000, 5000, 15_000])
        self.assertEqual(result["series"], [
            {"date": DAY_ONE, "median_price_eur": 11_000, "listing_count": 3},
            {"date": DAY_TWO, "median_price_eur": 8500, "listing_count": 2},
        ])
        # This also verifies that duplicate snapshots do not increase daily listing_count.
        history = self.market.listing_history("autovit", "shared")
        self.assertEqual(set(history), {"listing", "history", "policy"})
        self.assertEqual({**history["listing"], "history": [
            {key: point[key] for key in ("date", "price_eur")} for point in history["history"]
        ]}, result["items"][0])
        self.assertEqual(history["history"], [
            {"date": DAY_ONE, "scraped_at": DAY_ONE + "T10:00:00Z", "price_eur": 11_000},
            {"date": DAY_TWO, "scraped_at": DAY_TWO + "T09:30:00Z", "price_eur": 12_000},
        ])
        other = self.market.listing_history("autoro", "shared")
        self.assertEqual([p["price_eur"] for p in other["history"]], [4000, 5000])
        self.assertEqual(other["listing"]["make"], "Dacia")

    def test_timestamp_tie_uses_greater_id_not_greater_price(self):
        self.one("tie", 10_000)
        self.snapshot("tie", 9000)
        self.snapshot("tie", -1)
        history = self.market.listing_history("autovit", "tie")
        self.assertEqual(history["listing"]["price_eur"], 9000)
        self.assertEqual(history["history"][0]["price_eur"], 9000)
        self.assertEqual(self.market.explore()["series"][0]["median_price_eur"], 9000)

    def test_day_buckets_are_utc_and_sorting_is_chronological(self):
        self.listing("timezone")
        self.snapshot("timezone", 6000, at="2026-10-21T00:30:00+02:00")  # Oct 20 UTC
        self.snapshot("timezone", 7000, at="2026-10-20T23:00:00Z")
        self.snapshot("timezone", 8000, at="2026-10-20T23:30:00-02:00")  # Oct 21 UTC
        history = self.market.listing_history("autovit", "timezone")
        self.assertEqual([p["date"] for p in history["history"]], [DAY_ONE, "2026-10-21"])
        self.assertEqual([p["price_eur"] for p in history["history"]], [7000, 8000])
        self.assertEqual(self.market.metadata()["collection_days"], [DAY_ONE, "2026-10-21"])

    def test_currency_aliases_and_inclusive_eur_bounds(self):
        valid = [
            ("eur", 500, 500), (" EURO ", 150_000, 150_000), ("€", 8000, 8000),
            (" ron ", 2485, 500), ("lei", 745_500, 150_000),
            ("EUR", "10000.25", 10_000.25), ("EUR", " 1e4 ", 10_000),
        ]
        for i, (currency, price, expected) in enumerate(valid):
            name = str(i)
            self.listing(name)
            self.snapshot(name, price, currency)
            self.assertAlmostEqual(
                self.market.listing_history("autovit", name)["listing"]["price_eur"], expected,
            )
        self.assertEqual(self.market.explore()["total"], len(valid))

    def test_invalid_prices_currencies_and_dates_never_enter_any_price_response(self):
        bad_prices = [None, "", "oops", "500oops", "10,000", "1_000", "NaN", "Infinity",
                      float("nan"), float("inf"), -float("inf"), 0, -20, 499.99, 150_000.01,
                      b"10000", "1e999"]
        for i, price in enumerate(bad_prices):
            with self.subTest(price=price):
                name = f"bad-price-{i}"
                self.one(name, price)
                self.assertIsNone(self.market.listing_history("autovit", name))
        for i, currency in enumerate((None, "", "USD", "EUR; DROP TABLE listings;--")):
            self.listing(f"bad-currency-{i}")
            self.snapshot(f"bad-currency-{i}", 10_000, currency)
        for i, date in enumerate(("not a date", "2026-99-99", "Infinity")):
            self.listing(f"bad-date-{i}")
            self.snapshot(f"bad-date-{i}", 10_000, at=date)
        self.listing("below-ron")
        self.snapshot("below-ron", 2484.99, "RON")
        self.one("good", 10_000)
        result = self.market.explore()
        self.assertEqual(result["total"], 1)
        self.assertEqual([r["listing_id"] for r in result["items"]], ["good"])
        self.assertEqual(result["series"], [
            {"date": DAY_ONE, "median_price_eur": 10_000, "listing_count": 1},
        ])
        json.dumps(result, allow_nan=False)

    def test_listing_attribute_training_ranges_and_missing_values(self):
        accepted = [
            {"year": 1990, "mileage_km": 0, "power_hp": 20, "engine_cc": 500},
            {"year": 2026, "mileage_km": 1_000_000, "power_hp": 1200, "engine_cc": 8000},
            {"mileage_km": None, "power_hp": None, "engine_cc": None},
            {"year": "2020", "mileage_km": "100000", "power_hp": "190", "engine_cc": "1995"},
        ]
        for i, attributes in enumerate(accepted):
            self.one(f"valid-{i}", **attributes)
        rejected = [
            {"year": None}, {"year": 1989}, {"year": 2027}, {"year": "year2020"},
            {"mileage_km": -1}, {"mileage_km": 1_000_001}, {"power_hp": 19},
            {"power_hp": 1201}, {"engine_cc": 499}, {"engine_cc": 8001},
            {"mileage_km": "oops"}, {"power_hp": float("inf")}, {"engine_cc": "Infinity"},
        ]
        for i, attributes in enumerate(rejected):
            name = f"invalid-{i}"
            self.one(name, **attributes)
            self.assertIsNone(self.market.listing_history("autovit", name))
        self.assertEqual(self.market.metadata()["total_listings"], len(accepted) + len(rejected))
        result = self.market.explore()
        self.assertEqual(result["total"], len(accepted))
        self.assertEqual(result["series"][0]["listing_count"], len(accepted))
        self.assertEqual({r["listing_id"] for r in result["items"]}, {f"valid-{i}" for i in range(4)})

    def test_one_point_and_no_snapshots(self):
        self.listing("unobserved")
        self.one("observed", 8123.45)
        self.assertIsNone(self.market.listing_history("autovit", "unobserved"))
        history = self.market.listing_history("autovit", "observed")
        self.assertEqual(len(history["history"]), 1)
        self.assertEqual(self.market.explore()["series"], [
            {"date": DAY_ONE, "median_price_eur": 8123.45, "listing_count": 1},
        ])

    def test_policy_explains_population_filters_and_fixed_conversion(self):
        self.populate()
        policy = self.market.explore(make="BMW", year_min=2015)["policy"]
        self.assertEqual(set(policy), {
            "min_price_eur", "max_price_eur", "ron_per_eur", "daily_rule", "population", "notes",
        })
        self.assertEqual((policy["min_price_eur"], policy["max_price_eur"], policy["ron_per_eur"]), (500, 150_000, 4.97))
        self.assertIn("UTC", policy["daily_rule"])
        self.assertIn("id DESC", policy["daily_rule"])
        self.assertIn("source, listing_id", policy["population"])
        self.assertTrue(all(isinstance(note, str) for note in policy["notes"]))
        notes = " ".join(policy["notes"])
        for word in ("1990", "2026", "istoric", "cauzal", "BMW", "2015"):
            self.assertIn(word, notes)


class ModelSearchTests(unittest.TestCase):
    def test_prefix_of_the_name_or_of_any_word_ignoring_case_diacritics_and_spacing(self):
        from src.web_data import _model_matches
        cases = [
            ("Mercedes-Benz", "GLC", "gl", True), ("Mercedes-Benz", "GLS Maybach", "GL", True),
            ("Mercedes-Benz", "CLA", "gl", False), ("BMW", "Seria 3", "3", True),
            ("BMW", "Seria 3", "seria3", True), ("BMW", "Seria 3", "bmw seria", True),
            ("Volkswagen", "e-Golf", "golf", True), ("Volkswagen", "Golf", "olf", False),
            ("Dacia", "Logan", "LÓG", True),
        ]
        for make, model, query, expected in cases:
            with self.subTest(model=model, query=query):
                self.assertEqual(_model_matches(make, model, query), expected)


class SelectionAndSafetyTests(DatabaseCase):
    def test_filters_are_combined_and_apply_to_counts_table_and_full_series(self):
        self.populate()
        cases = [
            ({"make": "BMW"}, 2, [2, 1]),
            ({"model_family": "Logan"}, 1, [1, 1]),
            ({"fuel": "petrol"}, 1, [1, 1]),
            ({"region": "București"}, 1, [1, 1]),
            ({"source": "autoro"}, 1, [1, 1]),
            ({"year_min": 2020, "year_max": "2020"}, 1, [1, 1]),
            ({"make": "BMW", "model_family": "Seria 3", "fuel": "diesel",
              "region": "Cluj", "source": "autovit", "year_min": 2015, "year_max": 2026}, 1, [1, 1]),
            ({"make": "Dacia", "fuel": "diesel"}, 0, []),
            ({"year_min": 2021}, 0, []),
            ({"year_min": 2021, "year_max": 2010}, 0, []),
        ]
        for filters, count, support in cases:
            with self.subTest(filters=filters):
                result = self.market.explore(**filters)
                self.assertEqual(result["total"], count)
                self.assertEqual(len(result["items"]), count)
                self.assertEqual([p["listing_count"] for p in result["series"]], support)
        paged = self.market.explore(make="BMW", page_size=1)
        self.assertEqual((paged["total"], len(paged["items"])), (2, 1))
        self.assertEqual(paged["series"], self.market.explore(make="BMW")["series"])
        self.assertEqual(self.market.explore(make="", source=" ")["total"], 3)

    def test_context_mix_keeps_the_most_frequent_combinations_and_normalizes(self):
        for i in range(6):
            self.listing(f"c{i}", region="Cluj", seller_type="PrivateSeller", vat=None)
        for i in range(3):
            self.listing(f"b{i}", region="Bucuresti", seller_type="ProfessionalSeller", vat=1)
        self.listing("r", region="Iasi", seller_type="PrivateSeller", vat=0)
        self.listing("x", region="Iasi", seller_type=None)  # unusable: no seller type
        mix = self.market.context_mix(coverage=0.85)
        self.assertEqual([(m["region"], m["seller_type"], m["vat"]) for m in mix],
                         [("Cluj", "PrivateSeller", "no"), ("Bucuresti", "ProfessionalSeller", "yes")])
        self.assertAlmostEqual(sum(m["weight"] for m in mix), 1.0)
        self.assertAlmostEqual(mix[0]["weight"], 6 / 9)
        self.assertEqual(len(self.market.context_mix(coverage=1.0)), 3)

    def test_supported_sorts_and_deterministic_ties(self):
        self.populate()
        expected = {
            "recent": [("autovit", "shared"), ("autoro", "shared"), ("autovit", "third")],
            "price_asc": [("autoro", "shared"), ("autovit", "shared"), ("autovit", "third")],
            "price_desc": [("autovit", "third"), ("autovit", "shared"), ("autoro", "shared")],
            "year_desc": [("autovit", "shared"), ("autoro", "shared"), ("autovit", "third")],
            "mileage_asc": [("autovit", "shared"), ("autovit", "third"), ("autoro", "shared")],
        }
        for sort, identities in expected.items():
            with self.subTest(sort=sort):
                result = self.market.explore(sort=sort)
                self.assertEqual([(r["source"], r["listing_id"]) for r in result["items"]], identities)
        self.one("a-tie", 15_000)
        self.one("z-tie", 15_000)
        tied = [r["listing_id"] for r in self.market.explore(sort="price_desc")["items"] if r["price_eur"] == 15_000]
        self.assertEqual(tied, ["a-tie", "third", "z-tie"])

    def test_similar_listings_are_ranked_by_distance_with_the_same_fuel_first(self):
        def add(listing_id, at=DAY_THREE, **attributes):
            self.listing(listing_id, **attributes)
            self.snapshot(listing_id, 10_000, at=at + "T08:00:00Z")
        add("far", mileage_km=200_000)
        add("near", mileage_km=60_000)
        add("gone", at=DAY_ONE)
        add("unknown", mileage_km=None, power_hp=None)
        add("petrol", fuel="petrol")
        add("old", year=2016)
        add("other", model_family="Seria 5")
        car = dict(make="BMW", model_family="Seria 3", fuel="diesel", year=2020, mileage_km=50_000, power_hp=190, engine_cc=1995)
        items = self.market.similar(**car)["items"]
        self.assertEqual([item["listing_id"] for item in items], ["near", "gone", "unknown", "far", "petrol"])
        self.assertEqual(set(items[0]), LISTING_FIELDS | {"history"})
        self.assertEqual(len(self.market.similar(**car, limit=2)["items"]), 2)
        self.assertEqual(self.market.similar(**{**car, "make": "Nimic"}), {"items": []})

    def test_pagination_clamps_and_preserves_full_selection_series(self):
        self.populate()
        first = self.market.explore(page=1, page_size=2)
        second = self.market.explore(page="2", page_size="2")
        self.assertEqual((first["total"], len(first["items"])), (3, 2))
        self.assertEqual((second["page"], second["page_size"], len(second["items"])), (2, 2, 1))
        self.assertEqual(first["series"], second["series"])
        self.assertEqual(self.market.explore(page=-10, page_size=-8)["page"], 1)
        self.assertEqual(self.market.explore(page_size=0)["page_size"], 1)
        self.assertEqual(self.market.explore(page_size=99999)["page_size"], 100)
        huge = self.market.explore(page=10**100, page_size=1)
        self.assertEqual((huge["page"], huge["items"][0]["listing_id"]), (3, "third"))
        for malformed in (None, "", "oops", "1;DROP TABLE listings", 1.5, float("nan"),
                          float("inf"), {}, [], True, "9" * 5000):
            with self.subTest(malformed=str(malformed)[:40]):
                result = self.market.explore(page=malformed, page_size=malformed)
                self.assertEqual((result["page"], result["page_size"]), (1, 20))

    def test_page_size_is_bounded_even_with_many_listings(self):
        for i in range(105):
            self.one(f"many-{i:03}")
        result = self.market.explore(page_size=1_000_000)
        self.assertEqual((result["page_size"], result["total"], len(result["items"])), (100, 105, 100))
        last = self.market.explore(page=2, page_size=100)
        self.assertEqual(len(last["items"]), 5)
        self.assertEqual(last["series"][0]["listing_count"], 105)

    def test_year_validation_and_extreme_bounds_do_not_overflow_sqlite(self):
        self.one("year")
        self.assertEqual(self.market.explore(year_min=-(10**100), year_max=10**100)["total"], 1)
        self.assertEqual(self.market.explore(year_min=10**100)["total"], 0)
        self.assertEqual(self.market.explore(year_max=-(10**100))["total"], 0)
        for value in ("2020 OR 1=1", 2020.5, float("inf"), {}, True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.market.explore(year_min=value)
        with self.assertRaises(ValueError):
            self.market.explore(make=["BMW"])

    def test_injection_is_literal_and_unknown_sort_is_safe(self):
        self.populate()
        attack = "x' OR 1=1; DROP TABLE listings;--"
        self.one(attack, source=attack, make=attack, model_family=attack, fuel=attack, region=attack)
        for field in ("make", "model_family", "fuel", "region", "source"):
            result = self.market.explore(**{field: attack})
            self.assertEqual((result["total"], result["items"][0]["listing_id"]), (1, attack))
            self.assertEqual(self.market.explore(**{field: "' OR 1=1 --"})["total"], 0)
        self.assertEqual(self.market.listing_history(attack, attack)["listing"]["source"], attack)
        self.assertIsNone(self.market.listing_history("' OR 1=1 --", "shared"))
        baseline = self.market.explore()["items"]
        for bad_sort in (attack, "price_eur DESC; DROP TABLE listings", [], None):
            self.assertEqual(self.market.explore(sort=bad_sort)["items"], baseline)
        self.assertTrue(self.market.health()["available"])
        self.assertEqual(self.market.metadata()["total_listings"], 4)

    def test_history_requires_both_nonblank_identity_components(self):
        self.populate()
        for source, listing_id in ((None, "shared"), ("autovit", None), ("", "shared"),
                                   ("autovit", " "), ("not-a-source", "shared")):
            with self.subTest(source=source, listing_id=listing_id):
                self.assertIsNone(self.market.listing_history(source, listing_id))

    def test_no_private_fields_and_strict_json_serialization(self):
        self.populate()
        result = self.market.explore()
        for row in result["items"]:
            self.assertEqual(set(row), LISTING_FIELDS | {"history"})
        for source in ("autovit", "autoro"):
            detail = self.market.listing_history(source, "shared")
            self.assertEqual(set(detail["listing"]), LISTING_FIELDS)
            for row in detail["history"]:
                self.assertEqual(set(row), {"date", "scraped_at", "price_eur"})
            self.assertNotIn(PRIVATE_VALUE, json.dumps(detail, allow_nan=False))
        for point in result["series"]:
            self.assertEqual(set(point), {"date", "median_price_eur", "listing_count"})
        self.assertNotIn(PRIVATE_VALUE, json.dumps(result, allow_nan=False))
        self.assertNotIn(PRIVATE_VALUE, json.dumps(self.market.metadata()))
        self.assertNotIn(PRIVATE_VALUE, json.dumps(self.market.categories()))

    def test_only_static_data_are_cached_not_dynamic_explorations_or_histories(self):
        self.one("changing")
        self.assertEqual(self.market.explore()["items"][0]["price_eur"], 10_000)
        self.assertEqual(self.market.listing_history("autovit", "changing")["listing"]["price_eur"], 10_000)
        self.snapshot("changing", 9000, at=DAY_TWO + "T08:00:00Z")
        self.assertEqual(self.market.explore()["items"][0]["price_eur"], 9000)
        self.assertEqual(len(self.market.listing_history("autovit", "changing")["history"]), 2)
        for i in range(20):
            self.market.explore(make=f"unused-{i}")
        self.assertLessEqual(len(self.market._static_cache), 2)

    def test_normalized_numeric_rows_do_not_call_the_python_number_parser(self):
        self.one("native-number")
        with patch("src.web_data._number", side_effect=AssertionError("unexpected parser call")) as parser:
            result = self.market.explore()
            self.assertEqual(result["total"], 1)
            self.assertEqual(self.market.listing_history("autovit", "native-number")["listing"]["price_eur"], 10_000)
            parser.assert_not_called()

    def test_connections_are_read_only_query_only_and_database_bytes_unchanged(self):
        self.populate()
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        original_connect = sqlite3.connect
        opened = []

        def read_only_connect(database, *args, **kwargs):
            self.assertIn("?mode=ro", database)
            self.assertTrue(kwargs.get("uri"))
            connection = original_connect(database, *args, **kwargs)
            opened.append(connection)
            return connection

        with patch("src.web_data.sqlite3.connect", side_effect=read_only_connect):
            self.market.health()
            self.market.metadata()
            self.market.categories()
            self.market.explore(page_size=1)
            self.market.listing_history("autovit", "shared")
            with self.market._connection() as conn:
                self.assertEqual(conn.execute("PRAGMA query_only").fetchone()[0], 1)
                with self.assertRaises(sqlite3.OperationalError):
                    conn.execute("DELETE FROM listings")
                # Read-only URI remains a second independent guard if the PRAGMA is removed.
                conn.execute("PRAGMA query_only=OFF")
                with self.assertRaises(sqlite3.OperationalError):
                    conn.execute("DELETE FROM listings")
        self.assertGreaterEqual(len(opened), 6)
        for connection in opened:
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before)
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()), [self.path.name])


if __name__ == "__main__":
    unittest.main()
