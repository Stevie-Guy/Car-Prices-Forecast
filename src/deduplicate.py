#!/usr/bin/env python3
"""Elimina din baza normalizata masinile publicate si pe Autovit, si pe Auto.ro.

Se ruleaza dupa normalize_data.py, pe data/cars_normalized.db. Dintre cele doua
anunturi se pastreaza cel de pe Autovit, care are mai multe campuri completate
(versiune, putere, oras, vanzator); anuntul Auto.ro si snapshot-urile lui se sterg.

Doua anunturi sunt considerate aceeasi masina daca au simultan:
  * aceeasi marca, model_family, an si EXACT acelasi kilometraj (minim 1.000 km,
    pentru ca masinile noi identice din stocul unui dealer nu pot fi deosebite);
  * acelasi judet (Bucuresti si Ilfov conteaza ca unul singur);
  * combustibil, putere si capacitate cilindrica fara contradictii. Daca puterea
    lipseste la Auto.ro, se cauta in descriere ("150 CP", "110 kW");
  * pret apropiat (max 15%, comparand toate snapshot-urile), dar numai cand
    kilometrajul e rotund (ex. 200.000), pentru ca acela se repeta si la masini
    diferite. Un kilometraj ca 161.387 identifica singur masina.

Anunturile repetate in cadrul aceluiasi site NU sunt atinse.

Exemple:
    python src/deduplicate.py --dry-run     # doar afiseaza, nu sterge nimic
    python src/deduplicate.py
"""
import argparse
import csv
import re
import sqlite3
import sys
from collections import defaultdict
from contextlib import closing
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = REPO_ROOT / "data" / "cars_normalized.db"
DEFAULT_REPORT = REPO_ROOT / "reports" / "duplicates_removed.csv"

KEEP_SOURCE, DROP_SOURCE = "autovit", "autoro"
EUR_TO_RON = 4.97          # la fel ca in train_models.py
MIN_KM = 1_000
MAX_PRICE_DIFF = 0.15
MAX_CC_DIFF = 100          # 2000 vs 1968, 1300 vs 1242

# Auto.ro nu deosebeste bine hibridele si GPL-ul: apar ca "petrol" sau "other".
PETROL_LIKE = {"petrol", "petrol-lpg", "petrol-cng", "hybrid", "plugin-hybrid"}
POWER_RE = re.compile(r"(?<![\d.,])(\d{2,3})\s*(?:cp|hp|cai|kw)\b", re.IGNORECASE)


def region_key(region):
    return "Bucuresti" if region == "Ilfov" else region


def fuels_compatible(a, b):
    if a is None or b is None or a == b or "other" in (a, b):
        return True
    return "petrol" in (a, b) and {a, b} <= PETROL_LIKE


def powers(listing):
    """Puterile posibile ale masinii: coloana, altfel valorile din descriere."""
    if listing["power_hp"] is not None:
        return [listing["power_hp"]]
    return [int(x) for x in POWER_RE.findall(listing["short_description"] or "")]


def powers_compatible(a, b):
    pa, pb = powers(a), powers(b)
    if not pa or not pb:
        return True
    return any(abs(x - y) <= max(5, 0.05 * max(x, y)) for x in pa for y in pb)


def price_diff(a, b):
    """Cea mai mica diferenta relativa dintre preturile celor doua anunturi (None = fara pret)."""
    return min((abs(x - y) / min(x, y) for x in a["prices"] for y in b["prices"]), default=None)


def same_car(a, b):
    """a si b au deja aceeasi marca, model_family, an, km si judet."""
    if not fuels_compatible(a["fuel"], b["fuel"]) or not powers_compatible(a, b):
        return False
    if None not in (a["engine_cc"], b["engine_cc"]) and abs(a["engine_cc"] - b["engine_cc"]) > MAX_CC_DIFF:
        return False
    if a["mileage_km"] % 1000 != 0:
        return True
    diff = price_diff(a, b)
    return diff is not None and diff <= MAX_PRICE_DIFF


def load_listings(conn):
    conn.row_factory = sqlite3.Row
    prices = defaultdict(set)
    for source, listing_id, price, currency in conn.execute(
            "SELECT source, listing_id, price, currency FROM snapshots WHERE price > 0"):
        is_ron = (currency or "").strip().upper() in ("RON", "LEI")
        prices[source, listing_id].add(price / EUR_TO_RON if is_ron else price)
    rows = conn.execute(
        """SELECT source, listing_id, url, title, short_description, make, model_family, year,
                  mileage_km, fuel, engine_cc, power_hp, region
           FROM listings
           WHERE mileage_km >= ? AND make IS NOT NULL AND model_family IS NOT NULL
             AND year IS NOT NULL AND region IS NOT NULL""", (MIN_KM,))
    return [dict(r, prices=prices[r["source"], r["listing_id"]]) for r in rows]


