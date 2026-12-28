"""Download one illustrative photo per popular model from Wikipedia/Wikimedia Commons.

Run once, by hand; the web app only reads the result and never contacts Wikimedia:
    python -m src.fetch_model_images --top 200

The lead photo of the model's English Wikipedia article is used. Where that article is
missing, ambiguous or shows another car, ``data/car_image_overrides.json`` names either an
article ({"title": ...}) or an exact Commons file ({"file": ...}); {"skip": true} means no
photo. Photos are resized locally. Author, license and source are stored with each photo,
because most licenses require showing them. Photos without a free license are rejected.
"""
from __future__ import annotations

import argparse
import html
import io
import json
import re
import sqlite3
import time
import unicodedata
from contextlib import closing
from pathlib import Path

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data/cars_normalized.db"
OVERRIDES = ROOT / "data/car_image_overrides.json"
IMAGES = ROOT / "frontend/public/cars"
MANIFEST = ROOT / "frontend/src/carImages.json"
WIKIPEDIA = "https://en.wikipedia.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"
SOURCE_WIDTH = 960  # one of the sizes Wikimedia pre-renders
WIDTH = 640
FREE_LICENSE = re.compile(r"(cc0|cc[ -]by(-sa)?(?![\w-])|public domain|pd\b)", re.I)
MAKE_NAMES = {"Skoda": "Škoda", "Seat": "SEAT", "Byd": "BYD"}


def popular_models(db_path: Path, limit: int) -> list[tuple[str, str]]:
    with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as db:
        return db.execute(
            "SELECT make, model_family FROM listings WHERE make IS NOT NULL AND model_family IS NOT NULL "
            "GROUP BY 1, 2 ORDER BY COUNT(*) DESC, 1, 2 LIMIT ?", (limit,)).fetchall()


def article_title(make: str, model: str) -> str:
    if make == "BMW":
        model = re.sub(r"^Seria (\d)$", r"\1 Series", model)
    if make == "Mercedes-Benz" and re.fullmatch(r"[A-Z]", model):
        model += "-Class"
    if make == "Land Rover" and model.startswith("Range Rover"):
        return model
    return f"{MAKE_NAMES.get(make, make)} {model}"


def slug(make: str, model: str) -> str:
    plain = unicodedata.normalize("NFKD", f"{make} {model}").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def plain_text(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value or ""))).strip()


def https_url(value: str) -> str:
    """Links end up in the page, so anything other than a web address is dropped."""
    value = re.sub(r"^(http:)?//", "https://", value or "")
    return value if value.startswith("https://") else ""


class Client:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "car-model-image-fetcher/1.0 (python-requests)"

    def get(self, url: str, **params) -> requests.Response:
        for attempt in range(5):
            response = self.session.get(url, params=params or None, timeout=30)
            if response.status_code not in (429, 503):
                break
            wait = response.headers.get("Retry-After", "")
            time.sleep(min(60, int(wait) if wait.isdigit() else 5 * (attempt + 1)))
        response.raise_for_status()
        return response

    def query(self, api: str, titles: list[str], **params) -> dict[str, dict]:
        """Requested title -> page, following normalization and redirects."""
        found = {}
        for start in range(0, len(titles), 50):
            chunk = titles[start:start + 50]
            data = self.get(api, action="query", format="json", formatversion=2, redirects=1,
                            titles="|".join(chunk), **params).json()["query"]
            moves = {move["from"]: move["to"] for key in ("normalized", "redirects") for move in data.get(key, [])}
            pages = {page["title"]: page for page in data["pages"]}
            for title in chunk:
                target = title
                for _ in range(4):
                    target = moves.get(target, target)
                if target in pages and not pages[target].get("missing"):
                    found[title] = pages[target]
        return found


def file_details(page: dict) -> dict | None:
    info = (page.get("imageinfo") or [None])[0]
    if not info:
        return None
    meta = {key: value.get("value", "") for key, value in info.get("extmetadata", {}).items()}
    license_name = plain_text(meta.get("LicenseShortName", ""))
    if not FREE_LICENSE.match(license_name):
        return None
    return {
        "author": plain_text(meta.get("Attribution") or meta.get("Artist", ""))[:120] or "Autor necunoscut",
        "license": license_name, "license_url": https_url(meta.get("LicenseUrl", "")),
        "source_url": https_url(info["descriptionurl"]), "thumb": info.get("thumburl") or info["url"],
    }


def save_photo(content: bytes, target: Path) -> tuple[int, int]:
    with Image.open(io.BytesIO(content)) as image:
        image = image.convert("RGB")
        image.thumbnail((WIDTH, WIDTH))
        image.save(target, "WEBP", quality=76, method=6)
        return image.size


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--top", type=int, default=200, help="number of most listed models")
    parser.add_argument("--db", type=Path, default=DB)
    args = parser.parse_args()
    overrides = json.loads(OVERRIDES.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    client, models = Client(), popular_models(args.db, args.top)

    files, articles = {}, {}
    for make, model in models:
        key = f"{make}|{model}"
        rule = overrides.get(key, {})
        if rule.get("skip"):
            manifest.pop(key, None)
        elif "file" in rule:
            files[key] = rule["file"]
        else:
            articles[key] = rule.get("title") or article_title(make, model)
    pages = client.query(WIKIPEDIA, sorted(set(articles.values())), prop="pageimages", piprop="name", pilimit=50)
    missing = []
    for key, title in articles.items():
        name = pages.get(title, {}).get("pageimage")
        if name:
            files[key] = name.replace("_", " ")
        else:
            missing.append((key, f"no photo in article '{title}'"))
    details = client.query(COMMONS, sorted({f"File:{name}" for name in files.values()}), prop="imageinfo",
                           iiprop="url|extmetadata", iiurlwidth=SOURCE_WIDTH)
    IMAGES.mkdir(parents=True, exist_ok=True)

    def write_manifest():
        MANIFEST.write_text(json.dumps(dict(sorted(manifest.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    for key, name in files.items():
        found = file_details(details.get(f"File:{name}", {}))
        if not found:
            missing.append((key, f"'{name}' is not on Commons under a free license"))
            continue
        image = f"{slug(*key.split('|'))}.webp"
        old = manifest.get(key, {})
        if old.get("source_url") == found["source_url"] and (IMAGES / image).exists():
            size = old["width"], old["height"]
        else:
            size = save_photo(client.get(found.pop("thumb")).content, IMAGES / image)
            time.sleep(0.1)
        found.pop("thumb", None)
        manifest[key] = {"image": image, "width": size[0], "height": size[1], **found}
        write_manifest()  # an interrupted run resumes from here
    for key, _reason in missing:
        manifest.pop(key, None)  # never keep an older photo that no longer matches the rules
    write_manifest()
    used = {entry["image"] for entry in manifest.values()}
    for stale in IMAGES.glob("*.webp"):
        if stale.name not in used:
            stale.unlink()
    print(f"{sum(f'{a}|{b}' in manifest for a, b in models)}/{len(models)} models have a photo")
    for key, reason in missing:
        print(f"  missing {key}: {reason}")


if __name__ == "__main__":
    main()
