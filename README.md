# Proiect: Colectare si Analiza Anunturi Auto (Romania)

Echipa este formata din: Bogdan, Claudiu, Mario si Stefan.

Acest repository contine scripturile de web scraping pentru extragerea automata a anunturilor auto de pe **Autovit.ro** (`src/scraper_autovit.py`) si **Auto.ro** (`src/scraper_autoro.py`), plus un utilitar pentru unirea bazelor de date (`src/database_merger.py`). Scopul final este modelarea pretului unei masini in functie de varsta, rulaj si specificatii (detalii in [docs/data-proposal.md](docs/data-proposal.md)).

## Interfață web locală — Reper Auto

Frontend React + TypeScript și API FastAPI pentru estimare, explorarea datelor și
istoricul anunțurilor. **[Instalare, pornire și contract API](docs/web-app.md)**.

Modelul `models/best_price_model.joblib` nu este inclus în Git. Fără el, explorarea
funcționează, dar predicția este explicit indisponibilă — nu se folosesc prețuri fictive.
Totalurile și perioadele afișate în aplicație provin din baza reală, iar metricile
modelului activ provin din bundle. Cifrele istorice din secțiunile de mai jos pot
aparține altor colectări/rulări și nu trebuie confundate cu starea curentă.

## Stadiul datelor

Toate anunturile disponibile pe ambele site-uri au fost colectate (ultima colectare: 5 noiembrie 2026):

| Sursa    | Fisier                          | Anunturi (`listings`) | Inregistrari pret (`snapshots`) |
| -------- | ------------------------------- | --------------------- | ------------------------------- |
| Autovit  | `data/autovit/cars_autovit.db`  | 44.947                | 57.920                          |
| Auto.ro  | `data/autoro/cars_autoro.db`    | 15.599                | 15.600                          |

## Structura proiectului

```
data/
  autovit/cars_autovit.db   # baza de date Autovit
  autoro/cars_autoro.db     # baza de date Auto.ro
docs/
  data-proposal.md          # prezentarea dataset-ului (surse, schema, date sensibile)
reports/                    # rapoarte JSON cu valorile NULL (generate de db_report.py)
src/
  scraper_autovit.py        # scraper Autovit.ro
  scraper_autoro.py         # scraper Auto.ro (pagini de listare)
  enrich_autoro_details.py  # completeaza campurile NULL Auto.ro din pagina fiecarui anunt
  db_report.py              # raport cu valorile NULL dintr-o baza, cu comparatie inainte/dupa
  normalize_data.py         # aduce datele celor doua site-uri la aceeasi forma
  deduplicate.py            # elimina anunturile duplicate (intre site-uri si pe acelasi site)
  database_merger.py        # uneste mai multe fisiere .db si elimina duplicatele
tests/
  fixtures/                 # pagini reale de anunt Auto.ro, folosite de teste
  test_autoro_detail_enricher.py
```

---

## 1. Instalare

Inainte de a rula scripturile, asigurati-va ca aveti Python 3 instalat. Optional, creati un mediu virtual, apoi instalati bibliotecile necesare:

```bash
python -m venv venv
venv\Scripts\activate          # Windows (pe Linux/macOS: source venv/bin/activate)
pip install -r requirements.txt
```

`beautifulsoup4` este necesar doar pentru scraperul Auto.ro; cel pentru Autovit foloseste doar `requests`.

---

## 2. Schema bazei de date

Ambele scrapere folosesc aceeasi schema SQLite, astfel incat bazele pot fi unite direct:

* **`listings`** – atributele stabile ale anuntului (cheie primara `(source, listing_id)`): `url`, `title`, `short_description`, `created_at`, `make`, `model`, `version`, `year`, `mileage_km`, `fuel`, `engine_cc`, `power_hp`, `vat`, `city`, `region`, `seller_id`, `seller_name`, `seller_type`, `first_seen`, `last_seen`.
* **`snapshots`** – pretul si starea anuntului la fiecare colectare: `scraped_at`, `price`, `currency`, `price_is_gross`, `price_evaluation`, `price_drop_pct`, `is_promoted`, `bump_date`, `page`, `rank_on_page`, `search_url`.

Rularea repetata a unui scraper actualizeaza `last_seen` in `listings` si adauga un nou rand in `snapshots`, deci se poate urmari evolutia pretului in timp.

Ambele scrapere verifica `robots.txt` inainte de colectare, respecta `Crawl-delay` si se opresc automat daca detecteaza o pagina de blocare (captcha / WAF).

---

## 3. Cum se foloseste Scraperul pentru Auto.ro (`src/scraper_autoro.py`)

Scriptul extrage anunturile de pe Auto.ro si le salveaza in `data/autoro/cars_autoro.db`.

### Comenzi uzuale:

