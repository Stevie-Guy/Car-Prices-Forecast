import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiError, errorMessage, isAborted } from '../api';
import { compatibleModel, emptyForm, engineOptional, modelsFor, parseInteger, toInput, validateForm } from '../form';
import type { CarForm, FormErrors, FormField } from '../form';
import { euro, label, number } from '../format';
import type { Listing, Metadata, ModelOption, Prediction } from '../types';
import type { BrandLogo } from '../brandLogos';
import { BrandMark, useBrandLogos } from './BrandMark';
import { Combobox } from './Combobox';
import { CarPhoto } from './CarPhoto';
import { Icon } from './Icon';
import { ListingDialog } from './ListingDialog';
import { ListingRow } from './ListingRow';

/** Prețul median al anunțurilor cu aceeași marcă și model, an ±1, din ultima zi de colectare. */
interface Market { median: number; count: number; years: string }

export function Estimator({ metadata, metadataLoading, metadataError, onRetry, onExplore }: {
  metadata: Metadata | null; metadataLoading: boolean; metadataError: string | null; onRetry: () => void; onExplore: () => void;
}) {
  const [form, setForm] = useState<CarForm>({ ...emptyForm });
  const [errors, setErrors] = useState<FormErrors>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [unknown, setUnknown] = useState(false);
  const [allowUnknown, setAllowUnknown] = useState(false);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<Prediction | null>(null);
  const [market, setMarket] = useState<Market | null>(null);
  const [edited, setEdited] = useState(false);
  const [chosenModel, setChosenModel] = useState<string | null>(null);
  const generation = useRef(0);
  const controller = useRef<AbortController | null>(null);
  const resultRef = useRef<HTMLElement>(null);
  const logos = useBrandLogos();
  useEffect(() => () => { generation.current++; controller.current?.abort(); }, []);
  useEffect(() => { generation.current++; controller.current?.abort(); setPending(false); setResult(null); setMarket(null); }, [metadata]);
  const ready = !!metadata?.model.available;
  const models: ModelOption[] = metadata?.model.models ?? [];
  const defaultModel = models.find(option => option.default)?.name ?? metadata?.model.model_name ?? null;
  const activeModel = chosenModel ?? defaultModel;
  function invalidate() {
    generation.current++;
    controller.current?.abort();
    setPending(false);
    if (result) setEdited(true);
    setResult(null); setMarket(null);
  }
  function change(field: FormField, value: string) {
    invalidate(); setErrors({}); setFailure(null); setUnknown(false); setAllowUnknown(false);
    setForm(previous => ({ ...previous, [field]: value, ...(field === 'make' && metadata ? { model_family: compatibleModel(value, previous.model_family, metadata.categories) } : {}) }));
  }
  function chooseModel(name: string) {
    setChosenModel(name);
    // Cu un rezultat pe ecran, schimbarea modelului recalculează imediat aceeași mașină.
    if (result) void estimate(name);
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    void estimate(activeModel);
  }
  async function estimate(modelName: string | null) {
    if (!metadata || !ready || (unknown && !allowUnknown)) return;
    const issues = validateForm(form, metadata.limits);
    setErrors(issues);
    if (Object.keys(issues).length) {
      setFailure('Verifică câmpurile marcate înainte de estimare.');
      document.getElementById(`car-${Object.keys(issues)[0]}`)?.focus();
      return;
    }
    controller.current?.abort();
    const requestController = new AbortController(); controller.current = requestController;
    const version = ++generation.current;
    setPending(true); setFailure(null); setResult(null); setMarket(null); setEdited(false);
    try {
      const prediction = await api.predict(toInput(form, allowUnknown, modelName), requestController.signal);
      if (generation.current !== version) return;
      setResult(prediction); setUnknown(false); setErrors({});
      requestAnimationFrame(() => resultRef.current?.focus({ preventScroll: true }));
      void loadMarket(prediction, requestController.signal, version);
    } catch (error) {
      if (isAborted(error) || generation.current !== version) return;
      setFailure(errorMessage(error));
      if (error instanceof ApiError) {
        setErrors(error.detail.fields as FormErrors);
        setUnknown(error.detail.code === 'unknown_categories');
        const first = Object.keys(error.detail.fields)[0];
        if (first) document.getElementById(`car-${first}`)?.focus();
      }
    } finally {
      if (generation.current === version) setPending(false);
    }
  }
  async function loadMarket(prediction: Prediction, signal: AbortSignal, version: number) {
    const year = prediction.input.year;
    // Aceeași marcă, model și combustibil, an ±1: altfel un diesel de 150 CP s-ar compara și cu benzinele mici.
    const query = new URLSearchParams({ make: prediction.input.make, model_family: prediction.input.model_family, fuel: prediction.input.fuel, year_min: String(year - 1), year_max: String(Math.min(year + 1, 2026)), page_size: '1' });
    try {
      const data = await api.explore(query, signal);
      const last = data.series[data.series.length - 1];
      if (generation.current === version && last) setMarket({ median: last.median_price_eur, count: last.listing_count, years: `${label(prediction.input.fuel).toLocaleLowerCase('ro-RO')}, ${year - 1}–${Math.min(year + 1, 2026)}` });
    } catch {
      // Comparația cu piața e un plus; estimarea rămâne afișată și fără ea.
    }
  }
  const issue = (field: FormField) => errors[field]?.message;
  const suggestion = (field: FormField) => errors[field]?.suggestions?.length ? <div className="suggestions">Sugestii: {errors[field]!.suggestions!.map(value => <button key={value} type="button" onClick={() => change(field, value)}>{label(value)}</button>)}</div> : null;
  const numeric = (field: 'year' | 'mileage_km' | 'engine_cc' | 'power_hp', title: string, placeholder: string, unit?: string) => {
    const required = !(field === 'engine_cc' && engineOptional(form.fuel));
    return <div className="field">
      <label htmlFor={`car-${field}`}>{title}{!required && <span className="optional-tag">Opțional pentru electrice</span>}{required && <span className="sr-only"> (obligatoriu)</span>}</label>
      <div className={`input-wrap ${issue(field) ? 'invalid' : ''}`}>
        <input id={`car-${field}`} inputMode="numeric" autoComplete="off" value={form[field]} onChange={event => change(field, event.target.value)} placeholder={placeholder}
          aria-required={required} aria-invalid={!!issue(field)} aria-describedby={issue(field) ? `car-${field}-error` : undefined} />
        {unit && <span className="input-unit">{unit}</span>}
      </div>
      {issue(field) && <p id={`car-${field}-error`} className="field-error">{issue(field)}</p>}
    </div>;
  };
  return <>
    <div className="page-heading"><h1>Calculează prețul mașinii dorite</h1></div>
    {metadataError && <div className="notice notice-error" role="alert"><Icon name="info" /><div><strong>Nu putem încărca informațiile aplicației.</strong><p>{metadataError}</p></div><button className="button button-small button-white" onClick={onRetry}><Icon name="refresh" size={16} />Reîncearcă</button></div>}
    {metadata && !ready && <div className="notice notice-warm" role="status"><Icon name="info" /><div><strong>Estimarea nu este disponibilă momentan.</strong><p>{metadata.model.message || 'Modelul de predicție nu este încă disponibil.'}</p></div><button className="text-button nowrap" onClick={onExplore}>Explorează prețurile <Icon name="arrow" size={16} /></button></div>}
    <div className="estimator-layout">
      <form className="panel estimate-form" onSubmit={submit} noValidate aria-label="Detaliile mașinii">
        {metadataLoading && <div role="status" className="loading-inline"><span className="spinner" />Se încarcă opțiunile…</div>}
        <fieldset><legend><span className="section-index">01</span> Mașina</legend>
          <div className="form-grid">
            <div><Combobox id="car-make" label="Marcă" value={form.make} options={metadata?.categories.make ?? []} onChange={value => change('make', value)} placeholder="Ex. Volkswagen" required error={issue('make')} icon={make => <BrandMark make={make} logos={logos} />} />{suggestion('make')}</div>
            <div><Combobox id="car-model_family" label="Model" value={form.model_family} options={metadata ? modelsFor(form.make, metadata.categories) : []} onChange={value => change('model_family', value)} placeholder={form.make ? 'Caută modelul' : 'Alege întâi marca'} required error={issue('model_family')} />{suggestion('model_family')}</div>
            {numeric('year', 'An de fabricație', 'Ex. 2019')}
            {numeric('mileage_km', 'Kilometraj', 'Ex. 180.000', 'km')}
            <div className="field">
              <label htmlFor="car-fuel">Combustibil<span className="sr-only"> (obligatoriu)</span></label>
              <div className={`input-wrap select-wrap ${issue('fuel') ? 'invalid' : ''}`}>
                <select id="car-fuel" value={form.fuel} onChange={event => change('fuel', event.target.value)} aria-required="true" aria-invalid={!!issue('fuel')} aria-describedby={issue('fuel') ? 'car-fuel-error' : undefined}>
                  <option value="">Alege combustibilul</option>
                  {metadata?.categories.fuel.map(value => <option key={value} value={value}>{label(value)}</option>)}
                </select><Icon name="chevron" size={17} />
              </div>
              {issue('fuel') && <p className="field-error" id="car-fuel-error">{issue('fuel')}</p>}{suggestion('fuel')}
            </div>
            {numeric('power_hp', 'Putere', 'Ex. 150', 'CP')}
            {numeric('engine_cc', 'Capacitate cilindrică', 'Ex. 1.998', 'cm³')}
          </div>
        </fieldset>
        {models.length > 1 && <fieldset className="model-fieldset"><legend><span className="section-index">02</span> Modelul de estimare</legend>
          <div className="model-options" role="radiogroup" aria-label="Modelul de estimare">{models.map(option => <label key={option.name} className={`model-option ${activeModel === option.name ? 'selected' : ''}`}>
            <input type="radio" name="price-model" value={option.name} checked={activeModel === option.name} onChange={() => chooseModel(option.name)} />
            <span className="model-option-name">{label(option.name)}{option.default && <span className="model-badge">Recomandat</span>}</span>
            {option.metrics.MAE_EUR != null && <span className="model-option-meta">Eroare medie {euro(option.metrics.MAE_EUR)}</span>}
          </label>)}</div>
        </fieldset>}
        {failure && <div className="form-feedback" role="alert"><strong>{unknown ? 'Confirmă categoriile necunoscute' : 'Estimarea nu a putut fi realizată'}</strong><p>{failure}</p>{unknown && <label className="check-label"><input type="checkbox" checked={allowUnknown} onChange={event => { invalidate(); setAllowUnknown(event.target.checked); }} /><span>Înțeleg că aceste categorii nu au fost văzute la antrenare și că estimarea poate fi mai puțin precisă. Doresc să continui cu valorile introduse.</span></label>}</div>}
        <div className="form-actions"><button type="submit" className="button button-primary" disabled={!ready || pending || (unknown && !allowUnknown)}>{pending ? <><span className="spinner" />Se calculează…</> : <><span>{failure && !unknown ? 'Reîncearcă' : 'Calculează prețul'}</span><Icon name="arrow" size={19} /></>}</button><p><Icon name="info" size={14} />Preț cerut estimat, nu preț final de vânzare.</p></div>
      </form>
      <aside className="result-rail" aria-label="Rezultatul estimării">
        <section className={`result-card ${result ? 'has-result' : ''}`} tabIndex={-1} ref={resultRef} aria-live="polite" aria-busy={pending}>
          {pending ? <div className="result-intro"><div className="result-symbol"><span className="spinner" /></div><h2>Se calculează prețul…</h2></div>
            : result ? <ResultView result={result} market={market} />
            : <div className="result-intro"><div className="result-symbol"><Icon name="car" size={38} /></div><h2>{edited ? 'Ai schimbat detaliile.' : 'Prețul estimat apare aici.'}</h2><p>{edited ? 'Apasă din nou „Calculează prețul” pentru rezultatul actualizat.' : 'Completează datele mașinii din stânga.'}</p></div>}
        </section>
        <Summary form={form} result={result} />
        {result?.warnings.length ? <div className="notice notice-warm result-warnings"><Icon name="info" size={18} /><div><strong>De reținut</strong>{result.warnings.map(warning => <p key={warning}>{warning}</p>)}</div></div> : null}
      </aside>
    </div>
    {result && <SimilarListings car={result.input} logos={logos} />}
  </>;
}

