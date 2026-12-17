"""Teste pentru src/deduplicate.py (fara retea, pe o baza SQLite temporara)."""
import contextlib
import io
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import deduplicate as dd  # noqa: E402


def car(source, listing_id="1", prices=(10000,), **changes):
    base = dict(source=source, listing_id=listing_id, url=f"http://{source}/{listing_id}", title="Skoda Octavia",
                short_description=None, make="Skoda", model_family="Octavia", year=2018, mileage_km=161387,
                fuel="diesel", engine_cc=1968, power_hp=150, region="Cluj")
    return {**base, **changes, "prices": set(prices)}


class MatchingTests(unittest.TestCase):
    def matches(self, autovit=None, autoro=None):
        return bool(dd.find_duplicates([car("autovit", **(autovit or {})), car("autoro", **(autoro or {}))]))

    def test_same_car(self):
        self.assertTrue(self.matches())

    def test_key_fields_must_be_equal(self):
        for change in ({"year": 2017}, {"mileage_km": 161388}, {"region": "Iasi"}, {"model_family": "Superb"}):
            self.assertFalse(self.matches(autoro=change), change)

    def test_bucuresti_ilfov_are_one_region(self):
        self.assertTrue(self.matches({"region": "Bucuresti"}, {"region": "Ilfov"}))

    def test_price_matters_only_for_round_mileage(self):
        self.assertTrue(self.matches(autoro={"prices": (14000,)}))
        self.assertFalse(self.matches({"mileage_km": 200000}, {"mileage_km": 200000, "prices": (14000,)}))
        self.assertTrue(self.matches({"mileage_km": 200000}, {"mileage_km": 200000, "prices": (11000,)}))

    def test_any_snapshot_price_can_match(self):
        self.assertTrue(self.matches({"mileage_km": 200000, "prices": (14000, 10000)}, {"mileage_km": 200000}))

    def test_round_mileage_without_price_is_not_enough(self):
        self.assertFalse(self.matches({"mileage_km": 200000}, {"mileage_km": 200000, "prices": ()}))

    def test_new_cars_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = make_db(Path(tmp) / "t.db", [car("autovit", mileage_km=5), car("autoro", mileage_km=5)])
            with contextlib.closing(sqlite3.connect(db)) as conn:
                self.assertEqual(dd.load_listings(conn), [])

    def test_spec_conflicts(self):
        for change in ({"fuel": "petrol"}, {"power_hp": 190}, {"engine_cc": 1598}):
            self.assertFalse(self.matches(autoro=change), change)
        self.assertTrue(self.matches(autoro={"power_hp": None, "engine_cc": None}))

    def test_power_from_description(self):
        self.assertFalse(self.matches(autoro={"power_hp": None, "short_description": "2.0 TDI 190 CP"}))
        self.assertTrue(self.matches(autoro={"power_hp": None, "short_description": "110 kw - 150 cp"}))

    def test_hybrid_listed_as_petrol_or_other(self):
        self.assertTrue(dd.fuels_compatible("plugin-hybrid", "petrol"))
        self.assertTrue(dd.fuels_compatible("plugin-hybrid", "other"))
        self.assertFalse(dd.fuels_compatible("plugin-hybrid", "diesel"))

    def test_same_site_reposts_are_not_touched(self):
        self.assertEqual(dd.find_duplicates([car("autoro", "1"), car("autoro", "2")]), [])


def make_db(path, cars):
    cols = [c for c in cars[0] if c != "prices"]
    with contextlib.closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(f"CREATE TABLE listings ({', '.join(cols)})")
        conn.execute("CREATE TABLE snapshots (source, listing_id, price, currency)")
        for c in cars:
            conn.execute(f"INSERT INTO listings VALUES ({','.join('?' * len(cols))})", [c[k] for k in cols])
            for price in c["prices"]:
                conn.execute("INSERT INTO snapshots VALUES (?,?,?,'EUR')", (c["source"], c["listing_id"], price))
    return path


class MainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Acelasi listing_id "1" pe ambele site-uri: stergerea trebuie sa tina cont de sursa.
        self.db = make_db(Path(self.tmp.name) / "cars.db", [
            car("autovit", "1"), car("autoro", "1", prices=(10000, 9900)),
            car("autoro", "2"), car("autoro", "3", year=2010)])
        self.report = Path(self.tmp.name) / "r.csv"

    def run_main(self, *extra):
        with contextlib.redirect_stdout(io.StringIO()):
            dd.main(["--db", str(self.db), "--report", str(self.report), *extra])
        with contextlib.closing(sqlite3.connect(self.db)) as conn:
            return [set(conn.execute(f"SELECT source, listing_id FROM {t}")) for t in ("listings", "snapshots")]

    def test_dry_run_changes_nothing(self):
        listings, _ = self.run_main("--dry-run")
        self.assertEqual(len(listings), 4)
        self.assertFalse(self.report.exists())

    def test_delete_and_rerun(self):
        expected = {("autovit", "1"), ("autoro", "3")}
        self.assertEqual(self.run_main(), [expected, expected])
        report = self.report.read_text(encoding="utf-8-sig")
        self.assertEqual(len(report.splitlines()), 3)
        self.assertEqual(self.run_main(), [expected, expected])   # a doua rulare: nimic de sters
        self.assertEqual(self.report.read_text(encoding="utf-8-sig"), report)


if __name__ == "__main__":
    unittest.main()
