# Verificare — Reper Auto

Data verificării: **19 decembrie 2026**, Europe/Bucharest.

## Rezultat

Frontendul și API-ul sunt implementate și au fost pornite atât separat (Vite +
FastAPI), cât și într-un singur proces (build static servit de FastAPI).
Explorarea folosește baza reală. **Predicția pe artifactul real NU este verificată**:
`models/best_price_model.joblib` lipsește. Nu s-a pornit trainingul și nu există
un preț/model de rezervă. Testele cu modele sintetice sunt strict izolate.

## Comenzi executate și rezultat

| Verificare | Rezultat |
| --- | --- |
| Instalare Python în `.venv` cu Python 3.12 | reușită, fără modificarea mediului global |
| `python -m pip install --no-index --no-cache-dir -r requirements-dev.txt` | toate dependențele satisfăcute |
| `python -m pip check` | fără incompatibilități declarate de pachetele instalate |
| `MPLCONFIGDIR=/private/tmp/reper-auto-mpl LOKY_MAX_CPU_COUNT=2 .venv/bin/python -m unittest discover -s tests -v` | **99 teste trecute**: 52 existente + 47 noi |
| `python -m compileall -q src` | trecut |
| `python src/predict_price.py` | pornește și raportează corect lipsa modelului; nu produce preț |
| `npm ci --offline --cache /private/tmp/reper-auto-npm-cache --no-audit` | instalare curată din lockfile reușită |
| `npm run typecheck` | trecut; TypeScript strict și verificarea importurilor neutilizate |
| `npm test` | **23 teste trecute**, 8 fișiere |
| `npm run build` | trecut; build Vite pentru producție generat |
| `npm audit --json` | **0 vulnerabilități raportate** la verificare |
| `git diff --check` | fără erori de whitespace |
| SHA-256 înainte/după pentru cele 7 baze/rapoarte existente inspectate | **niciun fișier schimbat** |

Nu este configurat un linter separat. Nu s-au creat commit-uri, nu s-a făcut push,
nu s-a resetat Git. Fișierul local `.DS_Store` a fost păstrat, nu șters.

## Verificări HTTP și date reale

- `/api/health`: DB disponibilă, model lipsă, stări distincte.
- `POST /api/predict` pe serverul real: **503 `model_unavailable`**, fără preț;
  cererile către fișierele DB/model prin serverul static au primit 404.
- `/api/metadata`: categoriile reale din DB, inclusiv `petrol-cng`, `other` și
  `CrosslistedSeller`; fallback-ul nu este prezentat ca vocabular de training.
- Total brut DB: **92.937 anunțuri / 254.393 observații**.
- Selecție explorabilă implicită: **91.645 anunțuri eligibile**, cinci zile reale.
  Acesta este un rezultat al filtrelor explorării, nu o presupunere din raport.
- Selecția reală Volkswagen / Golf: **2.536 anunțuri eligibile**, cinci puncte;
  verificată prin HTTP și în browser, inclusiv pagina a doua (21–40).
- Istoricul `autovit / 7060923804`: patru zile de observație, deschis în dialog.
- Selecția AVATR / 11: un anunț, o singură zi (12 decembrie 2026);
  UI-ul spune explicit că nu poate descrie o evoluție în timp.
- Selecție fără corespondent: zero anunțuri și grafic gol explicit.
- Identitatea compusă, monedele, snapshot-urile multiple/zi, tie-break-ul,
  ultimul preț valid, filtrele, sortarea, paginarea și lipsa câmpurilor private
  sunt acoperite suplimentar de teste pe baze temporare.

## Verificare vizuală și interacțiuni reale

Inspectat în browser la **1440 × 1000** și **375 × 812**:

- formularul și sursa opțiunilor, lipsa modelului și CTA spre explorare;
- selectarea mărcii cu tastatura și resetarea modelului incompatibil;
- filtrele, graficul și tabelul de suport cu numărul real de anunțuri per punct;
- detaliile/istoricul unui anunț pe desktop și mobil, inclusiv cazul cu un punct;
- starea fără date și paginarea;
- lățimea documentului la mobil este 375 px, fără scroll orizontal;
- mesajul lung despre model și controalele înguste au fost corectate pe mobil;
- API-ul a fost oprit intenționat: a apărut eroare clară, lista veche a dispărut,
  filtrele Volkswagen/Golf au rămas; după repornire, `Reîncearcă` a recuperat
  selecția reală, fără fallback;
- build-ul final servit direct pe portul 8000 a încărcat datele reale și nu a
  raportat erori în consola browserului la verificare.

Succesele/erorile de predicție, confirmarea categoriilor necunoscute și respingerea
răspunsurilor întârziate sunt testate cu fixtures izolate, nu cu un model real în UI.

## Limite rămase

1. Pentru activarea predicției este necesar modelul local de încredere și mediul
   exact al antrenării. După primire trebuie verificată inferența reală și paritatea
   API/CLI pe aceleași intrări; testele de adaptor nu înlocuiesc această etapă.
2. Agregările largi sunt calculate la cerere și pot dura câteva secunde (~3 secunde
   pentru selecția completă în verificarea locală). UI-ul afișează încărcarea.
3. Conversia 4,97 RON/EUR, plafonul populației DB 2026 și marja globală MAE sunt
   limite documentate ale proiectului. Nu există cotații live sau interval calibrat.

## Fișiere adăugate/modificate

- `.env.example`
- `.gitignore`
- `README.md`
- `docs/web-app.md`
- `docs/web-verification.md`
- `frontend/.gitignore`
- `frontend/README.md`
- `frontend/index.html`
- `frontend/package-lock.json`
- `frontend/package.json`
- `frontend/public/favicon.svg`
- `frontend/src/App.tsx`
- `frontend/src/api.ts`
- `frontend/src/components/Combobox.tsx`
- `frontend/src/components/DataContext.tsx`
- `frontend/src/components/Estimator.tsx`
- `frontend/src/components/Explorer.tsx`
- `frontend/src/components/Icon.tsx`
- `frontend/src/components/ListingDialog.tsx`
- `frontend/src/components/PriceChart.tsx`
- `frontend/src/form.ts`
- `frontend/src/format.ts`
- `frontend/src/main.tsx`
- `frontend/src/styles.css`
- `frontend/src/test/App.test.tsx`
- `frontend/src/test/Combobox.test.tsx`
- `frontend/src/test/Estimator.test.tsx`
- `frontend/src/test/Explorer.test.tsx`
- `frontend/src/test/ListingDialog.test.tsx`
- `frontend/src/test/PriceChart.test.tsx`
- `frontend/src/test/api.test.ts`
- `frontend/src/test/fixtures.ts`
- `frontend/src/test/form.test.ts`
- `frontend/src/test/setup.ts`
- `frontend/src/types.ts`
- `frontend/tsconfig.json`
- `frontend/vite.config.ts`
- `requirements-dev.txt`
- `requirements-web.txt`
- `requirements.txt`
- `src/inference.py`
- `src/predict_price.py`
- `src/web_api.py`
- `src/web_data.py`
- `src/web_model.py`
- `tests/test_web_api.py`
- `tests/test_web_data.py`
