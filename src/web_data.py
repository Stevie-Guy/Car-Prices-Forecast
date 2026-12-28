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

from contextlib import closing, contextmanager
from copy import deepcopy
import json
import math
from pathlib import Path
import re
import sqlite3


MIN_PRICE_EUR = 500
MAX_PRICE_EUR = 150_000
RON_PER_EUR = 4.97
MIN_YEAR = 1990
MAX_YEAR = 2026  # Match train_models.CURRENT_YEAR, not the server's wall clock.
MAX_PAGE_SIZE = 100

PUBLIC_FIELDS = (
    "source", "listing_id", "title", "make", "model_family", "year", "mileage_km",
    "fuel", "region", "seller_type", "engine_cc", "power_hp", "vat", "price_eur",
    "scraped_at",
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
           {_sql_number('l.power_hp')} AS power_hp, l.vat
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
_PUBLIC_SELECT = ", ".join(PUBLIC_FIELDS)


def _listing(row):
    result = {key: row[key] for key in PUBLIC_FIELDS}
    for key in ("year", "mileage_km", "engine_cc", "power_hp"):
        value = result[key]
        if value is not None and value == int(value):
            result[key] = int(value)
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


class MarketData:
    """One connection/read transaction per call; safe to share between HTTP threads."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path).resolve()
        self._static_cache = {}  # At most two entries, never keyed by user filters.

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
            items, series = [], []
            if total:
                items = [_listing(row) for row in conn.execute(
                    query + _LATEST + f"SELECT {_PUBLIC_SELECT} FROM latest "
                    f"ORDER BY {order}, source, listing_id LIMIT ? OFFSET ?",
                    [*params, page_size, (page - 1) * page_size],
                )]
                series = [dict(row) for row in conn.execute(query + _SERIES, params)]
        return {
            "items": items, "total": total, "page": page, "page_size": page_size,
            "series": series, "policy": _policy(applied),
        }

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
