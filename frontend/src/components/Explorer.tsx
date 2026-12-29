import { useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, errorMessage, isAborted } from '../api';
import { compatibleModel, modelsFor, parseInteger } from '../form';
import { date, euro, label, number, percent, signedPercent } from '../format';
import { buildHash, pageFrom, useHashQuery } from '../hashQuery';
import type { Exploration, Metadata } from '../types';
import { BrandMark, useBrandLogos } from './BrandMark';
import { CarPhoto } from './CarPhoto';
import { Combobox } from './Combobox';
import { Icon } from './Icon';
import { ListingDialog } from './ListingDialog';
import type { ListingRef } from './ListingDialog';
import { ListingRow } from './ListingRow';
import { Pagination } from './Pagination';
import { PriceChart } from './PriceChart';
import { YearChart } from './YearChart';

interface Filters { make: string; model_family: string; fuel: string; region: string; source: string; year_min: string; year_max: string }
const blankFilters: Filters = { make: '', model_family: '', fuel: '', region: '', source: '', year_min: '', year_max: '' };
const SORTS = ['recent', 'price_asc', 'price_desc'];
type View = 'adjusted' | 'median' | 'years';
const sortParam = (sort: string) => sort === 'recent' ? '' : sort;
function filtersFrom(params: URLSearchParams): Filters {
  const read = (key: keyof Filters) => (params.get(key) ?? '').trim().slice(0, 100);
  const year = (key: 'year_min' | 'year_max') => /^\d{4}$/.test(read(key)) ? read(key) : '';
  return { make: read('make'), model_family: read('model_family'), fuel: read('fuel'), region: read('region'), source: read('source'), year_min: year('year_min'), year_max: year('year_max') };
}
/** `anunt=autovit:123` deschide detaliile acelui anunț peste rezultate. */
function listingFrom(params: URLSearchParams): ListingRef | null {
  const match = /^([a-z]{1,30}):(\d{1,20})$/.exec(params.get('anunt') ?? '');
  return match && { source: match[1], listing_id: match[2] };
}
export function Explorer({ metadata, onRetryMetadata }: { metadata: Metadata | null; onRetryMetadata: () => void }) {
  // Filtrele aplicate, sortarea și pagina sunt în adresă; `draft` este formularul încă neaplicat.
  const [params, go] = useHashQuery('exploreaza');
  const filters = useMemo(() => filtersFrom(params), [params]);
  const page = pageFrom(params);
  const sort = SORTS.includes(params.get('sort') ?? '') ? params.get('sort')! : 'recent';
  const [draft, setDraft] = useState<Filters>(filters);
  const [filterError, setFilterError] = useState<string | null>(null);
  const [data, setData] = useState<Exploration | null>(null);
  const [pending, setPending] = useState(true);
  const [failure, setFailure] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState<ListingRef | null>(null);
  const [view, setView] = useState<View>('adjusted');
  const [since, setSince] = useState('');
  const opened = selected ?? listingFrom(params);
  const generation = useRef(0);
  const focusList = useRef(false);
  const listHeading = useRef<HTMLHeadingElement>(null);
  const logos = useBrandLogos();
  const filterKey = JSON.stringify(filters);
  useEffect(() => { setDraft(filters); setFilterError(null); }, [filterKey]);
  // După schimbarea paginii, lista nouă începe de la primul ei anunț.
  useEffect(() => { if (data && focusList.current) { focusList.current = false; listHeading.current?.focus(); } }, [data]);
  useEffect(() => {
    const controller = new AbortController();
    const version = ++generation.current;
    setPending(true); setFailure(null); setData(null);
    const query = new URLSearchParams({ page: String(page), page_size: '20', sort });
    for (const [key, value] of Object.entries(filters)) if (value.trim()) query.set(key, value.trim());
    api.explore(query, controller.signal).then(result => { if (version === generation.current) setData(result); }).catch(error => { if (!isAborted(error) && version === generation.current) setFailure(errorMessage(error)); }).finally(() => { if (version === generation.current) setPending(false); });
    return () => { generation.current++; controller.abort(); };
  }, [filterKey, page, sort, attempt]);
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
    go({ ...draft, year_min: min === null ? '' : String(min), year_max: max === null ? '' : String(max), sort: sortParam(sort) }); setAttempt(value => value + 1);
  }
  function reset() { setDraft({ ...blankFilters }); setFilterError(null); go({ sort: sortParam(sort) }); }
  function closeListing() {
    setSelected(null);
    if (params.has('anunt')) go({ ...filters, sort: sortParam(sort), page }, true);
  }
  const years = filters.year_min && filters.year_max ? `${filters.year_min}–${filters.year_max}` : filters.year_min ? `din ${filters.year_min}` : filters.year_max ? `până în ${filters.year_max}` : '';
  const otherFilters = [filters.fuel && label(filters.fuel), filters.region, filters.source && label(filters.source), years].filter(value => value.trim());
  const dirty = JSON.stringify(draft) !== JSON.stringify(filters);
  const trend = data?.trend?.adjusted_series ? data.trend : null;
  const changes = trend?.changes ?? [];
  const change = changes.find(item => item.date === since) ?? changes[0] ?? trend;
  const direction = change?.clear ? change.change_pct ?? 0 : 0;
  const same = data?.trend?.same_cars;
  const span = data?.trend?.series ?? [];
  const facts = data?.trend;
  const byYear = data?.trend?.by_year ?? [];
  const views: [View, string][] = [];
  if (trend) views.push(['adjusted', 'Evoluția prețului']);
  views.push(['median', 'Mediana anunțurilor']);
  if (byYear.length > 1) views.push(['years', 'Preț pe ani']);
  // Selecția nouă poate să nu aibă graficul ales înainte.
  const shown = views.some(([key]) => key === view) ? view : views[0][0];
  const adjusted = shown === 'adjusted' ? trend?.adjusted_series : null;
  const baseDate = changes.find(item => item.date === since)?.date ?? adjusted?.[0].date;
  return <>
    <div className="page-heading"><h1>Explorează prețurile</h1></div>
    {metadata && !metadata.database.available && <div role="status" className="notice notice-warm"><Icon name="info" /><div><strong>Baza de date nu este disponibilă.</strong><p>{metadata.database.message}</p></div><button className="button button-small button-white" onClick={() => { onRetryMetadata(); setAttempt(value => value + 1); }}>Reverifică</button></div>}
    <div className="explorer-layout">
    <form onSubmit={apply} className="panel filter-panel" aria-label="Filtrează anunțurile" noValidate>
      <div className="filter-heading"><h2><Icon name="sliders" size={19} />Filtre</h2><button type="button" className="text-button" onClick={reset}>Resetează</button></div>
      <div className="filter-grid"><Combobox id="filter-make" label="Marcă" value={draft.make} options={metadata?.exploration_categories.make ?? []} onChange={value => update('make', value)} placeholder="Toate mărcile" icon={make => <BrandMark make={make} logos={logos} />} />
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
    <div className="explorer-results">
    {pending && <div className="panel loading-state explore-loading" role="status"><span className="spinner" /><h2>Se citesc datele colectate…</h2><p>Filtrăm anunțurile și agregăm observațiile zilnice.</p></div>}
    {failure && <div className="panel error-state" role="alert"><Icon name="info" size={30} /><h2>Datele nu au putut fi încărcate</h2><p>{failure}</p><button className="button button-secondary" onClick={() => setAttempt(value => value + 1)}><Icon name="refresh" size={17} />Reîncearcă</button></div>}
    {data && <>
      <section className="panel chart-panel">
        <div className="section-heading"><div className="selection-head">{filters.make && filters.model_family && <CarPhoto make={filters.make} model={filters.model_family} />}<div><h2 className="selection-title"><BrandMark make={filters.make} logos={logos} size={38} />{[filters.make, filters.model_family].filter(value => value.trim()).join(' ') || 'Toate mărcile'}</h2>
          <p>{[`${number(data.total)} ${data.total === 1 ? 'anunț' : 'anunțuri'}`, ...otherFilters].join(' · ')}</p>{filters.make && filters.model_family && <p className="selection-note">Imagine ilustrativă a modelului</p>}</div></div>
          {views.length > 1 && <div className="segmented" role="group" aria-label="Ce arată graficul">{views.map(([key, name]) => <button key={key} aria-pressed={shown === key} onClick={() => setView(key)}>{name}</button>)}</div>}</div>
        {adjusted && trend && <p className="chart-change"><span className={`delta ${direction > 0 ? 'up' : direction < 0 ? 'down' : 'flat'}`}>{direction ? signedPercent(direction) : 'stabil'}</span>{changes.length > 1 ? <><label htmlFor="chart-since">față de</label><select id="chart-since" value={baseDate} onChange={event => setSince(event.target.value)}>{changes.map(item => <option key={item.date} value={item.date}>{date(item.date, true)}</option>)}</select></> : <>față de {date(adjusted[0].date, true)}</>}</p>}
        {shown === 'years' ? <YearChart points={byYear} /> : <PriceChart points={adjusted ?? data.series} adjusted={!!adjusted} trend={adjusted ? direction : undefined} since={baseDate} />}
        {shown !== 'years' && !!same?.count && <div className="same-cars"><p>Din <strong>{number(same.count)}</strong> {same.count === 1 ? 'anunț prezent' : 'anunțuri prezente'} și pe {date(span[0].date, true)}, și pe {date(span[span.length - 1].date, true)}:</p>
          <ul><li className="down"><strong>{number(same.cheaper)}</strong> ieftinite ({percent(same.cheaper / same.count * 100)})</li><li className="up"><strong>{number(same.dearer)}</strong> scumpite ({percent(same.dearer / same.count * 100)})</li><li><strong>{number(same.count - same.cheaper - same.dearer)}</strong> cu același preț</li></ul></div>}
      </section>
      <section className="panel listings-panel" aria-busy={pending}><div className="section-heading"><h2 tabIndex={-1} ref={listHeading}>Anunțuri</h2><div className="sort-control"><label htmlFor="sort-listings">Sortează</label><select id="sort-listings" value={sort} onChange={event => go({ ...filters, sort: sortParam(event.target.value) })}><option value="recent">Cele mai recente</option><option value="price_asc">Preț crescător</option><option value="price_desc">Preț descrescător</option></select></div></div>
        {facts && span.length > 0 && <dl className="model-facts">{[
          [`Anunțuri pe ${date(span[span.length - 1].date, true)}`, number(span[span.length - 1].listing_count)],
          ['An median', String(facts.median_year)],
          ['Rulaj median', facts.median_mileage_km === null ? 'Nespecificat' : `${number(facts.median_mileage_km)} km`],
          ['Putere mediană', facts.median_power_hp == null ? 'Nespecificată' : `${number(facts.median_power_hp)} CP`],
        ].map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>}
        {!data.items.length ? <div className="chart-empty"><Icon name="search" size={28} /><h3>Nu am găsit anunțuri</h3><p>Elimină unul sau mai multe filtre pentru o selecție mai largă.</p><button className="text-button" onClick={reset}>Resetează filtrele <Icon name="arrow" size={16} /></button></div>
          : <ul className="listing-list">{data.items.map(item => <ListingRow key={`${item.source}:${item.listing_id}`} item={item} logos={logos} onOpen={() => setSelected(item)} />)}</ul>}
        <Pagination page={data.page} pageSize={data.page_size} total={data.total} noun={['anunț', 'anunțuri']} href={target => buildHash('exploreaza', { ...filters, sort: sortParam(sort), page: target })} onNavigate={() => { focusList.current = true; }} />
      </section>
      <details className="policy-details"><summary><Icon name="info" size={17} />Cum este construită această selecție <Icon name="chevron" size={16} /></summary><div><p>{data.policy.population}</p><p>Prețuri valide între {euro(data.policy.min_price_eur)} și {euro(data.policy.max_price_eur)}. Conversie fixă de {data.policy.ron_per_eur.toLocaleString('ro-RO')} RON/EUR, nu curs istoric.</p><p>Regulă zilnică: {data.policy.daily_rule}</p>{data.policy.notes.map(note => <p key={note}>{note}</p>)}</div></details>
    </>}
    </div>
    </div>
    {opened && <ListingDialog key={`${opened.source}:${opened.listing_id}`} listing={opened} onClose={closeListing} />}
  </>;
}
