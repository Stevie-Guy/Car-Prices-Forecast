"""Completeaza campurile NULL din baza Auto.ro folosind pagina de detaliu a fiecarui anunt.

Pagina de listare Auto.ro (folosita de scraper_autoro.py) nu contine versiunea,
puterea, capacitatea cilindrica, data publicarii sau TVA-ul. Scriptul deschide
URL-ul din coloana `url` a fiecarui rand, extrage ce gaseste si scrie DOAR in
coloanele care sunt NULL (nu suprascrie niciodata o valoare existenta).

Exemple:
    # vezi ce s-ar completa pentru 5 anunturi, fara sa scrie nimic in baza
    python src/enrich_autoro_details.py --limit 5 --dry-run

    # completeaza tot (poate fi oprit cu Ctrl+C si reluat oricand)
    python src/enrich_autoro_details.py

Progresul se salveaza in <db>.enrich_progress.jsonl, ca o rulare noua sa nu
reviziteze anunturile deja procesate (inclusiv cele sterse de pe site).
Se folosesc --reset-progress pentru a o lua de la capat.

Cererile sunt secventiale, cu pauza intre ele, si respecta robots.txt.
Numerele de telefon si seriile de sasiu (VIN) sunt sterse din descriere.
"""
import argparse
import json
import random
import re
import sqlite3
import sys
import time
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = REPO_ROOT / "data" / "autoro" / "cars_autoro.db"
SOURCE = "autoro"
ALLOWED_HOSTS = {"auto.ro", "www.auto.ro"}
BLOCK_HINTS = ("captcha-delivery", "access denied", "request blocked", "are you a robot", "just a moment")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; TeamProjectAcademicResearch/1.0)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ro-RO,ro;q=0.9,en;q=0.8",
}

# Coloanele din `listings` pe care pagina de detaliu le poate completa.
# (year, mileage_km, fuel, city etc. vin deja de pe pagina de listare.)
FIELDS_TO_FILL = ("short_description", "created_at", "version", "engine_cc", "power_hp", "vat")

# Descrierile salvate de scraper_autoro.py sunt trunchiate la ~200 de caractere + " [...]".
SHORT_DESCRIPTION_LEN = 200

MONTHS = {
    "ianuarie": 1, "februarie": 2, "martie": 3, "aprilie": 4, "mai": 5, "iunie": 6,
    "iulie": 7, "august": 8, "septembrie": 9, "octombrie": 10, "noiembrie": 11, "decembrie": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "september": 9, "october": 10, "november": 11, "december": 12,
}
VIN_RE = re.compile(r"\b(?=[A-HJ-NPR-Z0-9]*\d)(?=[A-HJ-NPR-Z0-9]*[A-HJ-NPR-Z])[A-HJ-NPR-Z0-9]{17}\b", re.I)
PHONE_RE = re.compile(r"(?<!\w)(?:\+40|0040|0)[\s().-]*\d(?:[\s().-]*\d){8}(?!\d)")


# ------------------------------------------------------------------ parsare
def _text(element):
    return re.sub(r"\s+", " ", element.get_text(" ", strip=True)).strip() if element else ""


