#!/usr/bin/env python3
"""Normalizeaza datele din bazele Autovit si Auto.ro intr-o singura baza comuna.

Bazele sursa NU sunt modificate. Rezultatul (default: data/cars_normalized.db)
contine tabelele `listings` si `snapshots` cu aceleasi coloane ca sursele, dar cu
valorile aduse la aceeasi forma, plus cateva coloane noi:

    make_raw, model_raw, fuel_raw, vat_raw   valorile originale, pentru verificare
    model_family                             modelul la un nivel comparabil intre surse
                                             (ex. BMW "320" si "Seria 3" -> "Seria 3",
                                              Audi "A4 Avant" si "A4" -> "A4")

Ce se normalizeaza:
  * make / model / region / city: aceeasi denumire scrisa diferit (majuscule, cratime,
    diacritice, spatii) primeste o singura forma, cea folosita de Autovit, care are
    nomenclatorul cel mai complet. Plus aliasuri explicite (VW -> Volkswagen).
  * model "Alt Model" (Auto.ro) -> NULL.
  * fuel: aceleasi valori in ambele surse (Auto.ro "lpg" -> "petrol-lpg", "altul" -> "other").
  * vat: 1 / 0 / NULL (Autovit avea amestecat '1', 'true', 'false', '0').
  * city: la Auto.ro coloana contine judetul, nu orasul, deci devine NULL.

Regulile se bazeaza pe tipare, nu pe liste fixe de valori, asa ca functioneaza si pe
date colectate ulterior. La final scriptul afiseaza valorile care exista doar intr-o
sursa: daca dupa un scrape nou apare o denumire care nu se potriveste, o vezi acolo
si adaugi un alias in MAKE_ALIASES / MODEL_ALIASES.

Exemple:
    python src/normalize_data.py
    python src/normalize_data.py data/autovit/cars_autovit.db data/autoro/cars_autoro.db -o data/cars_normalized.db
"""
import argparse
import re
import sqlite3
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUTS = [REPO_ROOT / "data" / "autovit" / "cars_autovit.db",
                  REPO_ROOT / "data" / "autoro" / "cars_autoro.db"]
DEFAULT_OUTPUT = REPO_ROOT / "data" / "cars_normalized.db"

# Sursa a carei ortografie castiga cand aceeasi valoare e scrisa diferit.
PREFERRED_SOURCE = "autovit"

# Aliasuri care nu se rezolva doar ignorand majusculele/cratimele. Cheile sunt in forma key().
MAKE_ALIASES = {
    "vw": "Volkswagen",
    "mercedes": "Mercedes-Benz",
    "mercedesbenz": "Mercedes-Benz",
    "citroen": "Citroën",
}
# (cheie marca, cheie model) -> model
MODEL_ALIASES = {
    ("citroen", "celyse"): "C-Elysée",  # Auto.ro: "C Elys  E" (diacritica pierduta la scrape)
    ("citroen", "grandc4picasso"): "C4 Grand Picasso",
    ("suzuki", "sjsamurai"): "Samurai",
    ("daihatsu", "ferozasportrak"): "Feroza",
    ("mercedesbenz", "awgglk250cdi"): "GLK 250 CDI",
}
# (cheie marca, cheie familie) -> model_family, pentru cazurile care nu au o regula generala
FAMILY_ALIASES = {
    ("jaguar", "xj6"): "XJ",
}
# Valori care inseamna "model nespecificat".
MODEL_UNKNOWN = {"", "altmodel", "altul", "alte", "other", "altele"}

FUEL_MAP = {
    "petrol": "petrol", "benzina": "petrol",
    "diesel": "diesel", "motorina": "diesel",
    "hybrid": "hybrid", "hibrid": "hybrid",
    "pluginhybrid": "plugin-hybrid",
    "electric": "electric",
    "lpg": "petrol-lpg", "gpl": "petrol-lpg", "petrollpg": "petrol-lpg",
    "cng": "petrol-cng", "petrolcng": "petrol-cng",
    "altul": "other", "other": "other",
}
VAT_TRUE = {"1", "true", "yes", "da"}
VAT_FALSE = {"0", "false", "no", "nu"}

