"""Local HTTP adapter: browser -> shared inference / SQLite read-only.

Run: python -m uvicorn src.web_api:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .inference import CONTEXT_FIELDS, LIMITS, build_features, predict_car_mix, price_interval
from .predict_price import match_category
from .web_data import MarketData
from .web_model import PriceModel

ROOT = Path(__file__).resolve().parent.parent
CATEGORY_FIELDS = ("make", "model_family", "fuel", "region", "seller_type", "vat")
Category = Annotated[str, Field(min_length=1, max_length=100)]


class PredictionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    make: Category
    model_family: Category
    year: Annotated[int, Field(ge=1990, le=2100)]
    mileage_km: Annotated[int, Field(ge=0, le=1_000_000)]
    fuel: Category
    # Measured on held-out listings: together they change the error by ~60 EUR, so they are optional.
    region: Category | None = None
    seller_type: Category | None = None
    vat: Literal["yes", "no"] | None = None
    engine_cc: Annotated[int | None, Field(ge=500, le=8000)] = None
    power_hp: Annotated[int | None, Field(ge=20, le=1200)] = None
    model_name: Annotated[str | None, Field(max_length=100)] = None
    allow_unknown_categories: bool = False


class ApiProblem(Exception):
    def __init__(self, status: int, code: str, message: str, fields=None):
        self.status, self.code, self.message = status, code, message
        self.fields = fields or {}


def error_response(status: int, code: str, message: str, fields=None):
    return JSONResponse(status_code=status, content={
        "error": {"code": code, "message": message, "fields": fields or {}},
    })


def _report(path: Path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        # Explicit public contract, not an arbitrary file download.
        keys = ("total_snapshots_used", "unique_listings", "weighting", "selection",
                "cv_results", "test_results", "best_model")
        return {key: value[key] for key in keys if key in value}
    except (OSError, ValueError, TypeError):
        return None


def create_app(db_path: Path | None = None, model_path: Path | None = None,
               report_path: Path | None = None, *, model_service=None) -> FastAPI:
    db = MarketData(db_path or Path(os.environ.get("CAR_DB_PATH", ROOT / "data/cars_normalized.db")))
    model_file = model_path or Path(os.environ.get("CAR_MODEL_PATH", ROOT / "models/best_price_model.joblib"))
    report_file = report_path or ROOT / "reports/model_comparison.json"

    def warm_trends():
        try:
            db.trends()
        except (sqlite3.Error, OSError):
            pass  # A missing DB is a supported state; the routes report it.

    @asynccontextmanager
    async def lifespan(application):
        # Exactly once per process, not per request. A missing model is a supported state.
        application.state.price_model = model_service or PriceModel(model_file)
        # The model ranking scans the whole DB (seconds); prepare it before the first visit.
        threading.Thread(target=warm_trends, daemon=True).start()
        yield

    application = FastAPI(title="Boleezi · API local", version="1.0.0", lifespan=lifespan)
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @application.exception_handler(ApiProblem)
    async def api_problem_handler(_request: Request, exc: ApiProblem):
        return error_response(exc.status, exc.code, exc.message, exc.fields)

    @application.exception_handler(RequestValidationError)
    async def validation_handler(_request: Request, exc: RequestValidationError):
        fields = {}
        for detail in exc.errors():
            field = str(detail["loc"][-1])
            kind, context = detail["type"], detail.get("ctx", {})
            if kind == "missing":
                message = "Completează acest câmp."
            elif kind == "greater_than_equal":
                message = f"Valoarea minimă este {context['ge']}."
            elif kind == "less_than_equal":
                message = f"Valoarea maximă este {context['le']}."
            elif kind in ("int_type", "int_parsing"):
                message = "Introdu un număr întreg, fără unități."
            elif kind == "extra_forbidden":
                message = "Câmpul nu este acceptat."
            elif kind == "literal_error":
                message = "Selectează una dintre opțiunile acceptate."
            elif kind in ("string_too_short", "string_type"):
                message = "Completează o valoare text."
            else:
                message = "Valoare invalidă. Verifică formatul și limitele câmpului."
            fields[field] = {"message": message}
        return error_response(422, "validation_error", "Verifică datele introduse.", fields)

    @application.exception_handler(sqlite3.Error)
    async def database_handler(_request: Request, _exc: sqlite3.Error):
        return error_response(503, "database_unavailable", "Baza de date nu este disponibilă sau nu are schema așteptată.")

    def model():
        return application.state.price_model

    def context_mix(known):
        """Market mix for empty region/seller/VAT; without a DB, the most frequent training value."""
        try:
            mix = db.context_mix()
        except (sqlite3.Error, OSError):
            mix = []
        if mix:
            return mix
        fallback = {field: (known.get(field) or [None])[0] for field in CONTEXT_FIELDS}
        return [{**fallback, "weight": 1.0}] if all(fallback.values()) else []

    def require_database():
        health = db.health()
        if not health["available"]:
            raise ApiProblem(503, "database_unavailable", health["message"])

    @application.get("/api/health")
    def health():
        return {"database": db.health(), "model": model().metadata()}

    @application.get("/api/metadata")
    def metadata():
        database = db.health()
        dataset, db_categories = None, {key: [] for key in CATEGORY_FIELDS}
        db_categories["models_by_make"] = {}
        if database["available"]:
            try:
                dataset, db_categories = db.metadata(), db.categories()
            except sqlite3.Error:
                database = {"available": False, "message": "Baza de date nu are schema așteptată."}
        known = (model().bundle or {}).get("known_categories") or {}
        categories = {key: known.get(key) or db_categories[key] for key in (*CATEGORY_FIELDS, "models_by_make")}
        complete = all(known.get(key) for key in (*CATEGORY_FIELDS, "models_by_make"))
        source = "model" if complete else ("mixed" if known else ("database" if database["available"] else "unavailable"))
        warning = None if complete else (
            "Unele opțiuni provin din baza de date, nu din metadata modelului. "
            "Prezența în DB nu confirmă că o categorie a fost văzută la antrenare."
        )
        limits = {key: dict(value) for key, value in LIMITS.items()}
        if model().bundle:
            limits["year"]["max"] = model().bundle["current_year"]
        return {
            "model": model().metadata(), "database": database,
            "categories": categories, "category_source": source, "category_warning": warning,
            "exploration_categories": db_categories, "limits": limits, "exploration_limits": LIMITS, "dataset": dataset,
            "report": _report(report_file),
        }

    @application.post("/api/predict")
    def predict(payload: PredictionInput):
        service = model()
        if service.bundle is None:
            raise ApiProblem(503, "model_unavailable", service.message)
        bundle = service.get(payload.model_name)
        if bundle is None:
            raise ApiProblem(422, "validation_error", "Modelul ales nu este disponibil.", {
                "model_name": {"message": "Alege unul dintre modelele disponibile."},
            })
        values = payload.model_dump(exclude={"allow_unknown_categories", "model_name"})
        if values["year"] > bundle["current_year"]:
            raise ApiProblem(422, "validation_error", "Anul depășește anul de referință al modelului.", {
                "year": {"message": f"Alege un an între 1990 și {bundle['current_year']}."},
            })
        known = bundle.get("known_categories") or {}
        unknown, warnings_list = {}, []
        for field in CATEGORY_FIELDS:
            if values[field] is None:
                continue  # optional field left empty: averaged over the market mix below
            options = known.get(field)
            if field == "model_family" and known.get("models_by_make"):
                options = known["models_by_make"].get(values["make"], [])
            if options is None or (not options and field != "model_family"):
                warnings_list.append(f"Categoria {field} nu poate fi verificată: metadata de antrenare lipsește.")
                continue
            canonical, suggestions = match_category(values[field], options)
            if canonical is not None:
                values[field] = canonical
            else:
                unknown[field] = {
                    "message": "Valoarea nu apare în categoriile cunoscute ale modelului. Confirmă utilizarea sau alege o sugestie.",
                    "suggestions": suggestions,
                }
        if unknown and not payload.allow_unknown_categories:
            raise ApiProblem(422, "unknown_categories", "Confirmă explicit categoriile nevăzute înainte de estimare.", unknown)
        for field in unknown:
            warnings_list.append(f"Categorie nevăzută la antrenare: {field} = {values[field]}. Estimarea poate fi mai puțin fiabilă.")
        try:
            price = predict_car_mix(bundle["pipeline"], build_features(values, bundle["current_year"]),
                                    context_mix(known))
        except Exception:
            raise ApiProblem(503, "inference_failed", "Modelul nu a putut produce o estimare validă pentru aceste date. Nu s-a generat un preț de rezervă.") from None
        margin = price_interval(price, bundle["metrics"]["MAE_EUR"])
        if not margin["available"]:
            warnings_list.append("Limita de 500 EUR face marja euristică necoerentă pentru acest preț; marja nu este afișabilă.")
        used = {key: bundle.get(key) for key in ("model_name", "current_year", "data_period", "metrics")}
        return {"price_eur": price, "interval": margin, "model": used,
                "input": values, "warnings": warnings_list}

    @application.get("/api/explore")
    def explore(
        make: Annotated[str | None, Query(max_length=100)] = None,
        model_family: Annotated[str | None, Query(max_length=100)] = None,
        fuel: Annotated[str | None, Query(max_length=100)] = None,
        region: Annotated[str | None, Query(max_length=100)] = None,
        source: Annotated[str | None, Query(max_length=30)] = None,
        year_min: Annotated[int | None, Query(ge=1990, le=2026)] = None,
        year_max: Annotated[int | None, Query(ge=1990, le=2026)] = None,
        page: Annotated[int, Query(ge=1, le=100_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
        sort: Literal["recent", "price_asc", "price_desc"] = "recent",
    ):
        require_database()
        if year_min is not None and year_max is not None and year_min > year_max:
            raise ApiProblem(422, "validation_error", "Intervalul de ani este inversat.", {
                "year_max": {"message": "Anul maxim trebuie să fie cel puțin egal cu anul minim."},
            })
        return db.explore(make=make, model_family=model_family, fuel=fuel, region=region, source=source,
                          year_min=year_min, year_max=year_max, page=page, page_size=page_size, sort=sort)

    @application.get("/api/similar")
    def similar(
        make: Annotated[str, Query(min_length=1, max_length=100)],
        model_family: Annotated[str, Query(min_length=1, max_length=100)],
        fuel: Annotated[str, Query(min_length=1, max_length=100)],
        year: Annotated[int, Query(ge=1990, le=2100)],
        mileage_km: Annotated[int, Query(ge=0, le=1_000_000)],
        power_hp: Annotated[int | None, Query(ge=20, le=1200)] = None,
        engine_cc: Annotated[int | None, Query(ge=500, le=8000)] = None,
        limit: Annotated[int, Query(ge=1, le=20)] = 6,
    ):
        require_database()
        return db.similar(make=make, model_family=model_family, fuel=fuel, year=year, mileage_km=mileage_km,
                          power_hp=power_hp, engine_cc=engine_cc, limit=limit)

    @application.get("/api/featured")
    def featured(count: Annotated[int, Query(ge=1, le=8)] = 4):
        require_database()
        return {"items": db.featured(count)}

    @application.get("/api/trends")
    def trends(
        make: Annotated[str | None, Query(max_length=100)] = None,
        order: Literal["name", "variation", "down", "up"] = "name",
        limit: Annotated[int, Query(ge=1, le=500)] = 12,
        page: Annotated[int, Query(ge=1, le=100_000)] = 1,
        q: Annotated[str | None, Query(max_length=100)] = None,
    ):
        require_database()
        return db.trends(make=make, order=order, limit=limit, page=page, query=q)

    @application.get("/api/listings/{source}/{listing_id}")
    def listing_history(source: str, listing_id: str):
        require_database()
        if len(source) > 30 or len(listing_id) > 100:
            raise ApiProblem(404, "listing_not_found", "Anunțul nu a fost găsit în această sursă.")
        result = db.listing_history(source, listing_id)
        if result is None:
            raise ApiProblem(404, "listing_not_found", "Anunțul nu a fost găsit în această sursă.")
        return result

    # Build once with npm run build; serving static frontend never exposes data/ or models/.
    dist = ROOT / "frontend/dist"
    if dist.is_dir():
        application.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return application


app = create_app()
