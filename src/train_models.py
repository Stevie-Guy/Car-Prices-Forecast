"""Antrenare si comparatie modele de predictie a pretului.

Modele: Regresie Liniara (Ridge), Retea Neuronala (MLPRegressor), Gradient Boosting
(HistGradientBoostingRegressor). Toate prezic log(pret).

Metodologie:
  * fiecare snapshot primeste ponderea 1 / (nr. snapshot-uri ale anuntului), ca fiecare
    anunt sa conteze la fel (si la antrenare, si in metrici);
  * split 80/20 grupat pe anunt; modelul se alege dupa MAE din GroupKFold pe setul de
    antrenare, iar setul de test este folosit o singura data, la final.

Rulare:
    python src/train_models.py              # CV cu 3 fold-uri
    python src/train_models.py --cv-folds 0 # fara CV (alegere dupa test, mai rapid)
"""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.base import clone  # noqa: E402
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor  # noqa: E402
from sklearn.ensemble import HistGradientBoostingRegressor  # noqa: E402
from sklearn.impute import SimpleImputer  # noqa: E402
from sklearn.linear_model import Ridge  # noqa: E402
from sklearn.model_selection import GroupKFold, GroupShuffleSplit  # noqa: E402
from sklearn.neural_network import MLPRegressor  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler  # noqa: E402

DB_PATH = Path("data/cars_normalized.db")
MODELS_DIR = Path("models")
REPORTS_DIR = Path("reports")
EUR_TO_RON = 4.97
CURRENT_YEAR = 2026
MAX_DAYS_ON_MARKET = 730  # plafonam la 2 ani (autoro are anunturi publicate din 2017)
DEFAULT_CV_FOLDS = 3
RANDOM_STATE = 42

NUM_FEATURES = ["car_age", "mileage_km", "engine_cc", "power_hp", "days_on_market"]
CAT_FEATURES = ["make", "model_family", "fuel", "region", "seller_type", "vat"]

# Pastram TOATE inregistrarile din snapshots (evolutia pretului in timp)
SQL_QUERY = """
SELECT
    l.source,
    l.listing_id,
    l.make,
    l.model_family,
    l.year,
    l.mileage_km,
    l.fuel,
    l.engine_cc,
    l.power_hp,
    l.vat,
    l.region,
    l.seller_type,
    l.created_at,
    s.scraped_at,
    s.price,
    s.currency
FROM listings l
JOIN snapshots s
  ON l.source = s.source AND l.listing_id = s.listing_id
"""