# Cuvinte de la finalul modelului care descriu caroseria, nu modelul (pentru model_family).
BODY_SUFFIXES = {"limuzina", "avant", "sportback", "coupe", "cabrio", "cabriolet",
                 "3portiere", "5portiere", "sw", "van", "spaceback"}
MERCEDES_CLASSES = ("CLA", "CLC", "CLE", "CLK", "CLS", "GLA", "GLB", "GLC", "GLE", "GLK",
                    "GLS", "SLC", "SLK", "EQA", "EQB", "EQC", "EQE", "EQS", "EQV",
                    "CE", "CL", "GL", "ML", "SL", "A", "B", "C", "E", "G", "R", "S", "V", "X")
MERCEDES_RE = re.compile(r"^(%s)\s*\d+.*$" % "|".join(MERCEDES_CLASSES), re.I)
MERCEDES_CLASS_ALIASES = {"CE": "E"}                             # CE 220/300 = E-Klasse coupe (W124)
BMW_SERIES_RE = re.compile(r"^(\d)\d{2}[a-z]*(\s|$)", re.I)    # 320, 320d, 420d Gran -> Seria 3 / 4
LEXUS_RE = re.compile(r"^(?:seria\s+)?([a-z]{2,3})(?:\s*\d+\s*\w*|\s+f(\s+sport)?)?$", re.I)  # Rx 350, Seria RX, IS F
VW_TRANSPORTER_RE = re.compile(r"^t[3-7](\.\d)?$", re.I)         # T4, T5, T6.1
LANCER_EVO_RE = re.compile(r"^lancer evo(lution)?\b", re.I)      # Lancer Evolution VIII, X


def key(value):
    """Forma de comparatie: fara diacritice, litere mici, doar litere si cifre."""
    if value is None:
        return ""
    value = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", value.lower())


def clean(value):
    if value is None:
        return None
    value = re.sub(r"\s+", " ", str(value)).strip()
    return value or None


def normalize_fuel(value):
    if clean(value) is None:
        return None
    return FUEL_MAP.get(key(value), clean(value).lower())


def normalize_vat(value):
    k = key(value)
    if k in VAT_TRUE:
        return 1
    if k in VAT_FALSE:
        return 0
    return None


def strip_body(model):
    words = model.split(" ")
    while len(words) > 1 and key(words[-1]) in BODY_SUFFIXES:
        words.pop()
    return " ".join(words)


def model_family(make, model):
    """Modelul la un nivel de detaliu comparabil intre surse."""
    if model is None:
        return None
    mk = key(make)
    fam = strip_body(model)
    if (mk, key(fam)) in FAMILY_ALIASES:
        return FAMILY_ALIASES[(mk, key(fam))]
    if mk == "bmw":
        m = BMW_SERIES_RE.match(fam)
        if m:
            return f"Seria {m.group(1)}"
    elif mk == "mercedesbenz":
        m = MERCEDES_RE.match(fam)
        if m:
            cls = m.group(1).upper()
            return MERCEDES_CLASS_ALIASES.get(cls, cls)
    elif mk == "mitsubishi":
        if LANCER_EVO_RE.match(fam):
            return "Lancer Evolution"
    elif mk == "lexus":
        m = LEXUS_RE.match(fam)
        if m:
            return m.group(1).upper()
    elif mk == "volkswagen":
        if VW_TRANSPORTER_RE.match(fam):
            return "Transporter"
    elif mk == "peugeot":
        m = re.match(r"^(\d{3,4})\s*(sw|cc)?$", fam, re.I)
        if m:
            return m.group(1)
    return fam


def pick_canonical(variants):
    """variants: Counter((source, spelling)) -> ortografia aleasa."""
    preferred = Counter({s: c for (src, s), c in variants.items() if src == PREFERRED_SOURCE})
    pool = preferred or Counter()
    if not pool:
        for (_, s), c in variants.items():
            pool[s] += c
    return pool.most_common(1)[0][0]


class Canonicalizer:
    """Alege o singura ortografie pentru valorile care difera doar ca scriere."""

    def __init__(self):
        self.variants = defaultdict(Counter)   # (scope, key) -> Counter((source, spelling))
        self.chosen = {}

    def add(self, scope, source, value):
        if value is not None:
            self.variants[(scope, key(value))][(source, value)] += 1

    def finalize(self):
        self.chosen = {k: pick_canonical(v) for k, v in self.variants.items()}

    def get(self, scope, value):
        if value is None:
            return None
        return self.chosen.get((scope, key(value)), value)


