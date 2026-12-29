"""Estimare interactiva a pretului unei masini cu modelul salvat de train_models.py.

Rulare (din radacina repo-ului):
    python src/predict_price.py
"""
import difflib
import re
from pathlib import Path

import joblib
import numpy as np

if __package__:
    from .inference import predict_car, price_interval
else:
    from inference import predict_car, price_interval

MODEL_PATH = Path("models/best_price_model.joblib")
MIN_YEAR = 1990
LINE = "-" * 60

# (valoare folosita de model, eticheta afisata, alte cuvinte acceptate la tastare)
FUEL_OPTIONS = [
    ("diesel", "motorina", ["diesel", "motorina"]),
    ("petrol", "benzina", ["petrol", "benzina"]),
    ("hybrid", "hibrid", ["hybrid", "hibrid"]),
    ("plugin-hybrid", "hibrid plug-in", ["plugin-hybrid", "plug-in", "plugin", "phev"]),
    ("electric", "electric", ["electric", "ev"]),
    ("petrol-lpg", "benzina + GPL", ["petrol-lpg", "gpl", "lpg"]),
]
SELLER_OPTIONS = [
    ("PrivateSeller", "persoana fizica", ["privateseller", "privat", "pf", "persoana fizica"]),
    ("ProfessionalSeller", "dealer / firma", ["professionalseller", "dealer", "firma", "parc"]),
]
YES = ("da", "d", "yes", "y", "1")
NO = ("nu", "n", "no", "0")


# ---------------------------------------------------------------- formatare


def fmt_int(value: float) -> str:
    """12345.6 -> '12.346' (separator de mii ca in romana)."""
    return f"{value:,.0f}".replace(",", ".")


# ---------------------------------------------------------------- citire input


def ask(prompt: str, default: str | None = None) -> str:
    hint = f" [{default}]" if default else ""
    val = input(f"{prompt}{hint}: ").strip()
    return val if val else (default or "")


def ask_int(
    prompt: str, default: int | None, low: int, high: int, optional: bool = False, thousands: bool = True
) -> float:
    """Numar intreg; accepta '180.000', '180 000' sau '180,000'.
    optional=True: Enter lasa campul necunoscut (NaN). thousands=False: fara separator (ex. anul)."""
    fmt = fmt_int if thousands else (lambda v: str(int(v)))
    hint = "Enter = necunoscut" if optional else (fmt(default) if default is not None else None)
    while True:
        val = input(f"{prompt}" + (f" [{hint}]" if hint else "") + ": ").strip()
        if not val:
            if optional:
                return np.nan
            if default is not None:
                return float(default)
            print("  Campul este obligatoriu.")
            continue
        digits = re.sub(r"[\s.,]", "", val)
        if not digits.isdigit():
            print("  Introdu doar cifre, de exemplu 180000.")
            continue
        number = int(digits)
        if not low <= number <= high:
            print(f"  Valoarea trebuie sa fie intre {fmt(low)} si {fmt(high)}.")
            continue
        return float(number)


def ask_yes_no(prompt: str, default: bool) -> bool:
    hint = "da/nu, Enter = " + ("da" if default else "nu")
    while True:
        val = input(f"{prompt} [{hint}]: ").strip().lower()
        if not val:
            return default
        if val in YES:
            return True
        if val in NO:
            return False
        print("  Raspunde cu 'da' sau 'nu'.")


def ask_choice(prompt: str, options: list[tuple[str, str, list[str]]], default_index: int = 0) -> str:
    """Meniu numerotat; accepta numarul optiunii sau numele ei."""
    print(f"{prompt}:")
    for i, (_, label, _) in enumerate(options, start=1):
        print(f"   {i}) {label}")
    while True:
        val = input(f"  Alege 1-{len(options)} [Enter = {default_index + 1}]: ").strip().lower()
        if not val:
            return options[default_index][0]
        if val.isdigit() and 1 <= int(val) <= len(options):
            return options[int(val) - 1][0]
        for value, label, aliases in options:
            if val == label.lower() or val in aliases:
                return value
        print(f"  Optiune invalida. Scrie un numar intre 1 si {len(options)}.")


