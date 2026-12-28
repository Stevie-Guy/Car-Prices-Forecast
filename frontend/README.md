# Reper Auto — frontend

Interfață în română, React + TypeScript + Vite. Nu generează date de rezervă și nu rulează antrenarea. Utilizează contractul HTTP al backendului din acest repository.

## Pornire locală

Cerințe: Node.js 24 și npm. Din `frontend/`:

```sh
npm ci
npm run dev
```

Deschide `http://127.0.0.1:5173`. API-ul trebuie pornit separat la `http://127.0.0.1:8000`, conform instrucțiunilor backendului. Vite transmite doar cererile `/api` către acest serviciu. Serverul ascultă exclusiv local, pe port fix; nu este nevoie de configurare CORS sau chei în frontend.

```sh
npm run typecheck
npm test
npm run build
```

`npm run preview` servește buildul pe `127.0.0.1:4173`, cu același proxy `/api` spre backendul local. Alternativ, backendul poate servi `dist/` sub aceeași origine. Nu publica aplicația pe internet fără o configurare separată.

## Comportamente importante

- Categoriile, limitele, perioada, statisticile și raportul provin din `GET /api/metadata`. Opțiunile din DB sunt marcate explicit ca nefiind dovadă de apartenență la categoriile de antrenare.
- Lipsa modelului lasă formularul vizibil, dezactivează predicția și oferă explorare. Este necesar un artifact local de încredere, `models/best_price_model.joblib`, încărcat de backend într-un mediu Python compatibil. Nu se încarcă fișiere de model din browser și nu se pornește antrenarea automat.
- `POST /api/predict`: numere întregi, opționale `null`, TVA `yes`/`no`, categoriile originale din metadata. Limitele anului provin din model, nu din ceasul browserului. Fiecare modificare invalidează rezultatul și anulează cererea precedentă; un contor de generație respinge inclusiv răspunsuri care ignoră anularea.
- `unknown_categories` păstrează valorile, afișează sugestiile și cere bifarea explicită a confirmării înainte de retrimiterea `allow_unknown_categories: true`. Sugestiile se aplică numai printr-o acțiune a utilizatorului.
- Intervalul este prezentat numai când `interval.available` este adevărat și capetele sunt finite și ordonate. Marja euristică nu este un interval de încredere calibrat.
- Explorarea are filtre aplicate explicit, sortare și paginare pe server. Fiecare grafic afișează punctele reale unite cu o linie, fără valori estimate pentru zilele lipsă, cu detalii la hover/focus și un tabel accesibil. Zero sau o singură observație au stări dedicate.
- Detaliile folosesc întotdeauna perechea `(source, listing_id)` și un dialog nativ cu focus/restaurarea focusului, Escape și închidere la click în exterior.
- Raportul comparativ este o evaluare salvată, nu o listă de modele disponibile. Populația raportului este separată de totalul DB.

## Structură

- `src/api.ts`, `src/types.ts`: client HTTP și contract.
- `src/form.ts`: validare, transformare și dependența marcă–model.
- `src/components/Estimator.tsx`: formular, cerere de predicție, rezultat și sumar.
- `src/components/Explorer.tsx`, `ListingDialog.tsx`, `PriceChart.tsx`: explorare și istoric.
- `src/components/Combobox.tsx`: căutare cu tastatură și categorii manuale.
- `src/components/DataContext.tsx`: proveniență, limite și evaluare salvată.
- `src/test/`: fixtures exclusiv de test; nu sunt importate în aplicația reală.

Design fără fonturi, imagini sau servicii externe: fundal cald, text bleumarin, accent roșu reținut. Layoutul trece de la formular + rezultat la o singură coloană. Tabelul de anunțuri devine o listă de înregistrări etichetate pe mobil.