/** Anunțurile din baza de date cele mai apropiate de mașina estimată. */
function SimilarListings({ car, logos }: { car: Prediction['input']; logos: Map<string, BrandLogo> | null }) {
  const [items, setItems] = useState<Listing[] | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState<Listing | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    setItems(null); setFailure(null);
    const query = new URLSearchParams();
    for (const field of ['make', 'model_family', 'fuel', 'year', 'mileage_km', 'power_hp', 'engine_cc'] as const) {
      if (car[field] != null) query.set(field, String(car[field]));
    }
    api.similar(query, controller.signal)
      .then(data => { if (!controller.signal.aborted) setItems(data.items); })
      .catch(error => { if (!controller.signal.aborted) setFailure(errorMessage(error)); });
    return () => controller.abort();
  }, [car, attempt]);
  return <section className="panel listings-panel" aria-label="Anunțuri similare" aria-busy={!items && !failure}>
    <div className="section-heading"><h2>Anunțuri similare</h2></div>
    {failure ? <p className="similar-status" role="alert">{failure}<button type="button" className="text-button" onClick={() => setAttempt(value => value + 1)}>Reîncearcă</button></p>
      : !items ? <p className="similar-status" role="status">Se caută anunțuri similare…</p>
      : !items.length ? <p className="similar-status">Nu avem în baza de date anunțuri apropiate de această mașină.</p>
      : <ul className="listing-list">{items.map(item => <ListingRow key={`${item.source}:${item.listing_id}`} item={item} logos={logos} onOpen={() => setSelected(item)} />)}</ul>}
    {selected && <ListingDialog key={`${selected.source}:${selected.listing_id}`} listing={selected} onClose={() => setSelected(null)} />}
  </section>;
}