def match_category(value: str, known: list[str]) -> tuple[str | None, list[str]]:
    """Cauta valoarea in categoriile vazute la antrenare (fara diferente de majuscule/spatii).
    Intoarce (valoarea canonica sau None, sugestii apropiate, cele mai probabile primele)."""
    by_lower = {k.strip().lower(): k for k in known}
    key = value.strip().lower()
    if key in by_lower:
        return by_lower[key], []

    suggestions = []
    # 1) cuvant intreg din nume ('5' -> 'Seria 5') sau inceput de nume ('volks' -> 'Volkswagen')
    for low, original in by_lower.items():
        if key and (key in re.split(r"[\s\-/]+", low) or low.startswith(key)):
            suggestions.append(original)
    # 2) nume asemanatoare (greseli de tastare: 'Volkswagn' -> 'Volkswagen')
    for close in difflib.get_close_matches(key, list(by_lower), n=4, cutoff=0.6):
        if by_lower[close] not in suggestions:
            suggestions.append(by_lower[close])
    return None, suggestions[:4]


def ask_category(prompt: str, default: str, known: list[str] | None, what: str) -> tuple[str, bool]:
    """Text liber validat fata de valorile din datele de antrenare.
    Intoarce (valoare, este_cunoscuta)."""
    while True:
        val = ask(prompt, default)
        if not val:
            print("  Campul este obligatoriu.")
            continue
        if not known:
            return val, True
        canonical, suggestions = match_category(val, known)
        if canonical is not None:
            return canonical, True

        print(f"  Nu am gasit {what} '{val}' in datele de antrenare.")
        options = suggestions + [f"pastrez '{val}' (estimarea va fi mai putin precisa)"]
        print("  Ai vrut sa scrii:")
        for i, option in enumerate(options, start=1):
            print(f"     {i}) {option}")
        choice = input(f"  Alege 1-{len(options)} sau Enter ca sa scrii din nou: ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(options):
            index = int(choice) - 1
            if index < len(suggestions):
                return suggestions[index], True
            return val, False


# ---------------------------------------------------------------- program


def label_of(options, value: str) -> str:
    return next(label for v, label, _ in options if v == value)


def print_header(bundle: dict):
    metrics = bundle["metrics"]
    period = bundle.get("data_period", "anunturile colectate")
    print()
    print("=" * 60)
    print("  ESTIMATOR PRET AUTOTURISME SECOND-HAND (Romania)")
    print("=" * 60)
    print(f"Model folosit: {bundle['model_name']}")
    print(
        f"Precizie: greseste in medie cu ~{fmt_int(metrics['MAE_EUR'])} EUR "
        f"(~{metrics['MAPE_pct']:.0f}% din pret)."
    )
    print(f"Estimeaza pretul cerut intr-un anunt nou, la nivelul pietei din {period}.")
    print()
    print("Apasa Enter ca sa accepti valoarea din [paranteze].")


def read_car(known: dict, current_year: int) -> tuple[dict, list[str]]:
    unknown = []

    print(f"\n{LINE}\n MASINA\n{LINE}")
    make, ok = ask_category("Marca", "BMW", known.get("make"), "marca")
    if not ok:
        unknown.append(f"marca '{make}'")

    make_models = known.get("models_by_make", {}).get(make)
    if make_models:
        print(f"  Modele {make} frecvente: {', '.join(make_models[:8])}")
    model_family, ok = ask_category(
        "Model", make_models[0] if make_models else "", make_models or known.get("model_family"), "modelul"
    )
    if not ok:
        unknown.append(f"modelul '{model_family}'")

    year = ask_int("An fabricatie", 2019, MIN_YEAR, current_year, thousands=False)
    mileage_km = ask_int("Rulaj (km)", 180_000, 0, 1_000_000)
    print()
    fuel = ask_choice("Combustibil", FUEL_OPTIONS)
    print("\nDaca nu stii valorile de mai jos, apasa Enter.")
    engine_cc = ask_int("Capacitate cilindrica (cmc, ex. 1995)", None, 500, 8000, optional=True)
    power_hp = ask_int("Putere (CP, ex. 190)", None, 20, 1200, optional=True)

    print(f"\n{LINE}\n ANUNT\n{LINE}")
    region, ok = ask_category("Judet", "Bucuresti", known.get("region"), "judetul")
    if not ok:
        unknown.append(f"judetul '{region}'")
    print()
    seller_type = ask_choice("Cine vinde", SELLER_OPTIONS)
    print()
    vat = ask_yes_no("TVA deductibil? (de obicei doar la masini vandute de firme)", False)

    car = {
        "car_age": current_year - year,
        "mileage_km": mileage_km,
        "engine_cc": engine_cc,
        "power_hp": power_hp,
        "days_on_market": 0.0,  # estimam pretul unui anunt publicat acum
        "make": make,
        "model_family": model_family,
        "fuel": fuel,
        "region": region,
        "seller_type": seller_type,
        "vat": "yes" if vat else "no",
        "_year": year,
    }
    return car, unknown


def describe(car: dict) -> list[str]:
    engine = f"{fmt_int(car['engine_cc'])} cmc" if not np.isnan(car["engine_cc"]) else "cmc necunoscut"
    power = f"{fmt_int(car['power_hp'])} CP" if not np.isnan(car["power_hp"]) else "putere necunoscuta"
    return [
        f"{car['make']} {car['model_family']}, {int(car['_year'])}, {fmt_int(car['mileage_km'])} km",
        f"{label_of(FUEL_OPTIONS, car['fuel'])}, {engine}, {power}",
        f"{car['region']}, {label_of(SELLER_OPTIONS, car['seller_type'])}, "
        + ("cu TVA deductibil" if car["vat"] == "yes" else "fara TVA deductibil"),
    ]


def print_result(car: dict, price: float, mae: float, unknown: list[str]):
    margin = price_interval(price, mae)
    low, high = margin["low_eur"], margin["high_eur"]
    print(f"\n{'=' * 60}")
    for line in describe(car):
        print(f"  {line}")
    print("=" * 60)
    print(f"  PRET ESTIMAT:       {fmt_int(price)} EUR")
    if margin["available"]:
        print(f"  Marja orientativa:  {fmt_int(low)} - {fmt_int(high)} EUR")
    else:
        print("  Marja indisponibila: limitele euristice sunt necoerente pentru acest pret.")
    print("=" * 60)
    print("  Pretul cerut intr-un anunt, nu pretul final negociat.")
    print(f"  Intervalul = estimarea +/- eroarea medie a modelului ({fmt_int(mae)} EUR).")
    if unknown:
        print(f"  Atentie: modelul nu cunoaste {', '.join(unknown)};")
        print("  estimarea se bazeaza doar pe celelalte date si e mai putin precisa.")
    print()


def main():
    if not MODEL_PATH.exists():
        print("Modelul nu exista inca. Ruleaza mai intai: python src/train_models.py")
        return

    bundle = joblib.load(MODEL_PATH)
    model = bundle["pipeline"]
    current_year = bundle["current_year"]
    # Modelele salvate de versiunile vechi nu au lista de categorii -> fara validare
    known = bundle.get("known_categories") or {}

    print_header(bundle)
    try:
        while True:
            car, unknown = read_car(known, current_year)
            price = predict_car(model, car)
            print_result(car, price, bundle["metrics"]["MAE_EUR"], unknown)
            if not ask_yes_no("Estimezi alta masina?", True):
                break
    except (KeyboardInterrupt, EOFError):
        print()
    print("La revedere!")


if __name__ == "__main__":
    main()
