from pathlib import Path
import joblib
import numpy as np
import pandas as pd

MODEL_PATH = Path("models/best_price_model.joblib")


def ask_str(prompt: str, default: str) -> str:
    val = input(f"{prompt} [{default}]: ").strip()
    return val if val else default


def ask_float(prompt: str, default: float | None) -> float:
    hint = str(default) if default is not None else "gol = necunoscut"
    while True:
        val = input(f"{prompt} [{hint}]: ").strip()
        if not val:
            return np.nan if default is None else float(default)
        try:
            return float(val.replace(",", "."))
        except ValueError:
            print("  Introdu un numar valid (sau apasa Enter).")


def main():
    if not MODEL_PATH.exists():
        print("Modelul nu exista inca. Ruleaza mai intai: python src/train_models.py")
        return

    bundle = joblib.load(MODEL_PATH)
    model = bundle["pipeline"]
    current_year = bundle["current_year"]
    metrics = bundle["metrics"]

    print(f"\nModel incarcat: {bundle['model_name']}")
    print(
        f"Performanta pe test -> MAE: {metrics['MAE_EUR']:,.0f} EUR | "
        f"RMSE: {metrics['RMSE_EUR']:,.0f} EUR | R2: {metrics['R2']:.4f} | "
        f"MAPE: {metrics['MAPE_pct']:.2f}%"
    )
    print("Introdu datele masinii (apasa Enter pentru valorile implicite):\n")

    while True:
        make = ask_str("Marca (ex. BMW, Volkswagen, Dacia, Audi)", "BMW")
        model_family = ask_str("Model (ex. Seria 3, Golf, Logan, A4)", "Seria 3")
        year = ask_float("An fabricatie", 2019)
        mileage_km = ask_float("Rulaj (km)", 180000)
        fuel = ask_str(
            "Combustibil (diesel/petrol/hybrid/plugin-hybrid/electric/petrol-lpg)",
            "diesel",
        ).lower()
        engine_cc = ask_float("Capacitate cilindrica (cmc, Enter = necunoscut)", 1995)
        power_hp = ask_float("Putere (CP, Enter = necunoscut)", 190)
        days_on_market = ask_float("Zile de cand e anuntul pe site", 0)
        region = ask_str("Judet (ex. Bucuresti, Cluj, Iasi)", "Bucuresti")
        seller_type = ask_str("Vanzator (PrivateSeller / ProfessionalSeller)", "PrivateSeller")
        vat_raw = ask_str("TVA deductibil? (da / nu)", "nu").lower()
        vat = "yes" if vat_raw in ("da", "yes", "1", "true") else "unknown"

        row = pd.DataFrame([{
            "car_age": current_year - year,
            "mileage_km": mileage_km,
            "engine_cc": engine_cc,
            "power_hp": power_hp,
            "days_on_market": days_on_market,
            "make": make,
            "model_family": model_family,
            "fuel": fuel,
            "region": region,
            "seller_type": seller_type,
            "vat": vat,
        }])

        predicted_price = float(np.clip(model.predict(row)[0], 100, 300_000))
        mae = metrics["MAE_EUR"]

        print("\n-----------------------------------------")
        print(f"Pret estimat:     {predicted_price:,.0f} EUR")
        print(
            f"Interval orient.: {max(500, predicted_price - mae):,.0f} - "
            f"{predicted_price + mae:,.0f} EUR (±MAE)"
        )
        print("-----------------------------------------\n")

        again = input("Estimezi alta masina? (da/nu) [da]: ").strip().lower()
        if again in ("nu", "n", "exit", "q"):
            break


if __name__ == "__main__":
    main()