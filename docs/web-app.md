# Boleezi — interfață locală

Aplicație în română pentru **prețul cerut estimat** și explorarea datelor colectate.
Nu este o piață live și nu estimează prețul final negociat.

## Pornire rapidă

Cerințe: **Python 3.11+** (verificat cu 3.12), **Node.js 22.12+ sau 24** și npm.
Python 3.9 livrat implicit de unele sisteme macOS nu este suficient pentru proiect.
Nu modifica un mediu folosit deja pentru un model antrenat; creează un mediu separat.

Din rădăcina `Car-Prices-Forecast`:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
# Windows: .venv\Scripts\activate
python -m pip install -r requirements-web.txt
cd frontend
npm ci
npm run build
cd ..
python -m uvicorn src.web_api:app --host 127.0.0.1 --port 8000
```

Deschide `http://127.0.0.1:8000`. Frontendul compilat este servit de același API,
fără CORS și fără un al doilea proces. Documentația API este la `/docs`.
Repornește API-ul după primul build sau după instalarea/înlocuirea modelului.

Pentru dezvoltare cu actualizare automată, în două terminale:

```bash
# Terminalul 1, rădăcina repo-ului și mediul virtual activat
python -m uvicorn src.web_api:app --host 127.0.0.1 --port 8000 --reload
# Terminalul 2
cd frontend
npm run dev
```

Deschide `http://127.0.0.1:5173`. Vite trimite doar `/api` către API-ul local.
Ambele servicii ascultă implicit numai pe loopback. Nu le publica pe internet.
`npm run preview` servește build-ul pe portul local 4173 și păstrează proxy-ul
`/api` spre portul 8000. Pentru pornirea într-un singur proces folosește serverul
FastAPI cu build-ul existent, ca în primul exemplu.

## Modelul real: cerință separată de interfață

Locul implicit este `models/best_price_model.joblib` (director ignorat de Git).
**Artifactul nu era prezent în copia verificată.** În lipsa lui:

- formularul arată categoriile reale din DB, etichetate ca atare;
- explorarea, agregările și istoricul funcționează independent;
- API-ul de predicție răspunde 503, iar UI-ul explică indisponibilitatea;
- nu există un model demonstrativ, preț de rezervă sau antrenare automată.

Este necesar un bundle **de încredere**, produs de proiect, și mediul exact al
antrenării (Python, scikit-learn, numpy, scipy, pandas, joblib). Joblib/pickle poate
executa cod; nu încărca fișiere descărcate sau primite din surse neverificate.
Aplicația nu acceptă upload de model. `CAR_MODEL_PATH` este o configurație a
operatorului local, nu un parametru HTTP.

Bundle-ul așteptat conține `pipeline`, `model_name`, `current_year`, `metrics`
(cel puțin `MAE_EUR` finită și nenegativă), opțional `known_categories` și
`data_period`. Pentru opțiunile formularului sunt preferate categoriile bundle-ului,
inclusiv `models_by_make`. Orice fallback la DB este semnalat: o valoare prezentă
în DB nu este neapărat cunoscută la antrenare.

Versiunile fixate în `requirements-web.txt` sunt mediul verificat al aplicației,
**nu dovada compatibilității cu un artifact absent**. Loaderul respinge avertismentele
scikit-learn de versiune incompatibilă și bundle-urile invalide. Fișierele vechi ale
proiectului nu stochează un manifest complet al mediului; controlul avertismentelor
nu poate demonstra singur compatibilitatea tuturor dependențelor. Confirmă proveniența
și mediul înainte de încărcare. Nu reantrena și nu suprascrie rapoartele existente
doar pentru a porni interfața; o antrenare separată necesită o decizie explicită.

## Câmpuri și modele

