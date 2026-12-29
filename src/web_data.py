"""Read-only market exploration, independent of pandas, models and HTTP routes.

``metadata`` counts the *raw database*, including unusable observations;
``categories`` also describes the raw listings, not a model's training vocabulary.
All price-bearing methods share the same filtered population. Dates are SQLite's
UTC collection dates, and prices/medians are unrounded EUR values.

Pagination accepts integers (including integer strings), defaults malformed values,
clamps page_size to 1..100 and page to the available pages (1 for an empty result).
Unknown sorts fall back to ``recent``. Supported sorts are in ``SORT_ORDERS``.
Categories preserve DB spellings except VAT, which uses training's yes/no mapping
(1 => yes, everything else including NULL => no). Listings retain raw DB VAT values.
Only metadata/categories are cached, invalidated when the DB or its WAL changes.
"""

from __future__ import annotations

from collections import Counter
from contextlib import closing, contextmanager
from copy import deepcopy
import json
import math
from pathlib import Path
import random
import re
import sqlite3
import unicodedata
from statistics import median, quantiles
from threading import Lock

from src.price_index import day_effects


MIN_PRICE_EUR = 500
MAX_PRICE_EUR = 150_000
RON_PER_EUR = 4.97
MIN_YEAR = 1990
MAX_YEAR = 2026  # Match train_models.CURRENT_YEAR, not the server's wall clock.
MAX_PAGE_SIZE = 100
FEATURED_MIN_LISTINGS = 300  # candidates for the dashboard's random models
TREND_MIN_LISTINGS = 30  # on both compared days, otherwise one car can move the median
YEAR_MIN_LISTINGS = 10  # below this, one car can move the median of a manufacturing year
SIMILAR_YEARS = 3  # similar listings: at most this far from the requested year
COMPLETE_DAY_SHARE = 0.5  # of the largest collection; smaller days are partial
CONTEXT_COVERAGE = 0.95  # share of listings whose region/seller/VAT mix fills empty form fields

PUBLIC_FIELDS = (
    "source", "listing_id", "title", "make", "model_family", "year", "mileage_km",
    "fuel", "region", "seller_type", "engine_cc", "power_hp", "vat", "price_eur",
    "scraped_at", "url",
)
CATEGORY_FIELDS = ("make", "model_family", "fuel", "region", "seller_type", "vat")
SORT_ORDERS = {
    "recent": "observed_jd DESC",
    "price_asc": "price_eur ASC, observed_jd DESC",
    "price_desc": "price_eur DESC, observed_jd DESC",
    "year_desc": "year DESC, observed_jd DESC",
    "mileage_asc": "mileage_km IS NULL, mileage_km ASC, observed_jd DESC",
}
_NUMERIC = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")
_LISTING_URL = re.compile(r"https://www\.(?:autovit|auto)\.ro/")
_INTEGER = re.compile(r"[+-]?[0-9]+\Z")


def _number(value):
    """Unlike SQLite CAST, never turn garbage into a plausible zero/price."""
    if isinstance(value, str) and not _NUMERIC.fullmatch(value.strip()):
        return None
    if not isinstance(value, (int, float, str)):
        return None
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _integer(value, default=None):
    if isinstance(value, bool):
        return default
    if isinstance(value, str):
        value = value.strip()
        if len(value) > 128 or not _INTEGER.fullmatch(value):
            return default
    elif not isinstance(value, (int, float)):
        return default
    elif isinstance(value, float) and (not math.isfinite(value) or not value.is_integer()):
        return default
    try:
        return int(value)
    except (ValueError, TypeError, OverflowError):
        return default


def _sql_number(column):
    # SQLite already stores normalized numeric values as INTEGER/REAL. Let the
    # range predicates reject +/-infinity natively, reserving the Python parser
    # for dirty TEXT/BLOB values instead of invoking it millions of times.
    return (
        f"CASE WHEN typeof({column}) IN ('integer', 'real') THEN {column} "
        f"ELSE market_number({column}) END"
    )