def load_data(db_path: Path) -> pd.DataFrame:
    if not db_path.exists():
        raise FileNotFoundError(
            f"Nu am gasit {db_path}. Ruleaza mai intai: python src/normalize_data.py"
        )

    # Deschidem baza strict read-only ca sa nu modificam nimic
    with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as conn:
        df = pd.read_sql_query(SQL_QUERY, conn)

    raw_rows = len(df)

    for col in ["year", "mileage_km", "engine_cc", "power_hp", "price"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Conversie RON/LEI -> EUR
    curr = df["currency"].fillna("").str.strip().str.upper()
    is_eur = curr.isin(["EUR", "EURO", "€"])
    is_ron = curr.isin(["RON", "LEI"])
    df = df[is_eur | is_ron].copy()
    df.loc[is_ron[df.index], "price"] = df.loc[is_ron[df.index], "price"] / EUR_TO_RON

    # Filtram doar valori evident imposibile (outlieri extremi)
    df = df[
        df["price"].between(500, 150_000)
        & df["year"].between(1990, CURRENT_YEAR)
        & (df["mileage_km"].isna() | df["mileage_km"].between(0, 1_000_000))
        & (df["power_hp"].isna() | df["power_hp"].between(20, 1200))
        & (df["engine_cc"].isna() | df["engine_cc"].between(500, 8000))
    ].copy()

    df["car_age"] = CURRENT_YEAR - df["year"]

    # Zile de cand anuntul este activ la momentul fiecarui snapshot.
    # Folosim created_at (data publicarii pe site), NU first_seen (prima vizita a scraperului,
    # cel mai devreme 2026-10-20), altfel anunturile mai vechi ar aparea cu ~0 zile.
    # Datele invalide (lipsa, 1970, in viitorul snapshot-ului) devin NaN -> imputate + indicator.
    scraped_dt = pd.to_datetime(df["scraped_at"], errors="coerce", utc=True)
    created_dt = pd.to_datetime(df["created_at"], errors="coerce", utc=True)
    days = (scraped_dt - created_dt).dt.total_seconds() / 86400.0
    valid = (created_dt.dt.year >= 2000) & (days >= -1)
    df["days_on_market"] = days.where(valid).clip(lower=0, upper=MAX_DAYS_ON_MARKET)

    # Site-urile marcheaza doar "TVA deductibil" = da; lipsa marcajului inseamna practic "nu".
    df["vat"] = np.where(df["vat"] == 1, "yes", "no")
    df["listing_key"] = df["source"].astype(str) + "_" + df["listing_id"].astype(str)

    # Fiecare anunt are ponderea totala 1, indiferent cate snapshot-uri are
    # (altfel anunturile vazute de 4 ori ar conta de 4 ori mai mult).
    df["weight"] = 1.0 / df.groupby("listing_key")["listing_key"].transform("size")

    df = df.reset_index(drop=True)
    print(f"Total snapshot-uri citite:    {raw_rows:,}")
    print(f"Total snapshot-uri pastrate:  {len(df):,}")
    print(f"Anunturi unice in dataset:    {df['listing_key'].nunique():,}")
    return df


def build_linear_preprocessor() -> ColumnTransformer:
    """Pentru Ridge si MLP: imputare + standardizare + one-hot."""
    return ColumnTransformer(
        transformers=[
            (
                "num",
                Pipeline([
                    # add_indicator=True semnaleaza modelului cand engine_cc / power_hp sunt NULL
                    ("imputer", SimpleImputer(strategy="median", add_indicator=True)),
                    ("scaler", StandardScaler()),
                ]),
                NUM_FEATURES,
            ),
            (
                "cat",
                Pipeline([
                    ("imputer", SimpleImputer(strategy="constant", fill_value="unknown")),
                    ("ohe", OneHotEncoder(handle_unknown="ignore", min_frequency=20)),
                ]),
                CAT_FEATURES,
            ),
        ]
    )


def build_tree_preprocessor() -> ColumnTransformer:
    """Pentru HistGradientBoosting: NaN-urile numerice raman (le trateaza nativ),
    categoriile devin coduri ordinale (max 250 < max_bins=255); necunoscutele -> -1 = lipsa."""
    return ColumnTransformer(
        transformers=[
            ("num", "passthrough", NUM_FEATURES),
            (
                "cat",
                Pipeline([
                    ("imputer", SimpleImputer(strategy="constant", fill_value="unknown")),
                    (
                        "ord",
                        OrdinalEncoder(
                            handle_unknown="use_encoded_value",
                            unknown_value=-1,
                            min_frequency=20,
                            max_categories=250,
                        ),
                    ),
                ]),
                CAT_FEATURES,
            ),
        ]
    )


def log_target(regressor) -> TransformedTargetRegressor:
    return TransformedTargetRegressor(regressor=regressor, func=np.log1p, inverse_func=np.expm1)


def build_models() -> dict:
    n_num, n_cat = len(NUM_FEATURES), len(CAT_FEATURES)
    return {
        "Regresie Liniara": Pipeline([
            ("prep", build_linear_preprocessor()),
            ("reg", log_target(Ridge(alpha=10.0))),
        ]),
        "Retea Neuronala": Pipeline([
            ("prep", build_linear_preprocessor()),
            (
                "reg",
                log_target(
                    MLPRegressor(
                        hidden_layer_sizes=(128, 64),
                        activation="relu",
                        alpha=0.01,
                        batch_size=256,
                        learning_rate_init=0.001,
                        max_iter=200,
                        early_stopping=True,
                        validation_fraction=0.1,
                        n_iter_no_change=8,
                        random_state=RANDOM_STATE,
                    )
                ),
            ),
        ]),
        "Gradient Boosting": Pipeline([
            ("prep", build_tree_preprocessor()),
            (
                "reg",
                log_target(
                    HistGradientBoostingRegressor(
                        learning_rate=0.1,
                        max_iter=1000,
                        max_leaf_nodes=63,
                        min_samples_leaf=20,
                        l2_regularization=1.0,
                        categorical_features=list(range(n_num, n_num + n_cat)),
                        early_stopping=True,
                        validation_fraction=0.1,
                        n_iter_no_change=20,
                        random_state=RANDOM_STATE,
                    )
                ),
            ),
        ]),
    }


def evaluate(y_true, y_pred, sample_weight=None) -> dict:
    """Metrici ponderate (cu ponderea per anunt, fiecare anunt conteaza la fel)."""
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.clip(np.asarray(y_pred, dtype=float), 100, 300_000)
    w = np.ones_like(y_true) if sample_weight is None else np.asarray(sample_weight, dtype=float)

    err = y_true - y_pred
    mae = np.average(np.abs(err), weights=w)
    rmse = np.sqrt(np.average(err ** 2, weights=w))
    mean_true = np.average(y_true, weights=w)
    r2 = 1.0 - np.sum(w * err ** 2) / np.sum(w * (y_true - mean_true) ** 2)
    mape = np.average(np.abs(err / y_true), weights=w) * 100
    return {
        "MAE_EUR": round(float(mae), 2),
        "RMSE_EUR": round(float(rmse), 2),
        "R2": round(float(r2), 4),
        "MAPE_pct": round(float(mape), 2),
    }


def fit_model(model: Pipeline, X: pd.DataFrame, y: pd.Series, w: pd.Series) -> Pipeline:
    return model.fit(X, y, reg__sample_weight=w.to_numpy())


def cross_validate_models(models: dict, X, y, w, groups, n_folds: int) -> dict:
    """GroupKFold doar pe setul de antrenare -> media si deviatia standard a metricilor."""
    gkf = GroupKFold(n_splits=n_folds, shuffle=True, random_state=RANDOM_STATE)
    folds = list(gkf.split(X, y, groups=groups))
    cv_results = {}
    for name, model in models.items():
        fold_metrics = []
        for i, (tr, va) in enumerate(folds, start=1):
            fitted = fit_model(clone(model), X.iloc[tr], y.iloc[tr], w.iloc[tr])
            m = evaluate(y.iloc[va], fitted.predict(X.iloc[va]), w.iloc[va])
            fold_metrics.append(m)
            print(f"  [CV] {name:18s} fold {i}/{n_folds} -> MAE: {m['MAE_EUR']:,.0f} EUR | MAPE: {m['MAPE_pct']:.2f}%")
        summary = {}
        for key in fold_metrics[0]:
            vals = np.array([fm[key] for fm in fold_metrics])
            summary[key] = {"mean": round(float(vals.mean()), 4), "std": round(float(vals.std()), 4)}
        cv_results[name] = summary
    return cv_results


def known_categories(df: pd.DataFrame) -> dict:
    """Categoriile vazute la antrenare, folosite de predict_price.py pentru validarea input-ului.
    Ordonate dupa numarul de anunturi (cele mai frecvente primele)."""
    listings = df.drop_duplicates("listing_key")
    cats = {
        col: listings[col].dropna().astype(str).value_counts().index.tolist() for col in CAT_FEATURES
    }
    pairs = listings[["make", "model_family"]].dropna().astype(str)
    cats["models_by_make"] = {
        make: group["model_family"].value_counts().index.tolist() for make, group in pairs.groupby("make")
    }
    return cats


def data_period(df: pd.DataFrame) -> str:
    """Perioada snapshot-urilor, ex. 'oct-dec 2026' (afisata de predict_price.py)."""
    months = ["ian", "feb", "mar", "apr", "mai", "iun", "iul", "aug", "sep", "oct", "noi", "dec"]
    dates = pd.to_datetime(df["scraped_at"], errors="coerce", utc=True).dropna()
    start, end = dates.min(), dates.max()
    if start.year == end.year:
        return f"{months[start.month - 1]}-{months[end.month - 1]} {end.year}"
    return f"{months[start.month - 1]} {start.year} - {months[end.month - 1]} {end.year}"


def save_comparison_plot(results: dict, y_test: pd.Series, preds_map: dict, out_path: Path):
    colors = ["#4285f4", "#34a853", "#fbbc05", "#ea4335"]
    names = list(results.keys())
    maes = [results[n]["MAE_EUR"] for n in names]
    mapes = [results[n]["MAPE_pct"] for n in names]

    fig, axes = plt.subplots(1, 2, figsize=(14, 5))

    bars = axes[0].bar(names, maes, color=colors[: len(names)], width=0.5)
    axes[0].set_title("Comparatie modele (MAE pe setul de test, EUR)")
    axes[0].set_ylabel("MAE (EUR) - mai mic = mai bun")
    axes[0].set_ylim(0, max(maes) * 1.25)
    axes[0].grid(axis="y", linestyle="--", alpha=0.4)
    for bar, mae, mape in zip(bars, maes, mapes):
        axes[0].text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + max(maes) * 0.02,
            f"{mae:,.0f} EUR\n(MAPE: {mape:.1f}%)",
            ha="center",
            va="bottom",
            fontweight="bold",
        )

    rng = np.random.default_rng(RANDOM_STATE)
    idx = rng.choice(len(y_test), size=min(2500, len(y_test)), replace=False)
    y_s = y_test.iloc[idx].values
    for name, color in zip(names, colors):
        axes[1].scatter(y_s, preds_map[name][idx], alpha=0.2, s=10, label=name, color=color)
    limit = min(100_000, float(np.percentile(y_s, 99)))
    axes[1].plot([0, limit], [0, limit], "r--", linewidth=1.5, label="Predictie perfecta")
    axes[1].set_xlim(0, limit)
    axes[1].set_ylim(0, limit)
    axes[1].set_title("Pret Real vs. Pret Prezis (EUR)")
    axes[1].set_xlabel("Pret Real (EUR)")
    axes[1].set_ylabel("Pret Prezis (EUR)")
    axes[1].legend()
    axes[1].grid(linestyle="--", alpha=0.4)

    plt.tight_layout()
    plt.savefig(out_path, dpi=150)
    plt.close()