def _characteristic(root, label_pattern):
    """Valoarea din tabelul 'Caracteristici' pentru randul cu eticheta data."""
    for row in root.select("table.caracteristici tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) >= 2 and re.fullmatch(label_pattern, _text(cells[0]).rstrip(":").strip(), re.I):
            return _text(cells[1]) or None
    return None


def _to_int(value):
    digits = re.sub(r"\D", "", value or "")
    return int(digits) if digits else None


def _in_range(value, low, high):
    """Auto.ro afiseaza valori de umplutura (ex. 'Putere: 1 CP / 0 KW'); le ignoram."""
    return value if value is not None and low <= value <= high else None


def parse_power_hp(value):
    match = re.search(r"(\d+(?:[.,]\d+)?)\s*(CP|HP|KW)\b", value or "", re.I)
    if not match:
        return None
    amount = float(match.group(1).replace(",", "."))
    if match.group(2).upper() == "KW":
        amount *= 1.35962
    return _in_range(round(amount), 20, 2000)


def parse_created_at(text):
    """'Publicat la data de: 19 July 2018' -> '2018-07-19T00:00:00Z' (format ca autovit)."""
    match = re.search(r"Publicat la data de:\s*(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", text or "", re.I)
    if not match:
        match_num = re.search(r"Publicat la data de:\s*(\d{1,2})\.(\d{1,2})\.(\d{4})", text or "", re.I)
        if not match_num:
            return None
        day, month, year = (int(g) for g in match_num.groups())
    else:
        day, month, year = int(match.group(1)), MONTHS.get(match.group(2).lower()), int(match.group(3))
        if not month:
            return None
    try:
        return datetime(year, month, day).strftime("%Y-%m-%dT00:00:00Z")
    except ValueError:
        return None


def clean_description(value):
    """Sterge VIN-uri si numere de telefon, apoi trunchiaza ca scraper_autoro.py."""
    if not value:
        return None
    cleaned = re.sub(r"(?i)(?:serie\s*(?:sasiu|șasiu)|vin)\s*[:\-]?\s*[A-HJ-NPR-Z0-9-]{8,}", " ", value)
    cleaned = VIN_RE.sub(" ", cleaned)
    cleaned = PHONE_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,;:-")
    if not cleaned:
        return None
    if len(cleaned) > SHORT_DESCRIPTION_LEN:
        cleaned = cleaned[:SHORT_DESCRIPTION_LEN].rsplit(" ", 1)[0] + " [...]"
    return cleaned


def parse_vat(root):
    value = _text(root.select_one(".price_det .tva")).lower()
    if "nedeductibil" in value or "neplatitor" in value:
        return "0"
    if "deductibil" in value:
        return "1"
    return None


def parse_detail(html):
    """Intoarce dict {coloana: valoare} sau None daca nu e o pagina de anunt."""
    soup = BeautifulSoup(html, "html.parser")
    root = soup.select_one("#secondHandDetail")
    if not root:
        return None
    return {
        "short_description": clean_description(_text(root.select_one(".descriere"))),
        "created_at": parse_created_at(_text(root.select_one(".left_ann_info"))),
        "version": _characteristic(root, r"versiune|varianta|echipare|nivel de echipare"),
        "engine_cc": _in_range(_to_int(_characteristic(root, r"capacitate cilindrica")), 50, 10000),
        "power_hp": parse_power_hp(_characteristic(root, r"putere")),
        "vat": parse_vat(root),
    }


# ------------------------------------------------------------------ baza de date
def fill_missing(db, listing_id, values):
    """Scrie valorile doar in coloanele NULL. Intoarce lista coloanelor completate."""
    present = {f: v for f, v in values.items() if f in FIELDS_TO_FILL and v is not None}
    if not present:
        return []
    row = db.execute(
        f"SELECT {', '.join(present)} FROM listings WHERE source = ? AND listing_id = ?",
        (SOURCE, listing_id),
    ).fetchone()
    if row is None:
        return []
    filled = [f for f, current in zip(present, row) if current is None]
    if filled:
        db.execute(
            f"UPDATE listings SET {', '.join(f'{f} = ?' for f in filled)} "
            "WHERE source = ? AND listing_id = ?",
            (*(present[f] for f in filled), SOURCE, listing_id),
        )
    return filled


def select_rows(db, done_ids, limit):
    null_any = " OR ".join(f"{f} IS NULL" for f in FIELDS_TO_FILL)
    rows = db.execute(
        f"""SELECT listing_id, url FROM listings
            WHERE source = ? AND url IS NOT NULL AND ({null_any})
            ORDER BY listing_id""",
        (SOURCE,),
    ).fetchall()
    rows = [r for r in rows if r[0] not in done_ids and valid_listing_url(r[1])]
    return rows[:limit] if limit else rows


def load_progress(path):
    if not path.exists():
        return set()
    with path.open(encoding="utf-8") as f:
        return {json.loads(line)["listing_id"] for line in f if line.strip()}


# ------------------------------------------------------------------ retea
def valid_listing_url(url):
    parsed = urlparse(url or "")
    return parsed.scheme == "https" and parsed.hostname in ALLOWED_HOSTS and parsed.path.endswith(".html")


def robots_crawl_delay(session, url):
    """Intoarce crawl-delay din robots.txt; ridica PermissionError daca URL-ul e interzis."""
    parsed = urlparse(url)
    parser = urllib.robotparser.RobotFileParser()
    response = session.get(f"{parsed.scheme}://{parsed.netloc}/robots.txt", timeout=20)
    if response.ok:
        parser.parse(response.text.splitlines())
        if not parser.can_fetch(HEADERS["User-Agent"], url):
            raise PermissionError(f"robots.txt interzice {url}")
        return parser.crawl_delay(HEADERS["User-Agent"])
    return None


def fetch_listing(session, url):
    """Intoarce (status, html). Status: ok | gone | blocked | error."""
    response = session.get(url, timeout=25, allow_redirects=False)
    if response.status_code in (403, 429, 503) or any(
        hint in response.text[:4000].lower() for hint in BLOCK_HINTS
    ):
        return "blocked", None
    # Un anunt sters este redirectionat (301) catre pagina modelului.
    if response.status_code in (301, 302, 404, 410):
        return "gone", None
    if response.status_code != 200:
        return "error", None
    return "ok", response.text


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--db", default=str(DEFAULT_DB), help=f"baza SQLite (default: {DEFAULT_DB})")
    ap.add_argument("--limit", type=int, help="proceseaza cel mult N anunturi in aceasta rulare")
    ap.add_argument("--delay", type=float, nargs=2, default=(2.0, 4.0), metavar=("MIN", "MAX"),
                    help="pauza aleatorie intre cereri, in secunde (default 2 4)")
    ap.add_argument("--dry-run", action="store_true", help="doar afiseaza ce s-ar completa")
    ap.add_argument("--reset-progress", action="store_true", help="ignora anunturile procesate anterior")
    args = ap.parse_args(argv)

    db_path = Path(args.db)
    if not db_path.is_file():
        ap.error(f"baza de date nu exista: {db_path}")
    progress_path = db_path.with_name(db_path.name + ".enrich_progress.jsonl")
    if args.reset_progress and progress_path.exists() and not args.dry_run:
        progress_path.unlink()

    db = sqlite3.connect(db_path)
    done_ids = set() if args.reset_progress else load_progress(progress_path)
    rows = select_rows(db, done_ids, args.limit)
    print(f"{len(rows)} anunturi de procesat ({len(done_ids)} deja procesate anterior).")
    if not rows:
        db.close()
        return 0

    session = requests.Session()
    session.headers.update(HEADERS)
    try:
        crawl_delay = robots_crawl_delay(session, rows[0][1])
    except (requests.RequestException, PermissionError) as error:
        print(f"Ma opresc inainte de scraping: {error}", file=sys.stderr)
        session.close()
        db.close()
        return 1
    low, high = args.delay
    if crawl_delay:
        low, high = max(low, crawl_delay), max(high, crawl_delay)

    stats = {"ok": 0, "gone": 0, "error": 0, "not_a_listing": 0}
    filled_counts = dict.fromkeys(FIELDS_TO_FILL, 0)
    progress = None if args.dry_run else progress_path.open("a", encoding="utf-8")
    exit_code = 0
    try:
        for index, (listing_id, url) in enumerate(rows, 1):
            if index > 1:
                time.sleep(random.uniform(low, high))
            try:
                status, html = fetch_listing(session, url)
            except requests.RequestException as error:
                status, html = "error", None
                print(f"  [{listing_id}] eroare retea: {error}", file=sys.stderr)
            if status == "blocked":
                print(f"Site-ul a blocat cererea la {url}. Ma opresc (nu insist).", file=sys.stderr)
                exit_code = 1
                break

            values = parse_detail(html) if html else None
            if status == "ok" and values is None:
                status = "not_a_listing"
            filled = []
            if values:
                if args.dry_run:
                    current = db.execute(
                        f"SELECT {', '.join(FIELDS_TO_FILL)} FROM listings WHERE source=? AND listing_id=?",
                        (SOURCE, listing_id)).fetchone()
                    filled = [f for f, c in zip(FIELDS_TO_FILL, current) if c is None and values[f] is not None]
                    print(f"  [{listing_id}] " + json.dumps({f: values[f] for f in filled}, ensure_ascii=False))
                else:
                    filled = fill_missing(db, listing_id, values)
                    db.commit()
            for field in filled:
                filled_counts[field] += 1
            stats[status] += 1

            # Erorile de retea nu se salveaza in progres, ca sa fie reincercate data viitoare.
            if progress and status != "error":
                progress.write(json.dumps({
                    "listing_id": listing_id, "status": status, "filled": filled,
                    "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                }) + "\n")
                progress.flush()
            if index % 25 == 0 or index == len(rows):
                print(f"{index}/{len(rows)}  {stats}  completate: {filled_counts}")
    except KeyboardInterrupt:
        print("\nOprit manual; progresul de pana acum este salvat.", file=sys.stderr)
        exit_code = 130
    finally:
        if progress:
            progress.close()
        session.close()
        db.close()

    print(json.dumps({"pages": stats, "filled": filled_counts}, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