# Only whitelisted listing fields ever enter the price queries. Filtering precedes
# ranking: a newer bad price/currency/date must not hide an older valid snapshot.
# Optional numeric attributes may be NULL, but malformed/nonfinite non-NULL values
# are rejected rather than silently treated as zero or missing.
_BASE = f"""
WITH selected_listings AS (
    SELECT l.source, l.listing_id, l.title, l.make, l.model_family,
           {_sql_number('l.year')} AS year,
           {_sql_number('l.mileage_km')} AS mileage_km,
           l.fuel, l.region, l.seller_type,
           {_sql_number('l.engine_cc')} AS engine_cc,
           {_sql_number('l.power_hp')} AS power_hp, l.vat, l.url
    FROM listings l
    WHERE {_sql_number('l.year')} BETWEEN {MIN_YEAR} AND {MAX_YEAR}
      AND (l.mileage_km IS NULL OR {_sql_number('l.mileage_km')} BETWEEN 0 AND 1000000)
      AND (l.power_hp IS NULL OR {_sql_number('l.power_hp')} BETWEEN 20 AND 1200)
      AND (l.engine_cc IS NULL OR {_sql_number('l.engine_cc')} BETWEEN 500 AND 8000)
      {{filters}}
), observations AS (
    SELECT l.*, s.id AS snapshot_id, s.scraped_at,
           julianday(s.scraped_at) AS observed_jd, date(s.scraped_at) AS date,
           CASE UPPER(TRIM(s.currency))
               WHEN 'EUR' THEN {_sql_number('s.price')}
               WHEN 'EURO' THEN {_sql_number('s.price')}
               WHEN '€' THEN {_sql_number('s.price')}
               WHEN 'RON' THEN {_sql_number('s.price')} / {RON_PER_EUR}
               WHEN 'LEI' THEN {_sql_number('s.price')} / {RON_PER_EUR}
           END AS price_eur
    FROM selected_listings l
    JOIN snapshots s ON s.source = l.source AND s.listing_id = l.listing_id
), valid_observations AS (
    SELECT * FROM observations
    WHERE price_eur BETWEEN {MIN_PRICE_EUR} AND {MAX_PRICE_EUR}
      AND observed_jd IS NOT NULL AND date IS NOT NULL
)
"""
_LATEST = """
, latest_ranked AS (
    SELECT *, ROW_NUMBER() OVER (
        PARTITION BY source, listing_id ORDER BY observed_jd DESC, snapshot_id DESC
    ) AS latest_rank
    FROM valid_observations
), latest AS (
    SELECT * FROM latest_ranked WHERE latest_rank = 1
)
"""
_DAILY = """
, daily_ranked AS (
    SELECT source, listing_id, date, scraped_at, price_eur, ROW_NUMBER() OVER (
        PARTITION BY source, listing_id, date
        ORDER BY observed_jd DESC, snapshot_id DESC
    ) AS daily_rank
    FROM valid_observations
), daily AS (
    SELECT * FROM daily_ranked WHERE daily_rank = 1
)
"""
_SERIES = _DAILY + """
, prices_ranked AS (
    SELECT date, price_eur,
           ROW_NUMBER() OVER (
               PARTITION BY date ORDER BY price_eur, source, listing_id
           ) AS price_rank,
           COUNT(*) OVER (PARTITION BY date) AS listing_count
    FROM daily
)
SELECT date, AVG(price_eur) AS median_price_eur, MAX(listing_count) AS listing_count
FROM prices_ranked
WHERE price_rank IN ((listing_count + 1) / 2, (listing_count + 2) / 2)
GROUP BY date ORDER BY date
"""
_TREND_COLUMNS = "source, listing_id, year, mileage_km, power_hp, engine_cc, fuel, date, price_eur"
_PUBLIC_SELECT = ", ".join(PUBLIC_FIELDS)


def _listing(row):
    result = {key: row[key] for key in PUBLIC_FIELDS}
    for key in ("year", "mileage_km", "engine_cc", "power_hp"):
        value = result[key]
        if value is not None and value == int(value):
            result[key] = int(value)
    # Scraped text becomes a link in the page: only the two known sites may pass.
    if not isinstance(result["url"], str) or not _LISTING_URL.match(result["url"]):
        result["url"] = None
    return result


