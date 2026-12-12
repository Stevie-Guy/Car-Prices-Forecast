"""Teste pentru src/normalize_data.py (fara retea si fara bazele reale).

Rulare (din radacina repo-ului):
    python -m unittest discover tests -v
"""
import unittest

from src.normalize_data import model_family, normalize_fuel, normalize_listings, normalize_vat


def row(source, make, model, fuel="diesel", vat=None, city="Cluj-Napoca", region="Cluj"):
    return {"source": source, "listing_id": f"{source}-{make}-{model}", "make": make,
            "model": model, "fuel": fuel, "vat": vat, "city": city, "region": region}


class ScalarTests(unittest.TestCase):
    def test_fuel(self):
        self.assertEqual(normalize_fuel("lpg"), "petrol-lpg")
        self.assertEqual(normalize_fuel("altul"), "other")
        self.assertEqual(normalize_fuel("plugin-hybrid"), "plugin-hybrid")
        self.assertIsNone(normalize_fuel(None))

    def test_vat(self):
        for raw, expected in [("1", 1), ("true", 1), ("0", 0), ("false", 0), (None, None)]:
            self.assertEqual(normalize_vat(raw), expected, raw)

    def test_model_family(self):
        cases = [
            ("BMW", "320", "Seria 3"), ("BMW", "420D Gran Coupe", "Seria 4"), ("BMW", "X5 M", "X5 M"),
            ("Mercedes-Benz", "C 220", "C"), ("Mercedes-Benz", "Ml 350", "ML"),
            ("Mercedes-Benz", "GLE Coupe", "GLE"), ("Mercedes-Benz", "Sprinter", "Sprinter"),
            ("Audi", "A4 Avant", "A4"), ("Audi", "A6 Sportback e-tron", "A6 Sportback e-tron"),
            ("Lexus", "Rx 350", "RX"), ("Lexus", "Seria RX", "RX"),
            ("Volkswagen", "T5", "Transporter"), ("Peugeot", "307Sw", "307"),
            ("Dacia", "Dokker Van", "Dokker"), ("Dacia", "Sandero Stepway", "Sandero Stepway"),
            ("Mercedes-Benz", "Ce 300", "E"), ("Mercedes-Benz", "CLE 200", "CLE"),
            ("Lexus", "Is F", "IS"), ("Mitsubishi", "Lancer Evolution Viii", "Lancer Evolution"),
            ("Skoda", "Rapid Spaceback", "Rapid"), ("Jaguar", "Xj6", "XJ"),
        ]
        for make, model, expected in cases:
            self.assertEqual(model_family(make, model), expected, (make, model))


class ListingsTests(unittest.TestCase):
    def setUp(self):
        rows = [
            row("autovit", "Volkswagen", "Passat CC"),
            row("autovit", "Mercedes-Benz", "C"),
            row("autovit", "Citroën", "C-Elysée"),
            row("autoro", "VW", "Passat Cc", fuel="lpg", city="Cluj", region="Cluj"),
            row("autoro", "Mercedes Benz", "C 220"),
            row("autoro", "Citroen", "C Elys  E"),
            row("autoro", "Skoda", "Alt Model"),
        ]
        self.out = {(r["source"], r["model_raw"]): r for r in normalize_listings(rows)}

    def test_make_and_model_use_autovit_spelling(self):
        vw = self.out[("autoro", "Passat Cc")]
        self.assertEqual((vw["make"], vw["model"], vw["make_raw"]), ("Volkswagen", "Passat CC", "VW"))
        self.assertEqual(self.out[("autoro", "C 220")]["make"], "Mercedes-Benz")
        self.assertEqual(self.out[("autoro", "C Elys  E")]["model"], "C-Elysée")
        self.assertEqual(self.out[("autoro", "C Elys  E")]["make"], "Citroën")

    def test_family_matches_across_sources(self):
        self.assertEqual(self.out[("autoro", "C 220")]["model_family"],
                         self.out[("autovit", "C")]["model_family"])

    def test_unknown_model_and_autoro_city(self):
        skoda = self.out[("autoro", "Alt Model")]
        self.assertIsNone(skoda["model"])
        self.assertIsNone(skoda["model_family"])
        self.assertIsNone(self.out[("autoro", "Passat Cc")]["city"])
        self.assertEqual(self.out[("autovit", "C")]["city"], "Cluj-Napoca")
        self.assertEqual(self.out[("autoro", "Passat Cc")]["fuel"], "petrol-lpg")


if __name__ == "__main__":
    unittest.main()