function ResultView({ result, market }: { result: Prediction; market: Market | null }) {
  const { low_eur: low, high_eur: high } = result.interval;
  const range = result.interval.available && Number.isFinite(low) && Number.isFinite(high) && low <= high;
  const diff = market ? (result.price_eur / market.median - 1) * 100 : null;
  return <>
    <div className="result-overline"><span>PREȚ ESTIMAT</span>{result.model.model_name && <span className="result-chip">{label(result.model.model_name)}</span>}</div>
    <p className="result-price">{number(result.price_eur)} <span>EUR</span></p>
    {range ? <PriceScale low={low} high={high} price={result.price_eur} market={market?.median ?? null} /> : <p className="result-range">Marja nu este disponibilă pentru această estimare</p>}
    {market && diff !== null && <div className="market-compare">
      <div className="market-stat"><span>Mediana pieței</span><strong>{euro(market.median)}</strong><small>{number(market.count)} anunțuri similare · {market.years}</small></div>
      <div className={`market-diff ${Math.abs(diff) < 5 ? 'even' : diff < 0 ? 'below' : 'above'}`}><strong>{Math.abs(diff) < 5 ? '≈' : diff < 0 ? '▼' : '▲'} {Math.abs(diff).toLocaleString('ro-RO', { maximumFractionDigits: 0 })}%</strong><span>{Math.abs(diff) < 5 ? 'în linie cu piața' : diff < 0 ? 'sub mediană' : 'peste mediană'}</span></div>
    </div>}
  </>;
}