def _policy(filters):
    return {
        "min_price_eur": MIN_PRICE_EUR,
        "max_price_eur": MAX_PRICE_EUR,
        "ron_per_eur": RON_PER_EUR,
        "daily_rule": (
            "Cel mult o observație validă pe (source, listing_id) și zi UTC: "
            "julianday(scraped_at) DESC, apoi id DESC. Validarea precedă selecția."
        ),
        "population": (
            "Anunțuri distincte (source, listing_id) cu atribute valide și cel puțin "
            "un preț valid în selecție; fiecare anunț are o singură pondere pe zi."
        ),
        "notes": [
            "Aceleași filtre de atribute, monedă, preț și dată se aplică tabelului, "
            "istoricului și medianelor. Ultimul preț este ultima observație validă, nu cea brută.",
            "An: 1990–2026; kilometraj: 0–1.000.000 km; putere: 20–1.200 CP; "
            "cilindree: 500–8.000 cm³. Ultimele trei pot lipsi (NULL); "
            "valorile nenumerice/nefinite prezente sunt respinse.",
            "Prețuri finite, inclusiv limitele 500–150.000 EUR. Monede acceptate: "
            "EUR/EURO/€ și RON/LEI (fără diferențe de majuscule sau spații marginale). "
            "Conversia fixă 4,97 RON/EUR nu reprezintă un curs istoric exact.",
            "Metadata și categoriile descriu baza brută, nu această populație filtrată "
            "și nici vocabularul garantat al unui model ML. Sursele din metadata numără anunțuri.",
            "Populația poate varia între colectări. Mediana prețurilor cerute nu dovedește "
            "depreciere cauzală, inflație sau evoluția unui grup fix de vehicule.",
            "Sunt afișate doar zilele observate, fără interpolare sau prognoze; "
            "prețurile și medianele EUR nu sunt rotunjite de serviciu.",
            "Filtre aplicate: " + json.dumps(filters, ensure_ascii=False, sort_keys=True),
        ],
    }


def _trend(make, model_family, total, days):
    """Summary of one model; ``days`` maps complete collection days to listing rows.

    ``series`` is the plain median. The change figures use ``adjusted_series``: the price
    over time of the same kind of car, anchored at today's median (see price_index).
    """
    dates = sorted(days)
    series = [{"date": day, "median_price_eur": median(row["price_eur"] for row in days[day]),
               "listing_count": len(days[day])} for day in dates]
    first, last = series[0], series[-1]
    latest = days[last["date"]]
    prices = [row["price_eur"] for row in latest]
    # 10th to 90th percentile: the range that holds 80% of the listings.
    deciles = quantiles(prices, n=10, method="inclusive") if len(prices) > 1 else prices
    low, high = deciles[0], deciles[-1]
    mileages = [row["mileage_km"] for row in latest if row["mileage_km"] is not None]
    powers = [row["power_hp"] for row in latest if row["power_hp"] is not None]
    result = {
        "make": make, "model_family": model_family, "total": total, "series": series,
        "adjusted_series": None, "changes": [], "change_eur": None, "change_pct": None, "margin_pct": None,
        "variation_pct": None, "clear": False, "reliable": False,
        "typical_low_eur": low, "typical_high_eur": high,
        "median_year": round(median(row["year"] for row in latest)),
        "median_mileage_km": round(median(mileages)) if mileages else None,
        "median_power_hp": round(median(powers)) if powers else None,
        "same_cars": _same_cars(days[first["date"]], latest) if len(dates) > 1 else None,
    }
    effects = day_effects([row for day in dates for row in days[day]], dates)
    if effects:
        change = effects[-1][0]
        # The change up to the last day, measured from every earlier day.
        changes = [{"date": day, "change_pct": math.expm1(change - effect) * 100,
                    "margin_pct": math.exp(change - effect) * margin * 100,
                    "clear": abs(change - effect) > max(margin, 0.001)}  # otherwise it may be chance
                   for day, (effect, margin) in zip(dates[:-1], effects)]
        adjusted = [{**point, "median_price_eur": last["median_price_eur"] * math.exp(effect - change)}
                    for point, (effect, _) in zip(series, effects)]
        levels = [effect for effect, _ in effects]
        result.update(
            adjusted_series=adjusted, changes=changes,
            change_eur=last["median_price_eur"] - adjusted[0]["median_price_eur"],
            **{key: changes[0][key] for key in ("change_pct", "margin_pct", "clear")},
            variation_pct=math.expm1(max(levels) - min(levels)) * 100,
            reliable=min(first["listing_count"], last["listing_count"]) >= TREND_MIN_LISTINGS,
        )
    return result