def parse_args():
    parser = argparse.ArgumentParser(description="Antrenare si comparatie modele de pret.")
    parser.add_argument(
        "--cv-folds",
        type=int,
        default=DEFAULT_CV_FOLDS,
        help="Nr. de fold-uri GroupKFold pe train (0 = fara CV, alegere dupa test).",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    MODELS_DIR.mkdir(exist_ok=True)
    REPORTS_DIR.mkdir(exist_ok=True)

    df = load_data(DB_PATH)
    X = df[NUM_FEATURES + CAT_FEATURES]
    y = df["price"]
    w = df["weight"]
    groups = df["listing_key"]

    # Split 80/20 grupat pe anunt: pastram toate snapshot-urile, dar fara data leakage
    gss = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=RANDOM_STATE)
    train_idx, test_idx = next(gss.split(X, y, groups=groups))
    X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
    y_train, y_test = y.iloc[train_idx], y.iloc[test_idx]
    w_train, w_test = w.iloc[train_idx], w.iloc[test_idx]

    models = build_models()

    cv_results = None
    if args.cv_folds >= 2:
        print(f"\n=== Validare incrucisata: GroupKFold cu {args.cv_folds} fold-uri pe setul de antrenare ===")
        cv_results = cross_validate_models(
            models, X_train, y_train, w_train, groups.iloc[train_idx], args.cv_folds
        )
        for name, s in cv_results.items():
            print(
                f"  {name:18s} -> MAE: {s['MAE_EUR']['mean']:,.0f} ± {s['MAE_EUR']['std']:,.0f} EUR | "
                f"MAPE: {s['MAPE_pct']['mean']:.2f} ± {s['MAPE_pct']['std']:.2f}%"
            )

    results = {}
    preds_map = {}
    print("\n=== Rezultate pe setul de test (20% din anunturi, metrici ponderate per anunt) ===")
    for name, model in models.items():
        print(f"Antrenez {name} pe tot setul de antrenare...")
        fit_model(model, X_train, y_train, w_train)
        preds = np.clip(model.predict(X_test), 100, 300_000)
        metrics = evaluate(y_test, preds, w_test)
        results[name] = metrics
        preds_map[name] = preds
        print(
            f"  {name:18s} -> MAE: {metrics['MAE_EUR']:,.0f} EUR | "
            f"RMSE: {metrics['RMSE_EUR']:,.0f} EUR | "
            f"R2: {metrics['R2']:.4f} | MAPE: {metrics['MAPE_pct']:.2f}%"
        )

    # Alegerea modelului se face pe CV (nu pe test), ca rezultatul de test sa ramana nepartinitor
    if cv_results:
        best_name = min(cv_results, key=lambda n: cv_results[n]["MAE_EUR"]["mean"])
        selection = f"MAE medie GroupKFold ({args.cv_folds} fold-uri) pe train"
    else:
        best_name = min(results, key=lambda n: results[n]["MAE_EUR"])
        selection = "MAE pe test (fara CV)"

    model_path = MODELS_DIR / "best_price_model.joblib"
    shared = {
        "current_year": CURRENT_YEAR,
        "known_categories": known_categories(df.iloc[train_idx]),
        "data_period": data_period(df),
    }
    joblib.dump(
        {"model_name": best_name, "pipeline": models[best_name], "metrics": results[best_name], **shared},
        model_path,
    )
    # Toate modelele, ca interfata web sa le poata compara; modelul ales ramane implicit.
    all_models_path = MODELS_DIR / "price_models.joblib"
    joblib.dump(
        {
            "best_model": best_name,
            "models": {name: {"pipeline": models[name], "metrics": results[name]} for name in models},
            **shared,
        },
        all_models_path,
    )

    with open(REPORTS_DIR / "model_comparison.json", "w", encoding="utf-8") as f:
        json.dump(
            {
                "total_snapshots_used": len(df),
                "unique_listings": int(df["listing_key"].nunique()),
                "weighting": "1 / nr_snapshot-uri per anunt (antrenare + metrici)",
                "selection": selection,
                "cv_results": cv_results,
                "test_results": results,
                "best_model": best_name,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )

    save_comparison_plot(results, y_test, preds_map, REPORTS_DIR / "model_comparison.png")
    print(f"\nCel mai bun model ({best_name}, ales dupa {selection}) salvat in: {model_path}")
    print(f"Toate modelele salvate in: {all_models_path}")
    print("Raport + grafic salvate in: reports/model_comparison.json si reports/model_comparison.png")


if __name__ == "__main__":
    main()