/** Bară orizontală: marja estimării, prețul estimat și, dacă există, mediana pieței. */
function PriceScale({ low, high, price, market }: { low: number; high: number; price: number; market: number | null }) {
  const values = [low, high, price, ...(market != null ? [market] : [])];
  const min = Math.min(...values), max = Math.max(...values);
  const pad = (max - min) * 0.12 || max * 0.1;
  const start = Math.max(0, min - pad), end = max + pad;
  const at = (value: number) => `${((value - start) / (end - start)) * 100}%`;
  return <div className="price-scale" aria-label={`Marjă orientativă ${euro(low)} – ${euro(high)}`}>
    <div className="scale-track">
      <span className="scale-band" style={{ left: at(low), width: `calc(${at(high)} - ${at(low)})` }} />
      {market != null && <span className="scale-market" style={{ left: at(market) }} title="Mediana pieței" />}
      <span className="scale-marker" style={{ left: at(price) }} />
    </div>
    <div className="scale-labels"><span>{euro(low)}</span><span>{euro(high)}</span></div>
  </div>;
}

function formatOptional(value: string | number | null, unit: string): string | null {
  if (value === '' || value === null) return null;
  const numeric = typeof value === 'number' ? value : parseInteger(value);
  return numeric === null ? 'De verificat' : `${number(numeric)} ${unit}`;
}
function Summary({ form, result }: { form: CarForm; result: Prediction | null }) {
  const car = result?.input ?? form;
  const rows = [
    ['Mașină', [car.make, car.model_family].filter(Boolean).join(' ') || '—'],
    ['An / kilometraj', [car.year || null, formatOptional(car.mileage_km, 'km')].filter(value => value != null).join(' · ') || '—'],
    ['Combustibil', car.fuel ? label(car.fuel) : '—'],
    ['Putere / cilindree', [formatOptional(car.power_hp, 'CP'), formatOptional(car.engine_cc, 'cm³')].filter(Boolean).join(' · ') || '—'],
  ];
  return <section className="summary-card">{car.make && car.model_family && <CarPhoto make={car.make} model={car.model_family} />}<h3>{result ? 'Datele trimise' : 'Pe scurt'}</h3><dl>{rows.map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl></section>;
}