def _by_year(rows):
    """Asking price per manufacturing year, for the listings of one collection day."""
    years = {}
    for row in rows:
        years.setdefault(int(row["year"]), []).append(row["price_eur"])
    result = []
    for year, prices in sorted(years.items()):
        if len(prices) >= YEAR_MIN_LISTINGS:
            deciles = quantiles(prices, n=10, method="inclusive")
            result.append({"year": year, "median_price_eur": median(prices), "listing_count": len(prices),
                           "low_eur": deciles[0], "high_eur": deciles[-1]})
    return result


def _same_cars(before, after):
    """Price changes of the listings present on both the first and the last day."""
    old = {(row["source"], row["listing_id"]): row["price_eur"] for row in before}
    ratios = [row["price_eur"] / old[key] for row in after if (key := (row["source"], row["listing_id"])) in old]
    # 0.1% tolerance: RON prices are converted, so equality is not exact.
    return {"count": len(ratios), "cheaper": sum(ratio < 0.999 for ratio in ratios),
            "dearer": sum(ratio > 1.001 for ratio in ratios)}


def _search_key(text):
    """Lowercase, without diacritics, spaces or punctuation: ``Clasa-C`` -> ``clasac``."""
    plain = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"[^0-9a-z]+", "", plain.casefold())


def _model_matches(make, model_family, query):
    key = _search_key(query)
    words = [_search_key(word) for word in re.split(r"[\s\-/]+", str(model_family))]
    return any(candidate.startswith(key) for candidate in (
        _search_key(model_family), _search_key(f"{make} {model_family}"), *words) if candidate)