def load_rows(paths):
    rows = []
    for path in paths:
        conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        rows.extend(dict(r) for r in conn.execute("SELECT * FROM listings"))
        conn.close()
    return rows


def normalize_listings(rows):
    # 1. marca
    makes = Canonicalizer()
    for r in rows:
        raw = clean(r["make"])
        makes.add("make", r["source"], MAKE_ALIASES.get(key(raw), raw) if raw else None)
    makes.finalize()

    def norm_make(raw):
        raw = clean(raw)
        if raw is None:
            return None
        return makes.get("make", MAKE_ALIASES.get(key(raw), raw))

    # 2. modelul, in cadrul marcii
    def pre_model(make, raw):
        raw = clean(raw)
        if raw is None or key(raw) in MODEL_UNKNOWN:
            return None
        return MODEL_ALIASES.get((key(make), key(raw)), raw)

    models, places = Canonicalizer(), Canonicalizer()
    for r in rows:
        mk = norm_make(r["make"])
        models.add(key(mk), r["source"], pre_model(mk, r["model"]))
        places.add("region", r["source"], clean(r["region"]))
        if r["source"] != "autoro":
            places.add("city", r["source"], clean(r["city"]))
    models.finalize()
    places.finalize()

    # 3. familia de model, cu aceeasi ortografie ca modelul cand exista unul identic
    out = []
    for r in rows:
        n = dict(r)
        mk = norm_make(r["make"])
        model = models.get(key(mk), pre_model(mk, r["model"]))
        n.update(
            make_raw=r["make"], model_raw=r["model"], fuel_raw=r["fuel"], vat_raw=r["vat"],
            make=mk, model=model,
            fuel=normalize_fuel(r["fuel"]),
            vat=normalize_vat(r["vat"]),
            region=places.get("region", clean(r["region"])),
            city=None if r["source"] == "autoro" else places.get("city", clean(r["city"])),
        )
        fam = model_family(mk, model)
        n["model_family"] = models.get(key(mk), fam) if fam else None
        out.append(n)
    return out


LISTINGS_SQL = """
CREATE TABLE listings (
    listing_id TEXT NOT NULL, source TEXT NOT NULL,
    url TEXT, title TEXT, short_description TEXT, created_at TEXT,
    make TEXT, model TEXT, model_family TEXT, version TEXT,
    year INTEGER, mileage_km INTEGER, fuel TEXT, engine_cc INTEGER, power_hp INTEGER,
    vat INTEGER, city TEXT, region TEXT, seller_id TEXT, seller_name TEXT, seller_type TEXT,
    first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
    make_raw TEXT, model_raw TEXT, fuel_raw TEXT, vat_raw TEXT,
    PRIMARY KEY (source, listing_id)
)"""
LISTING_COLS = ["listing_id", "source", "url", "title", "short_description", "created_at",
                "make", "model", "model_family", "version", "year", "mileage_km", "fuel",
                "engine_cc", "power_hp", "vat", "city", "region", "seller_id", "seller_name",
                "seller_type", "first_seen", "last_seen",
                "make_raw", "model_raw", "fuel_raw", "vat_raw"]
SNAPSHOT_COLS = ["source", "listing_id", "scraped_at", "price", "currency", "price_is_gross",
                 "price_evaluation", "price_drop_pct", "is_promoted", "bump_date", "page",
                 "rank_on_page", "search_url"]
SNAPSHOTS_SQL = """
CREATE TABLE snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL, listing_id TEXT NOT NULL, scraped_at TEXT NOT NULL,
    price REAL, currency TEXT, price_is_gross INTEGER, price_evaluation TEXT,
    price_drop_pct REAL, is_promoted INTEGER, bump_date TEXT, page INTEGER,
    rank_on_page INTEGER, search_url TEXT,
    FOREIGN KEY (source, listing_id) REFERENCES listings(source, listing_id)
)"""


