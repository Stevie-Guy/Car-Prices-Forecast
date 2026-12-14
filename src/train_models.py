import json
import sqlite3
from pathlib import Path

import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

DB_PATH = Path("data/cars_normalized.db")
MODELS_DIR = Path("models")
REPORTS_DIR = Path("reports")
EUR_TO_RON = 4.97
CURRENT_YEAR = 2026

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
    l.first_seen,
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
    with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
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

    # Zile de cand anuntul este activ la momentul fiecarui snapshot
    scraped_dt = pd.to_datetime(df["scraped_at"], errors="coerce", utc=True)
    first_dt = pd.to_datetime(df["first_seen"], errors="coerce", utc=True)
    df["days_on_market"] = ((scraped_dt - first_dt).dt.total_seconds() / 86400.0).clip(lower=0)

    df["vat"] = df["vat"].map({1: "yes", 0: "no", 1.0: "yes", 0.0: "no"}).fillna("unknown")
    df["listing_key"] = df["source"].astype(str) + "_" + df["listing_id"].astype(str)

    print(f"Total snapshot-uri citite:    {raw_rows:,}")
    print(f"Total snapshot-uri pastrate:  {len(df):,}")
    print(f"Anunturi unice in dataset:    {df['listing_key'].nunique():,}")
    return df


def build_preprocessor() -> ColumnTransformer:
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


def evaluate(y_true: pd.Series, y_pred: np.ndarray) -> dict:
    y_pred = np.clip(y_pred, 100, 300_000)
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    r2 = float(r2_score(y_true, y_pred))
    mape = float(np.mean(np.abs((y_true - y_pred) / y_true)) * 100)
    return {
        "MAE_EUR": round(mae, 2),
        "RMSE_EUR": round(rmse, 2),
        "R2": round(r2, 4),
        "MAPE_pct": round(mape, 2),
    }


def save_comparison_plot(results: dict, y_test: pd.Series, preds_map: dict, out_path: Path):
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))

    names = list(results.keys())
    maes = [results[n]["MAE_EUR"] for n in names]
    mapes = [results[n]["MAPE_pct"] for n in names]

    bars = axes[0].bar(names, maes, color=["#4285f4", "#34a853"], width=0.5)
    axes[0].set_title("Regresie Liniara vs. Retea Neuronala (MAE in EUR)")
    axes[0].set_ylabel("MAE (EUR) - mai mic = mai bun")
    axes[0].set_ylim(0, max(maes) * 1.2)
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

    rng = np.random.default_rng(42)
    idx = rng.choice(len(y_test), size=min(2500, len(y_test)), replace=False)
    y_s = y_test.iloc[idx].values

    axes[1].scatter(y_s, preds_map["Regresie Liniara"][idx], alpha=0.25, s=12, label="Regresie Liniara", color="#4285f4")
    axes[1].scatter(y_s, preds_map["Retea Neuronala"][idx], alpha=0.25, s=12, label="Retea Neuronala", color="#34a853")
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


def main():
    MODELS_DIR.mkdir(exist_ok=True)
    REPORTS_DIR.mkdir(exist_ok=True)

    df = load_data(DB_PATH)
    X = df[NUM_FEATURES + CAT_FEATURES]
    y = df["price"]

    # Split 80/20 grupat pe anunt: pastram toate snapshot-urile, dar fara data leakage
    gss = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    train_idx, test_idx = next(gss.split(X, y, groups=df["listing_key"]))

    X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
    y_train, y_test = y.iloc[train_idx], y.iloc[test_idx]

    models = {
        "Regresie Liniara": Pipeline([
            ("prep", build_preprocessor()),
            (
                "reg",
                TransformedTargetRegressor(
                    regressor=Ridge(alpha=10.0),
                    func=np.log1p,
                    inverse_func=np.expm1,
                ),
            ),
        ]),
        "Retea Neuronala": Pipeline([
            ("prep", build_preprocessor()),
            (
                "reg",
                TransformedTargetRegressor(
                    regressor=MLPRegressor(
                        hidden_layer_sizes=(128, 64),
                        activation="relu",
                        alpha=0.01,
                        batch_size=256,
                        learning_rate_init=0.001,
                        max_iter=60,
                        early_stopping=True,
                        validation_fraction=0.1,
                        n_iter_no_change=8,
                        random_state=42,
                    ),
                    func=np.log1p,
                    inverse_func=np.expm1,
                ),
            ),
        ]),
    }

    results = {}
    preds_map = {}

    print("\n=== Rezultate pe setul de test (20% din anunturi, toate snapshot-urile) ===")
    for name, model in models.items():
        print(f"Antrenez {name}...")
        model.fit(X_train, y_train)
        preds = np.clip(model.predict(X_test), 100, 300_000)
        metrics = evaluate(y_test, preds)
        results[name] = metrics
        preds_map[name] = preds
        print(
            f"  {name:18s} -> MAE: {metrics['MAE_EUR']:,.0f} EUR | "
            f"RMSE: {metrics['RMSE_EUR']:,.0f} EUR | "
            f"R2: {metrics['R2']:.4f} | MAPE: {metrics['MAPE_pct']:.2f}%"
        )

    best_name = min(results, key=lambda n: results[n]["MAE_EUR"])
    model_path = MODELS_DIR / "best_price_model.joblib"
    joblib.dump(
        {
            "model_name": best_name,
            "pipeline": models[best_name],
            "current_year": CURRENT_YEAR,
            "metrics": results[best_name],
        },
        model_path,
    )

    with open(REPORTS_DIR / "model_comparison.json", "w", encoding="utf-8") as f:
        json.dump(
            {
                "total_snapshots_used": len(df),
                "unique_listings": int(df["listing_key"].nunique()),
                "results": results,
                "best_model": best_name,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )

    save_comparison_plot(results, y_test, preds_map, REPORTS_DIR / "model_comparison.png")
    print(f"\nCel mai bun model ({best_name}) salvat in: {model_path}")
    print("Raport + grafic salvate in: reports/model_comparison.json si reports/model_comparison.png")


if __name__ == "__main__":
    main()