- `region`, `seller_type` și `vat` sunt opționale în API și nu mai apar în formular. Pe 8.000 de
  anunțuri de test, lipsa tuturor celor trei crește eroarea medie cu circa 60 EUR. La
  antrenare, aceste câmpuri nu lipsesc aproape niciodată, așa că un câmp gol nu e trimis
  modelului ca „necunoscut”: rețeaua neuronală ar extrapola (de exemplu, 1.368 EUR pentru un
  Golf 2019). Câmpurile goale se completează cu combinațiile județ × vânzător × TVA care
  acoperă 95% din anunțurile din DB (`MarketData.context_mix`), iar prețul este media
  geometrică ponderată a acestor estimări. Fără DB, se folosește valoarea cea mai frecventă
  din `known_categories`.
- În formular, puterea și capacitatea cilindrică sunt obligatorii (cilindreea nu, la electrice).
  Fără putere, eroarea medie crește cu circa 2.300 EUR.
- `train_models.py` salvează și `models/price_models.joblib`, cu toate modelele antrenate.
  Dacă fișierul există, `model_name` alege unul dintre ele; implicit rămâne
  `best_price_model.joblib`. Un fișier invalid este ignorat și rămâne doar modelul implicit.

## Configurație

Nu sunt hardcodate căi personale. Căile implicite se rezolvă relativ la repo.
Variabilele opționale, exemplificate în `.env.example`, se exportă în shell:

```bash
export CAR_DB_PATH=/cale/absoluta/cars_normalized.db
export CAR_MODEL_PATH=/cale/absoluta/model_de_incredere.joblib
```

Aplicația nu citește automat `.env`. Baza este deschisă `mode=ro` cu
`PRAGMA query_only=ON`; nicio rută nu scrie în DB, artifacte sau rapoarte.
Nu rulează scrapere, normalizare, deduplicare sau antrenare la pornire/request.

## Flux și decizii de design

`Browser React/TypeScript → FastAPI → inference.py / SQLite read-only`.

- Formularul este punctul de intrare, nu un landing page. Desktop: formular și
  sumar alături; mobil: o coloană. Navy, fundal luminos și roșu discret pentru brand.
- Marca/modelul/județul sunt căutabile cu tastatura; modelul depinde de marcă.
  Categoriile nu sunt traduse în payload, doar etichetele lor.
- Motorul și puterea sunt opționale. `null` devine `NaN`, niciodată zero.
- Anul devine `car_age` folosind **anul din bundle**, iar `days_on_market=0`.
- API-ul și CLI-ul folosesc aceeași funcție `predict_car`; pipeline-ul include deja
  inversarea logaritmului. Predicția este plafonată la 100–300.000 EUR ca înainte.
- Marja este **estimare ± MAE globală**, cu limita inferioară de minimum 500 EUR.
  Nu este un interval calibrat și nu are un nivel de încredere de 95%.
  Cazul-limită moștenit în care `preț + MAE < 500` este semnalat explicit, iar
  `interval.available=false` împiedică afișarea unui interval inversat.
- Modificarea formularului invalidează rezultatul. Cererile depășite nu îl pot
  repune pe ecran. Categoriile nevăzute cer confirmare explicită; sugestiile nu
  înlocuiesc automat valoarea introdusă.
- Raportul comparativ salvat este separat de modelul activ. Nu există un selector
  fals între trei modele când trainingul salvează doar câștigătorul.

## Semantica explorării

Identitatea unui anunț este întotdeauna **`(source, listing_id)`**, nu o identitate
sigură a vehiculului fizic. Atributele din `listings` sunt starea păstrată de scraper,
nu istoricul complet al tuturor specificațiilor la fiecare colectare.

Populația explorabilă este filtrată coerent, fără ștergerea datelor:

- moneda EUR/EURO/€ este păstrată; RON/LEI este împărțită la **4,97**;
  aceasta este conversia fixă a proiectului, **nu un curs istoric exact**;
- preț valid: **500–150.000 EUR**, după conversie;
- an: 1990–2026; rulaj cunoscut: 0–1.000.000 km;
  putere cunoscută: 20–1.200 CP; cilindree cunoscută: 500–8.000 cm³;
  aceste trei specificații pot lipsi, ca la pregătirea ML;
- data colectării trebuie să fie interpretabilă;
- cel mult **ultima observație validă/anunț/zi** intră în mediană;
  egalitățile de timp sunt departajate prin ID-ul snapshot-ului;
