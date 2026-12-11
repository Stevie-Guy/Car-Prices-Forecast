"""Raport despre valorile NULL dintr-o baza de date (listings + snapshots).

Exemple:
    # afiseaza starea curenta
    python src/db_report.py

    # salveaza starea inainte de enrich_autoro_details.py ...
    python src/db_report.py --save reports/autoro_before.json
    # ... si dupa, compara cu ea
    python src/db_report.py --compare reports/autoro_before.json --save reports/autoro_after.json

    # alta baza
    python src/db_report.py --db data/autovit/cars_autovit.db
"""
import argparse
import json
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = REPO_ROOT / "data" / "autoro" / "cars_autoro.db"
TABLES = ("listings", "snapshots")


def collect(db_path):
    """Intoarce {tabela: {"rows": N, "nulls": {coloana: nr_null}}}."""
    db = sqlite3.connect(f"file:{Path(db_path).resolve()}?mode=ro", uri=True)
    report = {}
    for table in TABLES:
        columns = [r[1] for r in db.execute(f"PRAGMA table_info({table})")]
        if not columns:
            continue
        counts = db.execute(
            f"SELECT COUNT(*), {', '.join(f'COUNT(*) - COUNT({c})' for c in columns)} FROM {table}"
        ).fetchone()
        report[table] = {"rows": counts[0], "nulls": dict(zip(columns, counts[1:]))}
    db.close()
    return report


def enrichment_progress(db_path):
    """Rezumatul fisierului de progres scris de enrich_autoro_details.py, daca exista."""
    path = Path(db_path).with_name(Path(db_path).name + ".enrich_progress.jsonl")
    if not path.exists():
        return None
    statuses = Counter()
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                statuses[json.loads(line)["status"]] += 1
    return dict(statuses)


def pct(part, whole):
    return f"{100 * part / whole:5.1f}%" if whole else "   - "


def print_report(current, previous=None):
    for table, data in current["tables"].items():
        rows = data["rows"]
        old = (previous or {}).get("tables", {}).get(table)
        header = f"\n== {table}: {rows} randuri"
        if old:
            header += f" (inainte: {old['rows']})"
        print(header)
        if old:
            print(f"  {'coloana':<18} {'NULL inainte':>14} {'NULL acum':>14} {'diferenta':>10}")
        else:
            print(f"  {'coloana':<18} {'NULL':>8} {'procent':>8}")
        for column, nulls in data["nulls"].items():
            if old:
                before = old["nulls"].get(column)
                diff = "" if before is None else f"{nulls - before:+d}"
                before_txt = "-" if before is None else f"{before} {pct(before, old['rows'])}"
                print(f"  {column:<18} {before_txt:>14} {f'{nulls} {pct(nulls, rows)}':>14} {diff:>10}")
            else:
                print(f"  {column:<18} {nulls:>8} {pct(nulls, rows):>8}")
    if current.get("enrichment_progress"):
        print(f"\nProgres enrich_autoro_details.py: {current['enrichment_progress']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--db", default=str(DEFAULT_DB), help=f"baza SQLite (default: {DEFAULT_DB})")
    ap.add_argument("--save", help="salveaza raportul intr-un fisier JSON")
    ap.add_argument("--compare", help="compara cu un raport JSON salvat anterior")
    args = ap.parse_args(argv)

    current = {
        "database": str(args.db),
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tables": collect(args.db),
        "enrichment_progress": enrichment_progress(args.db),
    }
    previous = None
    if args.compare:
        previous = json.loads(Path(args.compare).read_text(encoding="utf-8"))
        print(f"Comparatie cu raportul din {previous['created']}")
    print_report(current, previous)

    if args.save:
        path = Path(args.save)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\nRaport salvat in {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