def find_duplicates(listings):
    """Lista de perechi (anunt pastrat, anunt de sters); fiecare anunt de sters apare o singura data."""
    def key(x):
        return x["make"], x["model_family"], x["year"], x["mileage_km"], region_key(x["region"])

    kept = defaultdict(list)
    for x in listings:
        if x["source"] == KEEP_SOURCE:
            kept[key(x)].append(x)

    pairs = []
    for x in listings:
        if x["source"] != DROP_SOURCE:
            continue
        matches = [k for k in kept.get(key(x), []) if same_car(k, x)]
        if matches:
            def rank(k):
                diff = price_diff(k, x)
                return (diff is None, diff or 0, k["listing_id"])
            pairs.append((min(matches, key=rank), x))
    return pairs


def delete_listings(conn, listings):
    """Sterge anunturile si snapshot-urile lor intr-o singura tranzactie. Returneaza (anunturi, snapshot-uri)."""
    ids = [(x["source"], x["listing_id"]) for x in listings]
    with conn:
        snaps = conn.executemany("DELETE FROM snapshots WHERE source = ? AND listing_id = ?", ids).rowcount
        rows = conn.executemany("DELETE FROM listings WHERE source = ? AND listing_id = ?", ids).rowcount
    return rows, snaps


def write_report(pairs, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["make", "model_family", "year", "mileage_km", "region", "price_kept_eur", "price_removed_eur",
                    "min_price_diff_pct", "kept_id", "removed_id", "kept_url", "removed_url"])
        for k, d in pairs:
            diff = price_diff(k, d)
            w.writerow([k["make"], k["model_family"], k["year"], k["mileage_km"], k["region"],
                        *("/".join(f"{p:.0f}" for p in sorted(x["prices"])) for x in (k, d)),
                        "" if diff is None else round(diff * 100, 1),
                        k["listing_id"], d["listing_id"], k["url"], d["url"]])


def count_rows(conn):
    return {t: dict(conn.execute(f"SELECT source, COUNT(*) FROM {t} GROUP BY source").fetchall())
            for t in ("listings", "snapshots")}


def main(argv=None):
    p = argparse.ArgumentParser(description="Elimina masinile publicate si pe Autovit, si pe Auto.ro.")
    p.add_argument("--db", type=Path, default=DEFAULT_DB, help="baza normalizata (modificata pe loc)")
    p.add_argument("--report", type=Path, default=DEFAULT_REPORT, help="CSV cu perechile gasite")
    p.add_argument("--dry-run", action="store_true", help="afiseaza duplicatele fara sa modifice baza sau raportul")
    args = p.parse_args(argv)
    if not args.db.exists():
        sys.exit(f"Nu am gasit {args.db}. Ruleaza mai intai: python src/normalize_data.py")

    with closing(sqlite3.connect(args.db)) as conn:
        before = count_rows(conn)
        pairs = find_duplicates(load_listings(conn))
        for k, d in pairs:
            show = [", ".join(f"{p:,.0f}" for p in sorted(x["prices"])) or "?" for x in (k, d)]
            print(f"  {k['make']} {k['model_family']} {k['year']}, {k['mileage_km']:,} km, {k['region']}: "
                  f"autovit {k['listing_id']} ({show[0]} EUR) <- autoro {d['listing_id']} ({show[1]} EUR)")
        kept = len({k["listing_id"] for k, _ in pairs})
        print(f"\nAnunturi Auto.ro care exista si pe Autovit: {len(pairs)} (corespund la {kept} anunturi Autovit)")
        if args.dry_run:
            print("Dry-run: baza nu a fost modificata.")
            return
        if not pairs:
            print("Nimic de sters.")
            return
        write_report(pairs, args.report)
        rows, snaps = delete_listings(conn, [d for _, d in pairs])
        after = count_rows(conn)

    print(f"Sterse: {rows} anunturi si {snaps} snapshot-uri. Lista perechilor: {args.report}")
    for table in before:
        print(f"  {table}: {sum(before[table].values()):,} -> {sum(after[table].values()):,}")


if __name__ == "__main__":
    main()