- tabelul folosește ultimul preț **valid**, nu ultimul preț brut;
- punctele apar numai în zilele cu observații valide pentru selecția curentă.

Numărul de anunțuri de sub grafic este suportul punctului respectiv.
Populația poate varia între colectări: schimbarea medianei nu demonstrează
cauzal depreciere, inflație sau evoluția unui grup fix. Cu zero puncte apare o
stare goală; cu un punct se arată doar observația disponibilă, fără tendință fabricată.
Istoricul aceluiași anunț urmează aceeași regulă de preț valid și selecție zilnică.

Totalurile DB și populația filtrată a raportului ML sunt expuse separat. Nu sunt
numite „mașini active”, „mașini vândute” sau populații identice.

## Contract HTTP

Erorile sunt JSON: `{"error":{"code":"…","message":"…","fields":{…}}}`.
Fiecare eroare de câmp are `message` și opțional `suggestions`.

| Rută | Rol |
| --- | --- |
| `GET /api/health` | disponibilitate DB și model, separat |
| `GET /api/metadata` | categorii, proveniența lor, limite, metadata bundle-ului, totaluri DB, raport salvat |
| `POST /api/predict` | input validat → preț EUR, marjă explicită, input canonic, avertismente |
| `GET /api/featured?count=4` | modele alese aleator dintre cele cu cel puțin 300 de anunțuri, cu aceleași date ca `/api/trends` (dashboard) |
| `GET /api/trends?make=&q=&order=name&limit=12&page=1` | evoluția prețului pe model; `order`: `name` (alfabetic), `variation`, `down`, `up`; `q` caută modelele al căror nume sau oricare cuvânt din nume începe cu textul dat (`gl` → GLA, GLC, GLE), fără să țină cont de majuscule, diacritice, spații sau cratime |
| `GET /api/explore` | tabel paginat și mediane zilnice pentru aceleași filtre |
| `GET /api/similar?make=&model_family=&fuel=&year=&mileage_km=` | anunțurile aceluiași model cele mai apropiate de mașina dată (an ±3, același combustibil întâi), afișate sub estimare |
| `GET /api/listings/{source}/{listing_id}` | detalii publice și istoric zilnic |

Exemplu de payload (nu implică existența unui model):

```json
{
  "make": "Volkswagen", "model_family": "Golf", "year": 2019,
  "mileage_km": 150000, "fuel": "petrol", "engine_cc": 1498, "power_hp": 150,
  "model_name": "Gradient Boosting", "allow_unknown_categories": false
}
```

`predict` întoarce 422 la input invalid/categorii neconfirmate, 503 dacă modelul
lipsește, este incompatibil sau inferența eșuează. Anul maxim de predicție provine din bundle; `exploration_limits` păstrează separat
limitele populației DB (1990–2026), chiar dacă modelul are alt an de referință.
`explore` acceptă `make`, `model_family`, `fuel`, `region`, `source`, `year_min`,
`year_max`, `page` (de la 1), `page_size` (1–100) și sortare controlată:
`recent`, `price_asc`, `price_desc`. Filtrarea și paginarea sunt pe server.
Nu se transferă întregul dataset în browser.

`trends` și `featured` arată cât s-a schimbat prețul **aceluiași fel de mașină**
(`src/price_index.py`): pentru fiecare model, o regresie robustă pe `log(preț)` cu anul,
rulajul, puterea, cilindreea, combustibilul, sursa și câte un termen pe zi. Mediana brută
sare când se schimbă mașinile scoase la vânzare (Lexus NX: +47% brut, −2,3% ajustat).
Verificare pe jumătăți aleatoare ale anunțurilor, 258 de modele: diferența tipică între
jumătăți este 7,3 puncte procentuale la mediană și 1,5 la indicele ajustat.

