#!/usr/bin/env python3
"""Elimina din baza normalizata anunturile care descriu aceeasi masina, fie ca sunt
pe site-uri diferite (Autovit si Auto.ro), fie ca sunt republicate pe acelasi site.

Se ruleaza dupa normalize_data.py, pe data/cars_normalized.db. Se pastreaza un singur
anunt: cel de pe Autovit (are mai multe campuri completate), iar pe acelasi site cel
vazut cel mai recent. Celelalte se sterg impreuna cu snapshot-urile lor.

Doua anunturi sunt considerate aceeasi masina daca au simultan:
  * aceeasi marca, model_family, an si EXACT acelasi kilometraj (minim 1.000 km,
    pentru ca masinile noi identice din stocul unui dealer nu pot fi deosebite);
  * acelasi judet (Bucuresti si Ilfov conteaza ca unul singur);
  * combustibil, putere si capacitate cilindrica fara contradictii. Daca puterea
    lipseste, se cauta in descriere ("150 CP", "110 kW").

Un kilometraj ca 161.387 identifica singur masina. Unul rotund (ex. 200.000) se repeta
si la masini diferite, deci cere dovezi in plus:
  * pret apropiat (max 15%, comparand toate snapshot-urile);
  * pe acelasi site, si una dintre:
      - aceeasi descriere;
      - acelasi pret, daca nu stim ca vanzatorii sunt diferiti;
      - acelasi vanzator, iar anunturile nu au fost active in acelasi timp (retras si
        republicat). Daca sunt active simultan, pot fi doua masini din stocul lui.
    Auto.ro nu ofera ID-ul vanzatorului, deci acolo conteaza doar descrierea si pretul.

Exemple:
    python src/deduplicate.py --dry-run     # doar afiseaza, nu sterge nimic
    python src/deduplicate.py
"""
import argparse
import csv
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = REPO_ROOT / "data" / "cars_normalized.db"
DEFAULT_REPORT = REPO_ROOT / "reports" / "duplicates_removed.csv"

PREFERRED_SOURCE = "autovit"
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


def normalized_text(text):
    return " ".join((text or "").lower().split())


def active_together(a, b):
    """True daca perioadele in care au fost vazute anunturile se suprapun (la nivel de zi)."""
    return a["first_seen"][:10] <= b["last_seen"][:10] and b["first_seen"][:10] <= a["last_seen"][:10]


def looks_like_repost(a, b):
    """Dovezi in plus pentru doua anunturi de pe acelasi site, cu acelasi kilometraj rotund."""
    text = normalized_text(a["short_description"])
    if text and text == normalized_text(b["short_description"]):
        return True
    sellers_known = bool(a["seller_id"] and b["seller_id"])
    if sellers_known and a["seller_id"] != b["seller_id"]:
        return False
    return bool(a["prices"] & b["prices"]) or (sellers_known and not active_together(a, b))


def same_car(a, b):
    """a si b au deja aceeasi marca, model_family, an, km si judet."""
    if not fuels_compatible(a["fuel"], b["fuel"]) or not powers_compatible(a, b):
        return False
    if None not in (a["engine_cc"], b["engine_cc"]) and abs(a["engine_cc"] - b["engine_cc"]) > MAX_CC_DIFF:
        return False
    if a["mileage_km"] % 1000 != 0:
        return True
    diff = price_diff(a, b)
    if diff is None or diff > MAX_PRICE_DIFF:
        return False
    return a["source"] != b["source"] or looks_like_repost(a, b)


def load_listings(conn):
    conn.row_factory = sqlite3.Row
    prices = defaultdict(set)
    for source, listing_id, price, currency in conn.execute(
            "SELECT source, listing_id, price, currency FROM snapshots WHERE price > 0"):
        is_ron = (currency or "").strip().upper() in ("RON", "LEI")
        prices[source, listing_id].add(price / EUR_TO_RON if is_ron else price)
    rows = conn.execute(
        """SELECT source, listing_id, url, title, short_description, make, model_family, year,
                  mileage_km, fuel, engine_cc, power_hp, region, version, created_at,
                  seller_id, first_seen, last_seen
           FROM listings
           WHERE mileage_km >= ? AND make IS NOT NULL AND model_family IS NOT NULL
             AND year IS NOT NULL AND region IS NOT NULL""", (MIN_KM,))
    return [dict(r, prices=prices[r["source"], r["listing_id"]]) for r in rows]


def preference(x):
    """Cheie de sortare: anuntul care merita pastrat este primul."""
    filled = sum(v not in (None, "") for v in x.values())
    last_day = int(x["last_seen"][:10].replace("-", ""))
    return x["source"] != PREFERRED_SOURCE, -last_day, -filled, -int(x["listing_id"])


def find_duplicates(listings):
    """Lista de perechi (anunt pastrat, anunt de sters). Fiecare anunt sters se potriveste
    direct cu cel pastrat, iar anunturile pastrate nu se mai potrivesc intre ele."""
    groups = defaultdict(list)
    for x in listings:
        groups[x["make"], x["model_family"], x["year"], x["mileage_km"], region_key(x["region"])].append(x)

    pairs = []
    for group in groups.values():
        kept = []
        for x in sorted(group, key=preference):
            match = next((k for k in kept if same_car(k, x)), None)
            if match:
                pairs.append((match, x))
            else:
                kept.append(x)
    return pairs


def pair_type(kept, dropped):
    if kept["source"] != dropped["source"]:
        return "intre site-uri"
    return f"acelasi site ({kept['source']})"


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
        w.writerow(["type", "make", "model_family", "year", "mileage_km", "region", "price_kept_eur", "price_removed_eur",
                    "min_price_diff_pct", "same_seller", "kept_id", "removed_id", "kept_url", "removed_url"])
        for k, d in pairs:
            diff = price_diff(k, d)
            w.writerow([pair_type(k, d), k["make"], k["model_family"], k["year"], k["mileage_km"], k["region"],
                        *("/".join(f"{p:.0f}" for p in sorted(x["prices"])) for x in (k, d)),
                        "" if diff is None else round(diff * 100, 1),
                        "" if not (k["seller_id"] and d["seller_id"]) else
                        "da" if k["seller_id"] == d["seller_id"] else "nu",
                        k["listing_id"], d["listing_id"], k["url"], d["url"]])


def count_rows(conn):
    return {t: dict(conn.execute(f"SELECT source, COUNT(*) FROM {t} GROUP BY source").fetchall())
            for t in ("listings", "snapshots")}


def main(argv=None):
    p = argparse.ArgumentParser(description="Elimina anunturile duplicate, intre site-uri si de pe acelasi site.")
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
            show = ["/".join(f"{p:,.0f}" for p in sorted(x["prices"])) or "?" for x in (k, d)]
            print(f"  {k['make']} {k['model_family']} {k['year']}, {k['mileage_km']:,} km, {k['region']}: "
                  f"pastrat {k['source']} {k['listing_id']} ({show[0]} EUR), "
                  f"duplicat {d['source']} {d['listing_id']} ({show[1]} EUR)")
        print(f"\nAnunturi duplicate gasite: {len(pairs)}")
        for kind, n in sorted(Counter(pair_type(k, d) for k, d in pairs).items()):
            print(f"  {kind}: {n}")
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
