"""Teste baseline pentru src/enrich_autoro_details.py.

Fixture-urile din tests/fixtures/ sunt pagini reale de anunt Auto.ro, salvate
in decembrie 2026, deci testele nu fac cereri HTTP.

Rulare (din radacina repo-ului):
    python -m unittest discover tests -v
"""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.enrich_autoro_details import FIELDS_TO_FILL, fill_missing, main, parse_detail

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


class ParseDetailTests(unittest.TestCase):
    def test_ford_mondeo(self):
        values = parse_detail(load("autoro_ford_mondeo_3019636.html"))
        self.assertEqual(values["created_at"], "2018-07-19T00:00:00Z")
        self.assertEqual(values["engine_cc"], 2000)
        self.assertEqual(values["power_hp"], 120)
        self.assertIsNone(values["version"])            # pagina nu are "Versiune"
        self.assertIsNone(values["short_description"])  # pagina nu are descriere

    def test_peugeot_308_has_version(self):
        values = parse_detail(load("autoro_peugeot_308_3078192.html"))
        self.assertEqual(values["version"], "1.6")
        self.assertEqual(values["engine_cc"], 1560)
        self.assertEqual(values["power_hp"], 92)
        self.assertEqual(values["created_at"], "2021-04-23T00:00:00Z")

    def test_description_is_truncated_and_vin_removed(self):
        values = parse_detail(load("autoro_honda_crv_3087019.html"))
        description = values["short_description"]
        self.assertTrue(description.startswith("Honda CR-V / Executive"))
        self.assertTrue(description.endswith(" [...]"))
        self.assertLessEqual(len(description), 210)
        self.assertNotIn("SHSRE6700CU018750", description)  # VIN-ul din anunt

    def test_placeholder_power_is_ignored(self):
        # Pagina afiseaza "Putere: 1 CP / 0 KW", care nu e o valoare reala.
        values = parse_detail(load("autoro_audi_a6_3074878.html"))
        self.assertIsNone(values["power_hp"])
        self.assertEqual(values["engine_cc"], 2700)

    def test_non_listing_page_returns_none(self):
        self.assertIsNone(parse_detail("<html><body>pagina de model</body></html>"))


class FillMissingTests(unittest.TestCase):
    def test_only_null_columns_are_written(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute(f"CREATE TABLE listings (source TEXT, listing_id TEXT, {', '.join(FIELDS_TO_FILL)})")
        db.execute("INSERT INTO listings (source, listing_id, power_hp) VALUES ('autoro', '1', 999)")

        filled = fill_missing(db, "1", {"power_hp": 120, "engine_cc": 2000, "version": None})

        self.assertEqual(filled, ["engine_cc"])
        self.assertEqual(
            db.execute("SELECT power_hp, engine_cc, version FROM listings").fetchone(),
            (999, 2000, None),  # valoarea existenta nu e suprascrisa, None nu e scris
        )


class EndToEndTests(unittest.TestCase):
    """Ruleaza main() pe o baza temporara, cu raspunsurile HTTP simulate."""

    def setUp(self):
        self.fetched = []
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "cars_autoro.db"
        db = sqlite3.connect(self.db_path)
        db.execute(f"""CREATE TABLE listings (listing_id TEXT, source TEXT, url TEXT,
                       {', '.join(FIELDS_TO_FILL)}, PRIMARY KEY (source, listing_id))""")
        db.executemany(
            "INSERT INTO listings (listing_id, source, url) VALUES (?, 'autoro', ?)",
            [("3019636", "https://www.auto.ro/ford-mondeo/3019636.html"),
             ("1000001", "https://www.auto.ro/ford-mondeo/1000001.html")],  # anunt sters
        )
        db.commit()
        db.close()

    def tearDown(self):
        self.tmp.cleanup()

    def fake_fetch(self, session, url):
        self.fetched.append(url)
        if url.endswith("3019636.html"):
            return "ok", load("autoro_ford_mondeo_3019636.html")
        return "gone", None

    def run_main(self, *extra):
        with patch("src.enrich_autoro_details.fetch_listing", self.fake_fetch), \
             patch("src.enrich_autoro_details.robots_crawl_delay", return_value=None), \
             patch("src.enrich_autoro_details.time.sleep"), \
             patch("builtins.print"):
            return main(["--db", str(self.db_path), *extra])

    def read_row(self, listing_id):
        db = sqlite3.connect(self.db_path)
        row = db.execute(
            "SELECT created_at, engine_cc, power_hp FROM listings WHERE listing_id = ?", (listing_id,)
        ).fetchone()
        db.close()
        return row

    def test_fills_database_and_records_progress(self):
        self.assertEqual(self.run_main(), 0)

        self.assertEqual(self.read_row("3019636"), ("2018-07-19T00:00:00Z", 2000, 120))
        self.assertEqual(self.read_row("1000001"), (None, None, None))
        progress = (self.db_path.parent / "cars_autoro.db.enrich_progress.jsonl").read_text()
        self.assertIn('"status": "ok"', progress)
        self.assertIn('"status": "gone"', progress)

        # A doua rulare nu mai reviziteaza nimic.
        self.fetched.clear()
        self.run_main()
        self.assertEqual(self.fetched, [])

    def test_dry_run_does_not_write(self):
        self.run_main("--dry-run")
        self.assertEqual(self.read_row("3019636"), (None, None, None))


if __name__ == "__main__":
    unittest.main()