- `change_pct` ± `margin_pct` (95%); `clear` spune dacă schimbarea depășește marja;
- `changes`: aceeași schimbare, cu marja ei, măsurată din fiecare zi anterioară până în ultima;
- `adjusted_series` pornește de la mediana de azi; `series` rămâne mediana brută;
- `same_cars`: câte anunțuri prezente în prima și ultima zi s-au ieftinit/scumpit;
- `explore` întoarce același obiect în `trend` când sunt alese marca și modelul, cu orice alte filtre;
- în plus, `explore` are `trend.by_year`: mediana, percentilele 10–90 și numărul de anunțuri pe an de
  fabricație, din ultima colectare completă; anii cu sub 10 anunțuri lipsesc. Compară mașini diferite
  la aceeași dată, deci nu măsoară direct deprecierea;
- intră doar zilele cu colectare completă (cel puțin 50% din cea mai mare zi);
- sub 10 anunțuri într-o zi nu se calculează evoluția; clasamentul general cere minimum 30
  în prima și în ultima zi.

Calculul durează mai multe secunde, pornește odată cu serverul și rămâne în cache până
se schimbă baza. Limite: dotările, avariile și generația exactă nu sunt cunoscute separat
de an, iar datele sunt prețuri cerute, nu prețuri de vânzare.

Fiecare anunț are `url` (doar către autovit.ro sau auto.ro, altfel `null`), iar cele din
`explore` au și `history`, prețul pe zile. Intervalul `typical_low_eur`–`typical_high_eur`
acoperă 80% dintre anunțuri (percentilele 10–90).

Nu sunt expuse `seller_name`, `seller_id`, descrieri brute, baze întregi, pickle-uri,
stack traces sau căi locale. Titlurile sunt text React, nu HTML injectat.

## Adresele paginilor

Selecția este în adresă, deci se păstrează la reîncărcare, în linkuri și la „înapoi”:

- `#exploreaza?make=Dacia&model_family=Duster&sort=price_asc&page=3` (și `fuel`, `region`, `source`, `year_min`, `year_max`);
- `#exploreaza?make=Dacia&model_family=Duster&anunt=autovit:7043392859` deschide și detaliile anunțului; aici duce
  „Căutare după ID” din dashboard, unde se aleg platforma și ID-ul;
- `#evolutie?make=Dacia&q=du&order=down&page=2`.

O pagină peste ultima o arată pe ultima; valorile greșite sunt ignorate.

## Fotografiile modelelor

Aproape toate dintre primele 400 de modele după numărul de anunțuri au câte o fotografie ilustrativă
de pe Wikimedia Commons. Aplicația le servește local și nu contactează Wikimedia:

- `frontend/public/cars/` — fotografiile, WebP, cel mult 640 px;
- `frontend/src/carImages.json` — autorul, licența și sursa fiecăreia (generat);
- `data/car_image_overrides.json` — corecții manuale: alt articol (`title`), un fișier exact
  (`file`) sau fără fotografie (`skip`).

```bash
python -m pip install Pillow==12.3.0
python -m src.fetch_model_images --top 400
```

La o nouă rulare se descarcă doar fotografiile schimbate. Verifică vizual rezultatul: unele
articole Wikipedia redirecționează spre alt model (de exemplu ML spre GLE). Un model fără
fotografie primește o siluetă. Licențele cer afișarea autorului: creditul apare pe fotografie,
iar lista completă, cu linkuri, este în pagina „Credite foto” din subsol.
Fotografia arată de regulă generația recentă, nu neapărat pe cea din anunțuri.

## Verificări

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
cd frontend
npm run typecheck
npm test
npm run build
```

Testele ML existente antrenează numai modele mici, sintetice, în memorie; testele
API folosesc fixture-uri în directoare temporare. Niciunul nu generează modelul de
producție. Inferența pe artifactul real rămâne neverificată până la furnizarea lui.


## Documentație oficială consultată

- Vite, Getting Started: cerințele Node.js și build-ul local.
- FastAPI, Lifespan / Handling Errors: încărcare la pornire și contractul erorilor.
- scikit-learn, Model persistence: mediul identic și riscurile joblib/pickle.
- scikit-learn 1.7, MLPRegressor: suportul `sample_weight` introdus în 1.7.