def write_output(path, listings, inputs):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    out = sqlite3.connect(path.as_uri(), uri=True)
    out.execute(LISTINGS_SQL)
    out.execute(SNAPSHOTS_SQL)
    out.executemany(
        f"INSERT OR REPLACE INTO listings ({','.join(LISTING_COLS)}) "
        f"VALUES ({','.join('?' * len(LISTING_COLS))})",
        ([r.get(c) for c in LISTING_COLS] for r in listings))
    n_snap = 0
    for src in inputs:
        out.execute("ATTACH DATABASE ? AS src", (src.as_uri() + "?mode=ro",))
        cur = out.execute(
            f"INSERT INTO snapshots ({','.join(SNAPSHOT_COLS)}) "
            f"SELECT {','.join(SNAPSHOT_COLS)} FROM src.snapshots ORDER BY id")
        n_snap += cur.rowcount
        out.commit()
        out.execute("DETACH DATABASE src")
    out.execute("UPDATE snapshots SET currency = UPPER(TRIM(currency)) WHERE currency IS NOT NULL")
    out.execute("CREATE INDEX idx_l_make_model ON listings (make, model, year)")
    out.execute("CREATE INDEX idx_l_family ON listings (make, model_family, year)")
    out.execute("CREATE INDEX idx_s_listing ON snapshots (source, listing_id, scraped_at)")
    out.commit()
    out.close()
    return n_snap


def report(listings, top=25):
    """Afiseaza ce s-a schimbat si valorile care apar doar intr-o sursa."""
    sources = sorted({r["source"] for r in listings})
    print("\nValori modificate:")
    for col, raw in [("make", "make_raw"), ("model", "model_raw"), ("fuel", "fuel_raw"), ("vat", "vat_raw")]:
        changed = sum(1 for r in listings if str(r[col]) != str(r[raw]))
        print(f"  {col:<6} {changed:>7} randuri")

    print("\nCombustibil dupa normalizare:")
    for src in sources:
        c = Counter(r["fuel"] for r in listings if r["source"] == src)
        print(f"  {src:<8} {dict(c.most_common())}")
    unknown_fuel = Counter(r["fuel_raw"] for r in listings
                           if r["fuel_raw"] and key(r["fuel_raw"]) not in FUEL_MAP)
    if unknown_fuel:
        print(f"  [!] valori de combustibil necunoscute (adauga-le in FUEL_MAP): {dict(unknown_fuel)}")

    if len(sources) < 2:
        return
    for col, group in [("make", None), ("model_family", "make")]:
        seen = defaultdict(Counter)
        for r in listings:
            if r[col] is None:
                continue
            k = (r[group], r[col]) if group else r[col]
            seen[k][r["source"]] += 1
        for src in sources:
            only = [(k, c[src]) for k, c in seen.items() if set(c) == {src}]
            only.sort(key=lambda x: -x[1])
            total = sum(c for _, c in only)
            label = "marci" if col == "make" else "modele (marca, model_family)"
            print(f"\n{label} care apar doar in {src}: {len(only)} valori, {total} anunturi"
                  f"{f' (primele {top})' if len(only) > top else ''}:")
            for k, c in only[:top]:
                print(f"    {c:>6}  {k}")
    print("\nMarcile/modelele rare care exista doar pe un site sunt normale. Daca vezi "
          "aceeasi masina scrisa altfel in cele doua liste, adauga un alias in script.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="*", default=[str(p) for p in DEFAULT_INPUTS],
                    help="bazele de date sursa (default: Autovit si Auto.ro)")
    ap.add_argument("-o", "--output", default=str(DEFAULT_OUTPUT),
                    help=f"baza rezultata (default: {DEFAULT_OUTPUT.relative_to(REPO_ROOT)})")
    ap.add_argument("--top", type=int, default=25, help="cate valori sa afiseze in raport")
    args = ap.parse_args()

    inputs = [Path(p).resolve() for p in args.inputs]
    output = Path(args.output).resolve()
    for p in inputs:
        if not p.is_file():
            sys.exit(f"Nu exista: {p}")
        if p == output:
            sys.exit("Fisierul rezultat nu poate fi una dintre sursele de intrare.")

    rows = load_rows(inputs)
    listings = normalize_listings(rows)
    n_snap = write_output(output, listings, inputs)
    print(f"Scris {output}: {len(listings)} anunturi, {n_snap} inregistrari de pret "
          f"(din {len(inputs)} baze).")
    report(listings, args.top)


if __name__ == "__main__":
    main()
