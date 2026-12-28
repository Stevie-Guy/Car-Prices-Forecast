import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiError, errorMessage, isAborted } from '../api';
import { compatibleModel, emptyForm, modelsFor, parseInteger, toInput, validateForm } from '../form';
import type { CarForm, FormErrors, FormField } from '../form';
import { euro, label, number } from '../format';
import type { Metadata, Prediction } from '../types';
import { Combobox } from './Combobox';
import { Icon } from './Icon';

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
  const [edited, setEdited] = useState(false);
  const generation = useRef(0);
  const controller = useRef<AbortController | null>(null);
  const resultRef = useRef<HTMLElement>(null);
  useEffect(() => () => { generation.current++; controller.current?.abort(); }, []);
  useEffect(() => { generation.current++; controller.current?.abort(); setPending(false); setResult(null); }, [metadata]);
  const ready = !!metadata?.model.available;
  function invalidate() {
    generation.current++;
    controller.current?.abort();
    setPending(false);
    if (result) setEdited(true);
    setResult(null);
  }
  function change(field: FormField, value: string) {
    invalidate(); setErrors({}); setFailure(null); setUnknown(false); setAllowUnknown(false);
    setForm(previous => ({ ...previous, [field]: value, ...(field === 'make' && metadata ? { model_family: compatibleModel(value, previous.model_family, metadata.categories) } : {}) }));
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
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
    setPending(true); setFailure(null); setResult(null); setEdited(false);
    try {
      const prediction = await api.predict(toInput(form, allowUnknown), requestController.signal);
      if (generation.current !== version) return;
      setResult(prediction); setUnknown(false); setErrors({});
      requestAnimationFrame(() => resultRef.current?.focus({ preventScroll: true }));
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
  const issue = (field: FormField) => errors[field]?.message;
  const suggestion = (field: FormField) => errors[field]?.suggestions?.length ? <div className="suggestions">Sugestii: {errors[field]!.suggestions!.map(value => <button key={value} type="button" onClick={() => change(field, value)}>{label(value)}</button>)}</div> : null;
  const numeric = (field: 'year' | 'mileage_km' | 'engine_cc' | 'power_hp', title: string, placeholder: string, unit?: string) => <div className="field">
    <label htmlFor={`car-${field}`}>{title}{(field === 'year' || field === 'mileage_km') && <span className="sr-only"> (obligatoriu)</span>}</label>
    <div className={`input-wrap ${issue(field) ? 'invalid' : ''}`}>
      <input id={`car-${field}`} inputMode="numeric" autoComplete="off" value={form[field]} onChange={event => change(field, event.target.value)} placeholder={placeholder}
        aria-required={field === 'year' || field === 'mileage_km'} aria-invalid={!!issue(field)} aria-describedby={issue(field) ? `car-${field}-error` : undefined} />
      {unit && <span className="input-unit">{unit}</span>}
    </div>
    {issue(field) && <p id={`car-${field}-error`} className="field-error">{issue(field)}</p>}
  </div>;
  const categorical = (field: 'fuel' | 'seller_type', title: string) => <div className="field">
    <label htmlFor={`car-${field}`}>{title}<span className="sr-only"> (obligatoriu)</span></label>
    <div className={`input-wrap select-wrap ${issue(field) ? 'invalid' : ''}`}>
      <select id={`car-${field}`} value={form[field]} onChange={event => change(field, event.target.value)} aria-required="true" aria-invalid={!!issue(field)} aria-describedby={issue(field) ? `car-${field}-error` : undefined}>
        <option value="">Alege {field === 'fuel' ? 'combustibilul' : 'tipul vânzătorului'}</option>
        {metadata?.categories[field].map(value => <option key={value} value={value}>{label(value)}</option>)}
      </select><Icon name="chevron" size={17} />
    </div>
    {issue(field) && <p className="field-error" id={`car-${field}-error`}>{issue(field)}</p>}{suggestion(field)}
  </div>;
  return <>
    <div className="page-heading"><div><p className="eyebrow">MAI MULTĂ CLARITATE. ÎNAINTE DE NEGOCIERE.</p><h1>Un reper pentru mașina ta.</h1><p>Completează detaliile și află un preț cerut estimat, în contextul datelor colectate.</p></div><span className="heading-mark" aria-hidden="true"><Icon name="car" size={32} /></span></div>
    {metadataError && <div className="notice notice-error" role="alert"><Icon name="info" /><div><strong>Nu putem încărca informațiile aplicației.</strong><p>{metadataError}</p></div><button className="button button-small button-white" onClick={onRetry}><Icon name="refresh" size={16} />Reîncearcă</button></div>}
    {metadata && !ready && <div className="notice notice-warm" role="status"><Icon name="info" /><div><strong>Estimarea nu este disponibilă momentan.</strong><p>{metadata.model.message || 'Modelul de predicție nu este încă disponibil.'} Poți completa formularul și explora datele reale între timp.</p></div><button className="text-button nowrap" onClick={onExplore}>Explorează datele <Icon name="arrow" size={16} /></button></div>}
    <div className="estimator-layout">
      <form className="panel estimate-form" onSubmit={submit} noValidate aria-label="Detaliile mașinii">
        <div className="panel-heading"><div className="step-icon"><Icon name="car" size={20} /></div><div><h2>Detaliile mașinii</h2><p>Toate câmpurile sunt necesare, cu excepția celor opționale.</p></div></div>
        {metadataLoading && <div role="status" className="loading-inline"><span className="spinner" />Se încarcă opțiunile din API…</div>}
        {metadata && metadata.category_source !== 'model' && <div className="category-note"><Icon name="info" size={16} /><p>{metadata.category_warning || (metadata.category_source === 'unavailable' ? 'Categoriile nu sunt disponibile momentan. Nu afișăm opțiuni inventate.' : 'Opțiunile provin integral sau parțial din baza de date; nu sunt o confirmare că modelul le-a văzut la antrenare.')}</p></div>}
        <fieldset><legend><span className="section-index">01</span> Mașina</legend>
          <div className="form-grid">
            <div><Combobox id="car-make" label="Marcă" value={form.make} options={metadata?.categories.make ?? []} onChange={value => change('make', value)} placeholder="Ex. Volkswagen" required error={issue('make')} />{suggestion('make')}</div>
            <div><Combobox id="car-model_family" label="Model" value={form.model_family} options={metadata ? modelsFor(form.make, metadata.categories) : []} onChange={value => change('model_family', value)} placeholder={form.make ? 'Caută modelul' : 'Alege întâi marca'} required error={issue('model_family')} />{suggestion('model_family')}</div>
            {numeric('year', 'An de fabricație', 'Ex. 2019')}
            {numeric('mileage_km', 'Kilometraj', 'Ex. 180.000', 'km')}
            {categorical('fuel', 'Combustibil')}
            <div><Combobox id="car-region" label="Județ" value={form.region} options={metadata?.categories.region ?? []} onChange={value => change('region', value)} placeholder="Caută județul" required error={issue('region')} />{suggestion('region')}</div>
          </div>
          <details className="optional-details" open={!!(errors.engine_cc || errors.power_hp) || undefined}>
            <summary><span><Icon name="sliders" size={17} /> Motorizare și putere <span className="optional-tag">Opțional</span></span><Icon name="chevron" size={17} /></summary>
            <div className="optional-content"><p>Nu le cunoști? Lasă-le necompletate. Pentru electrice, cilindreea poate rămâne goală.</p><div className="form-grid">{numeric('engine_cc', 'Capacitate cilindrică', 'Ex. 1.998', 'cm³')}{numeric('power_hp', 'Putere', 'Ex. 150', 'CP')}</div></div>
          </details>
        </fieldset>
        <fieldset className="listing-fieldset"><legend><span className="section-index">02</span> Anunțul</legend><div className="form-grid">
          {categorical('seller_type', 'Vânzător')}
          <div className="field"><label htmlFor="car-vat">TVA deductibil</label><div className="input-wrap select-wrap"><select id="car-vat" value={form.vat} onChange={event => change('vat', event.target.value)}><option value="no">Nu</option><option value="yes">Da</option></select><Icon name="chevron" size={17} /></div>{issue('vat') && <p className="field-error">{issue('vat')}</p>}</div>
        </div></fieldset>
        {failure && <div className="form-feedback" role="alert"><strong>{unknown ? 'Confirmă categoriile necunoscute' : 'Estimarea nu a putut fi realizată'}</strong><p>{failure}</p>{unknown && <label className="check-label"><input type="checkbox" checked={allowUnknown} onChange={event => { invalidate(); setAllowUnknown(event.target.checked); }} /><span>Înțeleg că aceste categorii nu au fost văzute la antrenare și că estimarea poate fi mai puțin precisă. Doresc să continui cu valorile introduse.</span></label>}</div>}
        <div className="form-actions"><button type="submit" className="button button-primary" disabled={!ready || pending || (unknown && !allowUnknown)}>{pending ? <><span className="spinner" />Se calculează estimarea…</> : <><span>{failure && !unknown ? 'Reîncearcă estimarea' : 'Estimează prețul'}</span><Icon name="arrow" size={19} /></>}</button><p><Icon name="info" size={14} />Preț cerut estimat, nu preț final de vânzare.</p></div>
      </form>
      <aside className="result-rail" aria-label="Sumarul estimării">
        <section className={`result-card ${result ? 'has-result' : ''}`} tabIndex={-1} ref={resultRef} aria-live="polite" aria-busy={pending}>
          <div className="result-overline"><span className="tiny-line" />{result ? 'ESTIMAREA TA' : 'REPERUL TĂU DE PREȚ'}<Icon name={result ? 'check' : 'car'} size={20} /></div>
          {pending ? <div className="result-intro"><div className="result-symbol"><span className="spinner" /></div><h2>Căutăm reperul potrivit.</h2><p>Modelul analizează caracteristicile introduse.</p></div> : result ? <>
            <p className="price-label">Preț cerut estimat</p><p className="result-price">{number(result.price_eur)} <span>EUR</span></p>
            {result.interval.available && Number.isFinite(result.interval.low_eur) && Number.isFinite(result.interval.high_eur) && result.interval.low_eur <= result.interval.high_eur ? <div className="result-range"><span>Marjă orientativă</span><strong>{euro(result.interval.low_eur)} – {euro(result.interval.high_eur)}</strong><small>Estimare ± eroarea medie globală (MAE). Nu este un interval de încredere calibrat.</small></div> : <p className="result-range">Marja nu este disponibilă pentru această estimare</p>}
            <p className="result-footnote">Un punct de plecare pentru comparație, nu o valoare garantată sau un preț final negociat.</p>
          </> : <div className="result-intro"><div className="result-symbol"><Icon name="car" size={38} /></div><h2>{edited ? 'Ai schimbat detaliile.' : ready ? 'O estimare, cu context.' : 'Date reale. Așteptări corecte.'}</h2><p>{edited ? 'Estimarea anterioară a fost eliminată. Trimite din nou formularul pentru un rezultat actualizat.' : ready ? 'Completează formularul. Aici vei găsi prețul estimat și marja sa orientativă.' : 'Nu afișăm un preț fără un model disponibil. Între timp, vezi prețurile cerute în anunțurile colectate.'}</p>{!ready && <button className="button button-ghost-light" onClick={onExplore}>Explorează datele <Icon name="arrow" size={17} /></button>}</div>}
          <div className="result-model"><Icon name="calendar" size={16} /><span>{result?.model.data_period ?? metadata?.model.data_period ?? 'Perioada estimării va fi indicată aici'}</span></div>
        </section>
        <Summary form={form} result={result} />
        {result?.warnings.length ? <div className="notice notice-warm result-warnings"><Icon name="info" size={18} /><div><strong>De reținut</strong>{result.warnings.map(warning => <p key={warning}>{warning}</p>)}</div></div> : null}
        {result && <div className="model-caption"><span>Model utilizat</span><strong>{result.model.model_name ?? 'Nespecificat'}</strong>{result.model.metrics?.MAE_EUR != null && <p>Eroare medie globală: {euro(result.model.metrics.MAE_EUR)}. Eroarea unei anumite estimări poate fi mai mare.</p>}</div>}
        <div className="rail-note"><Icon name="info" size={18} /><p>Starea tehnică, dotările și istoricul de service pot influența prețul, dar nu sunt evaluate individual de acest model.</p></div>
      </aside>
    </div>
  </>;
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
    ['Combustibil', car.fuel ? label(car.fuel) : '—'], ['Județ', car.region || '—'],
    ['Vânzător', car.seller_type ? label(car.seller_type) : '—'], ['TVA deductibil', label(car.vat)],
    ['Cilindree / putere', [formatOptional(car.engine_cc, 'cm³'), formatOptional(car.power_hp, 'CP')].filter(Boolean).join(' · ') || 'Nespecificate'],
  ];
  return <section className="summary-card"><h3>{result ? 'Datele trimise' : 'Pe scurt'}</h3><dl>{rows.map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl></section>;
}
