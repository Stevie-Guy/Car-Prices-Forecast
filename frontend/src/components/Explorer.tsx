import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, errorMessage, isAborted } from '../api';
import { compatibleModel, modelsFor, parseInteger } from '../form';
import { date, euro, label, number } from '../format';
import type { Exploration, Listing, Metadata } from '../types';
import { Combobox } from './Combobox';
import { Icon } from './Icon';
import { ListingDialog } from './ListingDialog';
import { PriceChart } from './PriceChart';

interface Filters { make: string; model_family: string; fuel: string; region: string; source: string; year_min: string; year_max: string }
const blankFilters: Filters = { make: '', model_family: '', fuel: '', region: '', source: '', year_min: '', year_max: '' };
export function Explorer({ metadata, onRetryMetadata }: { metadata: Metadata | null; onRetryMetadata: () => void }) {
  const [draft, setDraft] = useState<Filters>({ ...blankFilters });
  const [filters, setFilters] = useState<Filters>({ ...blankFilters });
  const [filterError, setFilterError] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState('recent');
  const [data, setData] = useState<Exploration | null>(null);
  const [pending, setPending] = useState(true);
  const [failure, setFailure] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState<Listing | null>(null);
  const generation = useRef(0);
  const requestController = useRef<AbortController | null>(null);
  const listHeading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const controller = new AbortController(); requestController.current = controller;
    const version = ++generation.current;
    setPending(true); setFailure(null); setData(null);
    const query = new URLSearchParams({ page: String(page), page_size: '20', sort });
    for (const [key, value] of Object.entries(filters)) if (value.trim()) query.set(key, value.trim());
    api.explore(query, controller.signal).then(result => { if (version === generation.current) setData(result); }).catch(error => { if (!isAborted(error) && version === generation.current) setFailure(errorMessage(error)); }).finally(() => { if (version === generation.current) setPending(false); });
    return () => { generation.current++; controller.abort(); };
  }, [filters, page, sort, attempt]);
  function clearCurrent() {
    generation.current++; requestController.current?.abort(); setData(null); setFailure(null); setPending(true);
  }
  function update(field: keyof Filters, value: string) {
    setDraft(previous => ({ ...previous, [field]: value, ...(field === 'make' && metadata ? { model_family: compatibleModel(value, previous.model_family, metadata.exploration_categories) } : {}) }));
    setFilterError(null);
  }
  function apply(event: FormEvent) {
    event.preventDefault();
    const min = draft.year_min ? parseInteger(draft.year_min) : null;
    const max = draft.year_max ? parseInteger(draft.year_max) : null;
    if ((draft.year_min && min === null) || (draft.year_max && max === null) || (min !== null && max !== null && min > max)) {
      setFilterError('Introdu ani întregi și un an de început mai mic sau egal cu anul de sfârșit.'); return;
    }
    const yearLimits = metadata?.exploration_limits?.year ?? { min: 1990, max: 2026 };
    if ((min !== null && (min < yearLimits.min || min > yearLimits.max)) || (max !== null && (max < yearLimits.min || max > yearLimits.max))) {
      setFilterError(`Alege ani între ${yearLimits.min} și ${yearLimits.max}.`); return;
    }
    clearCurrent(); setFilters({ ...draft, year_min: min === null ? '' : String(min), year_max: max === null ? '' : String(max) }); setPage(1);
  }
  function reset() { clearCurrent(); setDraft({ ...blankFilters }); setFilters({ ...blankFilters }); setPage(1); setFilterError(null); }
  const activeFilters = Object.entries(filters).filter(([, value]) => value.trim());
  const dirty = JSON.stringify(draft) !== JSON.stringify(filters);
  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  return <>
    <div className="page-heading"><div><p className="eyebrow">ANUNȚURI COLECTATE. NU O PIAȚĂ LIVE.</p><h1>Privește prețul în context.</h1><p>Explorează prețurile cerute și observațiile reale din zilele de colectare.</p></div><span className="heading-mark" aria-hidden="true"><Icon name="chart" size={32} /></span></div>
    {metadata && !metadata.database.available && <div role="status" className="notice notice-warm"><Icon name="info" /><div><strong>Baza de date nu este disponibilă.</strong><p>{metadata.database.message}</p></div><button className="button button-small button-white" onClick={() => { onRetryMetadata(); setAttempt(value => value + 1); }}>Reverifică</button></div>}
    <form onSubmit={apply} className="panel filter-panel" aria-label="Filtrează anunțurile" noValidate>
      <div className="filter-heading"><h2><Icon name="sliders" size={19} />Alege selecția</h2><button type="button" className="text-button" onClick={reset}>Resetează filtrele</button></div>
      <div className="filter-grid"><Combobox id="filter-make" label="Marcă" value={draft.make} options={metadata?.exploration_categories.make ?? []} onChange={value => update('make', value)} placeholder="Toate mărcile" />
        <Combobox id="filter-model" label="Model" value={draft.model_family} options={metadata ? modelsFor(draft.make, metadata.exploration_categories) : []} onChange={value => update('model_family', value)} placeholder="Toate modelele" />
        <div className="field"><label htmlFor="filter-fuel">Combustibil</label><div className="input-wrap select-wrap"><select id="filter-fuel" value={draft.fuel} onChange={event => update('fuel', event.target.value)}><option value="">Toate tipurile</option>{metadata?.exploration_categories.fuel.map(value => <option key={value} value={value}>{label(value)}</option>)}</select><Icon name="chevron" size={16} /></div></div>
        <Combobox id="filter-region" label="Județ" value={draft.region} options={metadata?.exploration_categories.region ?? []} onChange={value => update('region', value)} placeholder="Toate județele" />
        <div className="field"><label htmlFor="filter-source">Sursă</label><div className="input-wrap select-wrap"><select id="filter-source" value={draft.source} onChange={event => update('source', event.target.value)}><option value="">Toate sursele</option>{metadata?.dataset?.sources.map(({ source }) => <option key={source} value={source}>{label(source)}</option>)}</select><Icon name="chevron" size={16} /></div></div>
        <div className="field"><label htmlFor="filter-year-min">An de la</label><div className="input-wrap"><input id="filter-year-min" inputMode="numeric" value={draft.year_min} onChange={event => update('year_min', event.target.value)} placeholder="Oricare" aria-describedby={filterError ? 'filter-error' : undefined} aria-invalid={!!filterError} /></div></div>
        <div className="field"><label htmlFor="filter-year-max">An până la</label><div className="input-wrap"><input id="filter-year-max" inputMode="numeric" value={draft.year_max} onChange={event => update('year_max', event.target.value)} placeholder="Oricare" aria-describedby={filterError ? 'filter-error' : undefined} aria-invalid={!!filterError} /></div></div>
        <div className="filter-action"><button className="button button-primary" type="submit"><Icon name="search" size={18} />Aplică filtrele</button></div>
      </div>
      {filterError && <p role="alert" className="field-error" id="filter-error">{filterError}</p>}
      {dirty && <p className="filter-dirty">Ai filtre modificate. Apasă „Aplică filtrele” pentru a actualiza rezultatele.</p>}
    </form>
    <div className="selection-summary"><p>{pending ? 'Se încarcă selecția…' : data ? <><strong>{number(data.total)}</strong> {data.total === 1 ? 'anunț în selecția filtrată' : 'anunțuri în selecția filtrată'}</> : 'Selecția nu este disponibilă'}</p><div className="filter-tags">{activeFilters.length ? activeFilters.map(([key, value]) => <span key={key}>{key === 'year_min' ? 'Din ' : key === 'year_max' ? 'Până în ' : ''}{label(value)}</span>) : <span>Toate anunțurile cu preț valid</span>}</div></div>
    {pending && <div className="panel loading-state explore-loading" role="status"><span className="spinner" /><h2>Se citesc datele colectate…</h2><p>Filtrăm anunțurile și agregăm observațiile zilnice.</p></div>}
    {failure && <div className="panel error-state" role="alert"><Icon name="info" size={30} /><h2>Datele nu au putut fi încărcate</h2><p>{failure}</p><button className="button button-secondary" onClick={() => setAttempt(value => value + 1)}><Icon name="refresh" size={17} />Reîncearcă</button></div>}
    {data && <>
      <section className="panel chart-panel"><div className="section-heading"><div><p className="eyebrow">SELECȚIA CURENTĂ</p><h2>Prețul median, pe zile de colectare</h2><p>O observație validă per anunț și zi. Numărul de anunțuri diferă între zile.</p></div><span className="subtle-badge">EUR</span></div><PriceChart points={data.series} /><p className="chart-caution"><Icon name="info" size={16} />Variația medianei nu dovedește deprecierea acelorași mașini sau o evoluție cauzală a pieței.</p></section>
      <section className="panel listings-panel" aria-busy={pending}><div className="section-heading"><div><h2 tabIndex={-1} ref={listHeading}>Anunțurile din selecție</h2><p>Ultimul preț valid observat pentru fiecare anunț.</p></div><div className="sort-control"><label htmlFor="sort-listings">Sortează</label><select id="sort-listings" value={sort} onChange={event => { clearCurrent(); setSort(event.target.value); setPage(1); }}><option value="recent">Cele mai recente observații</option><option value="price_asc">Preț crescător</option><option value="price_desc">Preț descrescător</option></select></div></div>
        {!data.items.length ? <div className="chart-empty"><Icon name="search" size={28} /><h3>Nu am găsit anunțuri</h3><p>Elimină unul sau mai multe filtre pentru o selecție mai largă.</p><button className="text-button" onClick={reset}>Resetează filtrele <Icon name="arrow" size={16} /></button></div> : <div className="table-scroll"><table className="data-table listing-table"><caption className="sr-only">Anunțuri cu ultimul preț valid, sursă și data colectării</caption><thead><tr><th scope="col">Anunț</th><th scope="col">An / kilometraj</th><th scope="col">Preț cerut</th><th scope="col">Sursă / observație</th><th scope="col"><span className="sr-only">Acțiuni</span></th></tr></thead><tbody>{data.items.map(item => <tr key={`${item.source}:${item.listing_id}`}><td data-label="Anunț"><strong className="listing-title">{item.title || [item.make, item.model_family].filter(Boolean).join(' ') || 'Anunț auto'}</strong><span className="cell-secondary">{label(item.fuel)} · {label(item.region)}</span></td><td data-label="An / kilometraj">{item.year ?? '—'}<span className="cell-secondary">{item.mileage_km != null ? `${number(item.mileage_km)} km` : 'Nespecificat'}</span></td><td data-label="Preț cerut" className="price-cell">{euro(item.price_eur)}</td><td data-label="Sursă / observație">{label(item.source)}<span className="cell-secondary">{date(item.scraped_at, true)}</span></td><td><button className="table-detail-button" onClick={() => setSelected(item)} aria-label={`Vezi detalii și istoric: ${item.title || [item.make, item.model_family].filter(Boolean).join(' ')}, ${item.source}, ${item.listing_id}`}>Detalii <Icon name="arrow" size={16} /></button></td></tr>)}</tbody></table></div>}
        {data.total > 0 && <div className="pagination"><p>{number((data.page - 1) * data.page_size + 1)}–{number(Math.min(data.page * data.page_size, data.total))} din {number(data.total)} {data.total === 1 ? 'anunț' : 'anunțuri'}</p><div><button className="button button-small button-secondary" disabled={data.page <= 1} onClick={() => { clearCurrent(); setPage(data.page - 1); }}>Înapoi</button><span>Pagina {data.page} din {totalPages}</span><button className="button button-small button-secondary" disabled={data.page >= totalPages} onClick={() => { clearCurrent(); setPage(data.page + 1); }}>Înainte <Icon name="arrow" size={14} /></button></div></div>}
      </section>
      <details className="policy-details"><summary><Icon name="info" size={17} />Cum este construită această selecție <Icon name="chevron" size={16} /></summary><div><p>{data.policy.population}</p><p>Prețuri valide între {euro(data.policy.min_price_eur)} și {euro(data.policy.max_price_eur)}. Conversie fixă de {data.policy.ron_per_eur.toLocaleString('ro-RO')} RON/EUR, nu curs istoric.</p><p>Regulă zilnică: {data.policy.daily_rule}</p>{data.policy.notes.map(note => <p key={note}>{note}</p>)}</div></details>
    </>}
    {selected && <ListingDialog key={`${selected.source}:${selected.listing_id}`} listing={selected} onClose={() => setSelected(null)} />}
  </>;
}