* **Colectare rapida (ex. 250 de masini, cate 100 pe pagina -> 3 cereri HTTP):**

  ```bash
  python src/scraper_autoro.py --url https://www.auto.ro/masini-second-hand --per-page 100 --max-cars 250
  ```
* **Colectare pe 10 pagini cu salvare in JSONL si fisier HTML brut (pentru debugging):**

  ```bash
  python src/scraper_autoro.py --url https://www.auto.ro/masini-second-hand --per-page 100 --max-pages 10 --save-raw --jsonl autoro_data.jsonl
  ```
* **Rulare Offline (pe o pagina HTML salvata anterior local in browser):**

  ```bash
  python src/scraper_autoro.py --html-file pagina_salvata.html --max-cars 20
  ```

### Argumente disponibile pentru `src/scraper_autoro.py`:

* `--url URL`: URL-ul de categorie de pe care se face colectarea (default: `https://www.auto.ro/masini-second-hand/`).
* `--per-page {20,50,100}`: Numarul de anunturi afisate pe o pagina (default: `100`, trimis automat prin POST).
* `--max-cars N` (sau `-n N`): Numarul maxim de autovehicule de colectat inainte de oprire.
* `--max-pages N`: Numarul maxim de pagini parcurse (daca nu este specificat, se calculeaza automat din `--max-cars`).
* `--start-page N`: Pagina de la care se incepe (default: `1`) – util pentru a relua o colectare intrerupta.
* `--delay MIN MAX`: Pauza aleatorie in secunde intre cereri (default: `3.0 6.0`).
* `--db FILE`: Fisierul SQLite pentru salvare (default: `data/autoro/cars_autoro.db`).
* `--jsonl FILE`: Optional, exporta datele colectate si intr-un fisier format JSON Lines.
* `--save-raw`: Salveaza o copie locala a codului HTML brut in folderul `data/raw/`.
* `--html-file FILE` / `--html-dir DIR`: Activeaza modul offline pe fisiere HTML locale (sare peste conexiunea de retea).

---

## 4. Cum se foloseste Scraperul pentru Autovit (`src/scraper_autovit.py`)

Autovit foloseste extragerea directa din JSON-ul incorporat in pagina (`__NEXT_DATA__`), fiind foarte rapid si stabil. Site-ul afiseaza 32 de anunturi pe pagina (valoare fixa). Filtrele existente din URL sunt pastrate la paginare.

### Comenzi uzuale:

* **Colectare a 200 de masini (7 cereri HTTP):**

  ```bash
  python src/scraper_autovit.py --url https://www.autovit.ro/autoturisme --max-cars 200
  ```
* **Colectare pe 5 pagini pentru o marca, cu export JSONL:**

  ```bash
  python src/scraper_autovit.py --url https://www.autovit.ro/autoturisme/audi --max-pages 5 --jsonl autovit_audi.jsonl
  ```
* **Rulare Offline:**

  ```bash
  python src/scraper_autovit.py --html-file autovit_p1.html
  ```

### Argumente disponibile pentru `src/scraper_autovit.py`:

* `--url URL`: URL-ul categoriei/marcii de pe Autovit (default: `https://www.autovit.ro/autoturisme`).
* `--max-cars N` (sau `-n N`): Numarul maxim de autovehicule de colectat.
* `--max-pages N`: Numarul maxim de pagini de listare (daca nu este specificat, se calculeaza din `--max-cars`, altfel `3`).
* `--start-page N`: Pagina de la care se incepe (default: `1`).
* `--delay MIN MAX`: Pauza aleatorie in secunde intre cereri (default: `3.0 6.0`) pentru a preveni blocarea (WAF).
* `--db FILE`: Baza de date SQLite tinta (default: `data/autovit/cars_autovit.db`).
* `--jsonl FILE`: Export optional in format JSONL.
* `--save-raw`: Salveaza HTML-ul brut in `data/raw/autovit/<data>/`.
* `--html-file FILE` / `--html-dir DIR`: Modul de parsare offline.

Scraperul se opreste automat cand ajunge la ultima pagina de rezultate.

---

## 5. Completarea campurilor Auto.ro din pagina anuntului (`src/enrich_autoro_details.py`)

Pagina de listare Auto.ro nu contine versiunea, puterea, capacitatea cilindrica, data publicarii sau TVA-ul. Scriptul deschide URL-ul fiecarui anunt si completeaza **doar coloanele NULL** din `listings` (`short_description`, `created_at`, `version`, `engine_cc`, `power_hp`, `vat`), fara sa suprascrie valori existente. Tabela `snapshots` nu este modificata.

```bash
python src/enrich_autoro_details.py --limit 5 --dry-run   # doar afiseaza ce s-ar completa
python src/enrich_autoro_details.py                         # completeaza toata baza (~13 ore)
```