class MarketData:
    """One connection/read transaction per call; safe to share between HTTP threads."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path).resolve()
        self._static_cache = {}  # A few fixed entries, never keyed by user filters.
        self._trends_lock = Lock()

    @contextmanager
    def _connection(self):
        with closing(sqlite3.connect(
            self.db_path.as_uri() + "?mode=ro", uri=True, timeout=5.0
        )) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only = ON")
            conn.create_function("market_number", 1, _number, deterministic=True)
            conn.execute("BEGIN")  # Consistent counts, page and chart under concurrent readers/writers.
            yield conn

    def health(self) -> dict:
        """Never create a missing DB; only this method absorbs database errors."""
        try:
            with self._connection() as conn:
                # Prepare the real query: verifies every required column even on an empty DB.
                conn.execute(_BASE.format(filters="") + "SELECT * FROM valid_observations LIMIT 0")
            return {"available": True, "message": "Baza de date este disponibilă (doar citire)."}
        except (sqlite3.Error, OSError):
            # Do not leak filesystem paths or raw SQLite diagnostics to the client.
            return {"available": False, "message": "Baza de date lipsește sau nu poate fi citită."}

    def _cache_token(self):
        try:
            stat = self.db_path.stat()
            wal_path = Path(str(self.db_path) + "-wal")
            wal = wal_path.stat() if wal_path.exists() else None
            return tuple(
                (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns) if s else None
                for s in (stat, wal)
            )
        except OSError:
            return None

    def _static(self, key, loader):
        token = self._cache_token()
        with self._connection() as conn:
            cached = self._static_cache.get(key)
            if token is not None and cached is not None and cached[0] == token:
                return deepcopy(cached[1])
            data = loader(conn)
        if token is not None and token == self._cache_token():
            self._static_cache[key] = (token, deepcopy(data))
        return data

    def metadata(self) -> dict:
        """Raw counts; date bounds ignore unparseable dates, not unusable prices."""
        def load(conn):
            counts = conn.execute(
                "SELECT (SELECT COUNT(*) FROM listings), (SELECT COUNT(*) FROM snapshots)"
            ).fetchone()
            days = [row[0] for row in conn.execute(
                "SELECT DISTINCT date(scraped_at) AS day FROM snapshots "
                "WHERE date(scraped_at) IS NOT NULL ORDER BY day"
            )]
            return {
                "total_listings": counts[0],
                "total_snapshots": counts[1],
                "start_date": days[0] if days else None,
                "end_date": days[-1] if days else None,
                "collection_days": days,
                "sources": [dict(row) for row in conn.execute(
                    "SELECT source, COUNT(*) AS count FROM listings GROUP BY source ORDER BY source"
                )],
            }
        return self._static("metadata", load)

    def categories(self) -> dict:
        """Raw nonblank categories; VAT alone uses the ML yes/no representation."""
        def load(conn):
            result = {}
            for column in CATEGORY_FIELDS:  # Identifiers are constants, never client input.
                if column == "vat":
                    result[column] = [row[0] for row in conn.execute(
                        "SELECT DISTINCT CASE WHEN vat = 1 THEN 'yes' ELSE 'no' END AS value "
                        "FROM listings ORDER BY value DESC"
                    )]
                    continue
                result[column] = [row[0] for row in conn.execute(
                    f"SELECT DISTINCT CAST({column} AS TEXT) AS value FROM listings "
                    f"WHERE {column} IS NOT NULL AND TRIM(CAST({column} AS TEXT)) <> '' "
                    "ORDER BY value"
                ) if row[0].strip()]
            models = {}
            for row in conn.execute(
                "SELECT DISTINCT CAST(make AS TEXT), CAST(model_family AS TEXT) FROM listings "
                "WHERE make IS NOT NULL AND TRIM(CAST(make AS TEXT)) <> '' "
                "AND model_family IS NOT NULL AND TRIM(CAST(model_family AS TEXT)) <> '' "
                "ORDER BY 1, 2"
            ):
                if row[0].strip() and row[1].strip():
                    models.setdefault(row[0], []).append(row[1])
            result["models_by_make"] = models
            return result
        return self._static("categories", load)

    @staticmethod
    def _selection(values):
        clauses, params, applied = [], [], {}
        for field, value in values.items():
            if value is None:
                continue
            if field in ("year_min", "year_max"):
                number = _integer(value)
                if number is None:
                    raise ValueError(f"{field} must be an integer")
                # Preserve comparison semantics without overflowing SQLite's signed int64.
                number = max(MIN_YEAR - 1, min(MAX_YEAR + 1, number))
                operator = ">=" if field == "year_min" else "<="
                clauses.append(f"{_sql_number('l.year')} {operator} ?")
                params.append(number)
                applied[field] = number
            else:
                if not isinstance(value, str):
                    raise ValueError(f"{field} must be a string")
                if not value.strip():
                    continue
                clauses.append(f"l.{field} = ?")
                params.append(value)
                applied[field] = value
        filters = "".join(" AND " + clause for clause in clauses)
        return _BASE.format(filters=filters), params, applied

    def explore(
        self, *, make=None, model_family=None, fuel=None, region=None, source=None,
        year_min=None, year_max=None, page=1, page_size=20, sort="recent",
    ) -> dict:
        query, params, applied = self._selection({
            "make": make, "model_family": model_family, "fuel": fuel, "region": region,
            "source": source, "year_min": year_min, "year_max": year_max,
        })
        page = max(1, _integer(page, 1))
        page_size = max(1, min(MAX_PAGE_SIZE, _integer(page_size, 20)))
        order = SORT_ORDERS["recent"]
        if isinstance(sort, str):
            order = SORT_ORDERS.get(sort, order)
        with self._connection() as conn:
            total = conn.execute(query + """
                SELECT COUNT(*) FROM (
                    SELECT source, listing_id FROM valid_observations GROUP BY source, listing_id
                )
            """, params).fetchone()[0]
            page = min(page, max(1, (total + page_size - 1) // page_size))
            items, series, trend = [], [], None
            if total:
                items = [_listing(row) for row in conn.execute(
                    query + _LATEST + f"SELECT {_PUBLIC_SELECT} FROM latest "
                    f"ORDER BY {order}, source, listing_id LIMIT ? OFFSET ?",
                    [*params, page_size, (page - 1) * page_size],
                )]
                self._add_histories(conn, items)
                series = [dict(row) for row in conn.execute(query + _SERIES, params)]
                if "make" in applied and "model_family" in applied:
                    trend = self._selection_trend(conn, query, params, make, model_family, total)
        return {
            "items": items, "total": total, "page": page, "page_size": page_size,
            "series": series, "trend": trend, "policy": _policy(applied),
        }

    def similar(self, *, make, model_family, fuel, year, mileage_km, power_hp=None, engine_cc=None, limit=6) -> dict:
        """Listings of the same model closest to the given car, same fuel first.

        One distance unit is one year, 25,000 km, 15 HP or 200 cc. Listings missing from
        the last collection are probably gone, so they count as one unit further away.
        """
        query, params, _ = self._selection({
            "make": make, "model_family": model_family,
            "year_min": year - SIMILAR_YEARS, "year_max": year + SIMILAR_YEARS,
        })
        last_day = self.metadata()["end_date"]
        scales = (("year", year, 1), ("mileage_km", mileage_km, 25_000), ("power_hp", power_hp, 15), ("engine_cc", engine_cc, 200))

        def rank(row):
            distance = 0 if row["date"] == last_day else 1
            for field, wanted, unit in scales:
                if wanted is not None:  # an unknown value in the listing is a likely difference
                    distance += 2 if row[field] is None else abs(row[field] - wanted) / unit
            return row["fuel"] != fuel, distance, row["source"], row["listing_id"]

        with self._connection() as conn:
            rows = conn.execute(query + _LATEST + f"SELECT {_PUBLIC_SELECT}, date FROM latest", params).fetchall()
            items = [_listing(row) for row in sorted(rows, key=rank)[:limit]]
            if items:
                self._add_histories(conn, items)
        return {"items": items}

    @staticmethod
    def _add_histories(conn, items):
        """Daily prices of the listings on one page, for the small chart of each row."""
        histories = {(item["source"], item["listing_id"]): [] for item in items}
        # One indexed lookup per listing; a row-value IN would scan the whole table.
        chosen = " OR ".join(["(l.source = ? AND l.listing_id = ?)"] * len(histories))
        for row in conn.execute(
            _BASE.format(filters=f" AND ({chosen})") + _DAILY
            + "SELECT source, listing_id, date, price_eur FROM daily ORDER BY date",
            [part for key in histories for part in key],
        ):
            histories[row["source"], row["listing_id"]].append({"date": row["date"], "price_eur": row["price_eur"]})
        for item in items:
            item["history"] = histories[item["source"], item["listing_id"]]

    def _selection_trend(self, conn, query, params, make, model_family, total):
        """Same figures as ``trends``, for one model under any other filters."""
        complete, latest = set(self._trends()["days"]), {}
        for row in conn.execute(
            query + f"SELECT {_TREND_COLUMNS} FROM valid_observations ORDER BY observed_jd, snapshot_id", params
        ):
            if row["date"] in complete:
                latest[row["source"], row["listing_id"], row["date"]] = row
        days = {}
        for row in latest.values():
            days.setdefault(row["date"], []).append(row)
        if not days:
            return None
        return {**_trend(make, model_family, total, days), "by_year": _by_year(days[max(days)])}

    def popular_models(self, min_listings=None) -> list[dict]:
        """Make/model pairs with enough raw listings for a meaningful daily median."""
        if min_listings is None:
            min_listings = FEATURED_MIN_LISTINGS
        def load(conn):
            return [dict(row) for row in conn.execute(
                "SELECT CAST(make AS TEXT) AS make, CAST(model_family AS TEXT) AS model_family, "
                "COUNT(*) AS listings FROM listings "
                "WHERE make IS NOT NULL AND TRIM(make) <> '' AND model_family IS NOT NULL "
                "AND TRIM(model_family) <> '' GROUP BY 1, 2 HAVING COUNT(*) >= ? ORDER BY 3 DESC",
                (min_listings,),
            )]
        return self._static(f"popular:{min_listings}", load)

    def context_mix(self, coverage=CONTEXT_COVERAGE) -> list[dict]:
        """Most frequent (region, seller_type, vat) combinations covering ``coverage`` of the
        listings, with weights summing to 1. Used when the form leaves these fields empty:
        the estimate is averaged over the market instead of fed a combination never seen in
        training. VAT uses training's yes/no mapping; a missing region stays None."""
        def load(conn):
            rows = conn.execute(
                "SELECT region, seller_type, CASE WHEN vat = 1 THEN 'yes' ELSE 'no' END AS vat, "
                "COUNT(*) AS n FROM listings WHERE seller_type IS NOT NULL GROUP BY 1, 2, 3 "
                "ORDER BY n DESC, 1, 2, 3"
            ).fetchall()
            total = sum(row["n"] for row in rows)
            kept, covered = [], 0
            for row in rows:
                if total and covered / total >= coverage:
                    break
                kept.append(row)
                covered += row["n"]
            return [
                {"region": row["region"], "seller_type": row["seller_type"], "vat": row["vat"],
                 "weight": row["n"] / covered}
                for row in kept
            ]
        return self._static(f"context:{coverage}", load)

    def _trends(self) -> dict:
        """Per-model evolution over the *complete* collection days, cached per DB version.

        A partial collection (far fewer listings than the others) has a different mix
        of cars, so comparing its median with a full day would invent huge changes.
        """
        def load(conn):
            daily = {}
            # Same rule as _DAILY (last valid observation per listing and day), but the
            # ordered scan is much cheaper than window functions over the whole table.
            for row in conn.execute(
                _BASE.format(filters="") + "SELECT make, model_family, " + _TREND_COLUMNS + " FROM valid_observations ORDER BY observed_jd, snapshot_id"
            ):
                daily[row["source"], row["listing_id"], row["date"]] = row
            per_day = Counter(key[2] for key in daily)
            threshold = COMPLETE_DAY_SHARE * max(per_day.values(), default=0)
            models = {}
            for (source, listing_id, day), row in daily.items():
                make, model = row["make"], row["model_family"]
                if not (isinstance(make, str) and make.strip() and isinstance(model, str) and model.strip()):
                    continue
                entry = models.setdefault((make, model), {"listings": set(), "days": {}})
                entry["listings"].add((source, listing_id))
                if per_day[day] >= threshold:
                    entry["days"].setdefault(day, []).append(row)
            items = [_trend(make, model, len(entry["listings"]), entry["days"])
                     for (make, model), entry in sorted(models.items()) if entry["days"]]
            reliable = [item["change_pct"] for item in items if item["reliable"]]
            return {"items": items, "days": sorted(day for day, count in per_day.items() if count >= threshold),
                    "market_change_pct": median(reliable) if reliable else None}
        with self._trends_lock:  # Concurrent first requests must not repeat the full scan.
            return self._static("trends", load)

    def trends(self, *, make=None, order="name", limit=12, page=1, query=None) -> dict:
        """One page of the price evolution per model, alphabetically or ranked by the change.

        Without ``make`` or ``query`` only models with enough listings on both compared
        days are included; with them every matching model is listed. ``query`` matches a
        model whose name, or any word of it, starts with the text (``gl`` finds GLA, GLC,
        GLE), ignoring case, diacritics, spaces and hyphens; ``make model`` also works. In the rankings unreliable
        models are last and changes larger than their own margin of error come first.
        """
        ranking = self._trends()
        items = ranking["items"]
        if make:
            items = [item for item in items if item["make"] == make]
        if query and _search_key(query):
            items = [item for item in items if _model_matches(item["make"], item["model_family"], query)]
        elif not make:
            items = [item for item in items if item["reliable"]]
        if order == "down":
            items = [item for item in items if (item["change_pct"] or 0) < 0]
        elif order == "up":
            items = [item for item in items if (item["change_pct"] or 0) > 0]
        key = {
            "name": None,
            "variation": lambda item: -(item["variation_pct"] or 0),
            "down": lambda item: item["change_pct"],
            "up": lambda item: -item["change_pct"],
        }[order]
        if key is None:
            items.sort(key=lambda item: (item["make"].casefold(), item["model_family"].casefold()))
        else:
            items.sort(key=lambda item: (not item["reliable"], not item["clear"], key(item), -item["total"]))
        page = min(max(1, page), max(1, math.ceil(len(items) / limit)))
        return {"items": items[(page - 1) * limit:page * limit], "total": len(items), "page": page, "min_listings": TREND_MIN_LISTINGS,
                "market_change_pct": ranking["market_change_pct"]}

    def featured(self, count=4, seed=None) -> list[dict]:
        """A random sample of popular models, with the same figures as ``trends``."""
        trends = {(item["make"], item["model_family"]): item for item in self._trends()["items"]}
        candidates = [key for item in self.popular_models()
                      if (key := (item["make"], item["model_family"])) in trends]
        return [trends[key] for key in random.Random(seed).sample(candidates, min(count, len(candidates)))]

    def listing_history(self, source, listing_id) -> dict | None:
        """None means absent *or outside the valid exploration population*."""
        query, params, applied = self._selection({"source": source, "listing_id": listing_id})
        # Both identity components are mandatory; blank/None must never mean 'all listings'.
        if len(applied) != 2:
            return None
        with self._connection() as conn:
            latest = conn.execute(
                query + _LATEST + f"SELECT {_PUBLIC_SELECT} FROM latest", params
            ).fetchone()
            if latest is None:
                return None
            history = [dict(row) for row in conn.execute(
                query + _DAILY + "SELECT date, scraped_at, price_eur FROM daily ORDER BY date",
                params,
            )]
        return {"listing": _listing(latest), "history": history, "policy": _policy(applied)}