* Baza se actualizeaza dupa fiecare anunt. Progresul se salveaza in `data/autoro/cars_autoro.db.enrich_progress.jsonl`; la o noua rulare, anunturile deja procesate (inclusiv cele sterse de pe site) sunt sarite. Scriptul poate fi oprit cu Ctrl+C si reluat cu aceeasi comanda.
* `--limit N`, `--delay MIN MAX` (default `2 4`), `--dry-run`, `--reset-progress` (o ia de la capat), `--db FILE`.
* Numerele de telefon si seriile de sasiu (VIN) sunt sterse din descriere; valorile de umplutura (ex. „1 CP”) sunt ignorate.

## 6. Raport despre valorile NULL (`src/db_report.py`)

```bash
python src/db_report.py                                            # starea curenta a bazei Auto.ro
python src/db_report.py --save reports/autoro_before.json          # salveaza starea
python src/db_report.py --compare reports/autoro_before.json       # compara cu o stare salvata
python src/db_report.py --db data/autovit/cars_autovit.db          # alta baza
```

## 7. Teste

```bash
python -m unittest discover tests -v
```

Testele nu fac cereri HTTP: folosesc pagini reale Auto.ro salvate in `tests/fixtures/`.

## 8. Normalizarea datelor (`src/normalize_data.py`)

Cele doua site-uri scriu aceleasi valori diferit (`VW` / `Volkswagen`, `Mercedes Benz` / `Mercedes-Benz`, BMW `320` / `Seria 3`, `lpg` / `petrol-lpg` etc.). Scriptul citeste ambele baze (fara sa le modifice) si scrie o baza comuna, `data/cars_normalized.db`, cu valorile aduse la aceeasi forma:

* `make`, `model`, `region`, `city`: aceeasi denumire scrisa diferit primeste forma folosita de Autovit; `Alt Model` devine NULL.
* `model_family` (coloana noua): modelul la un nivel comparabil intre surse, ex. BMW `320` -> `Seria 3`, Mercedes `C 220` -> `C`, Audi `A4 Avant` -> `A4`.
* `fuel`: aceleasi valori in ambele surse (`diesel`, `petrol`, `hybrid`, `plugin-hybrid`, `electric`, `petrol-lpg`, `petrol-cng`, `other`).
* `vat`: `1` / `0` / NULL.
* `city`: NULL pentru Auto.ro (site-ul ofera doar judetul).
* Valorile originale raman in `make_raw`, `model_raw`, `fuel_raw`, `vat_raw`.

```bash
python src/normalize_data.py                                  # ambele baze -> data/cars_normalized.db
python src/normalize_data.py a.db b.db -o data/rezultat.db    # alte fisiere
```

La final scriptul afiseaza marcile si modelele care apar doar pe un site. Daca dupa un scrape nou apare aceeasi masina scrisa altfel, se adauga un alias in `MAKE_ALIASES` / `MODEL_ALIASES` din script.

### Eliminarea duplicatelor (`src/deduplicate.py`)

Unele masini sunt publicate si pe Autovit, si pe Auto.ro, iar altele sunt republicate pe acelasi site cu un ID nou. Scriptul pastreaza in `data/cars_normalized.db` un singur anunt per masina si le sterge pe celelalte, impreuna cu snapshot-urile lor. Intre site-uri se pastreaza anuntul Autovit (are mai multe campuri completate), iar pe acelasi site cel vazut cel mai recent. `normalize_data.py` reconstruieste baza de la zero, deci **deduplicarea trebuie rulata din nou dupa fiecare normalizare**.

```bash
python src/deduplicate.py --dry-run   # doar afiseaza perechile gasite
python src/deduplicate.py             # sterge duplicatele
```

* Doua anunturi sunt aceeasi masina daca au aceeasi marca, `model_family`, an, judet si exact acelasi kilometraj (minim 1.000 km), iar combustibilul, puterea si capacitatea cilindrica nu se contrazic.
* Daca kilometrajul e rotund (multiplu de 1.000), pretul trebuie sa difere cu cel mult 15%. Pe acelasi site se cere in plus aceeasi descriere, acelasi pret (daca vanzatorii nu sunt diferiti) sau acelasi vanzator cu anunturi care nu au fost active in acelasi timp.
* Auto.ro nu ofera ID-ul vanzatorului, deci acolo conteaza doar datele masinii, pretul si descrierea.
* Perechile eliminate, cu tipul duplicatului si link-urile ambelor anunturi, se salveaza in `reports/duplicates_removed.csv`.

---

## 9. Unirea bazelor de date (`src/database_merger.py`)

Combina oricate fisiere `.db` cu aceeasi structura intr-un singur fisier si elimina randurile duplicate. Accepta fisiere, foldere (toate `.db` din folder) sau wildcard-uri.

```bash
# Uneste cele doua surse intr-o singura baza de date
python src/database_merger.py data/autovit/cars_autovit.db data/autoro/cars_autoro.db -o data/cars_all.db

# Toate fisierele .db dintr-un folder
python src/database_merger.py data/autovit/ -o merged.db
```

* `inputs`: fisiere `.db`, foldere sau wildcard-uri (numar nelimitat).
* `-o FILE` / `--output FILE`: fisierul rezultat (default: `merged.db`).

La final, scriptul afiseaza pentru fiecare tabela cate randuri au fost citite, pastrate si cate duplicate au fost eliminate.

---

## 10. Verificarea datelor in Baza de Date

Puteti verifica rapid continutul unei baze de date din terminal:

```bash
python -c "import sqlite3; conn = sqlite3.connect('data/autovit/cars_autovit.db'); print(conn.execute('SELECT source, COUNT(*) FROM listings GROUP BY source').fetchall())"
```


## 11. Antrenare si Predictie Pret (`src/train_models.py`, `src/predict_price.py`)

Pentru estimarea pretului unui autoturism am antrenat si comparat trei modele pe baza de date normalizata (`data/cars_normalized.db`): **Regresie Liniara (`Ridge`)**, **Retea Neuronala (`MLPRegressor`, 2 straturi ascunse 128/64, ReLU, Adam)** si **Gradient Boosting (`HistGradientBoostingRegressor`)**. Toate prezic `log1p(pret)`.

### Metodologie
* **Date folosite:** toate cele `257.440` de snapshot-uri valide (din `94.149` anunturi unice), pastrand evolutia preturilor in timp prin feature-ul `days_on_market` (zile de la data publicarii `created_at`, plafonat la 730).
* **Ponderare per anunt:** fiecare snapshot are ponderea `1 / nr_snapshot-uri ale anuntului`, ca un anunt vazut de 4 ori sa nu conteze de 4 ori mai mult. Ponderile se folosesc si la antrenare, si in metrici.
* **Validare fara data leakage:** impartire 80% antrenare / 20% test prin `GroupShuffleSplit` la nivel de anunt (`source + listing_id`), astfel incat snapshot-urile aceleiasi masini sa nu apara simultan in train si test.
* **Alegerea modelului:** `GroupKFold` cu 3 fold-uri doar pe setul de antrenare; castiga modelul cu MAE medie minima. Setul de test este folosit o singura data, la final, pentru raportare.
* **Preprocesare:** conversie `RON -> EUR`, filtrare outlieri extremi, TVA = `yes`/`no` (lipsa marcajului = nu). Pentru Ridge si MLP: imputare mediana cu indicator pentru NULL (`engine_cc`, `power_hp`), standardizare si `OneHotEncoder`. Pentru Gradient Boosting: NaN tratate nativ si categorii codificate ordinal (suport categoric nativ).

### Validare incrucisata (GroupKFold, 3 fold-uri, pe train)

| Model | MAE (EUR) | MAPE (%) |
| --- | :---: | :---: |
| Regresie Liniara (`Ridge`) | 2,777 ± 26 | 19.80 ± 0.22 |
| Retea Neuronala (`MLPRegressor`) | 2,430 ± 26 | 17.92 ± 0.20 |
| **Gradient Boosting (`HistGradientBoostingRegressor`)** | **2,196 ± 22** | **16.37 ± 0.13** |

### Rezultate pe setul de test (metrici ponderate per anunt)

| Model | MAE (EUR) | RMSE (EUR) | R² | MAPE (%) |
| --- | :---: | :---: | :---: | :---: |
| Regresie Liniara (`Ridge`) | 2,767 | 6,159 | 0.8891 | 19.67% |
| Retea Neuronala (`MLPRegressor`) | 2,289 | 4,620 | 0.9376 | 16.80% |
| **Gradient Boosting (`HistGradientBoostingRegressor`)** | **2,100** | **4,311** | **0.9457** | **15.89%** |

Gradient Boosting obtine cele mai bune rezultate atat in validarea incrucisata, cat si pe test, si este salvat automat in `models/best_price_model.joblib`. Reteaua neuronala bate clar regresia liniara, deci relatiile dintre marca, model, varsta, rulaj si putere sunt neliniare. Raportul si graficele comparative se genereaza in `reports/model_comparison.json` si `reports/model_comparison.png`.

La predictie (`predict_price.py`), marca, modelul, combustibilul, judetul si tipul vanzatorului sunt verificate fata de valorile vazute la antrenare: se ignora diferentele de majuscule, iar pentru greseli de scriere se afiseaza sugestii.

### Comenzi de rulare

```bash
# 1. Antrenare si comparatie modele (genereaza modelul + rapoartele); ~25 min cu CV
python src/train_models.py
python src/train_models.py --cv-folds 0   # fara validare incrucisata (~8 min)

# 2. Estimare interactiva de pret pentru o masina
python src/predict_price.py
```
