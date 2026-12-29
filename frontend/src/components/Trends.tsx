import { useEffect, useRef, useState } from 'react';
import { api, errorMessage, isAborted } from '../api';
import { normalize } from '../form';
import { date, number, signedPercent } from '../format';
import { buildHash, pageFrom, useHashQuery } from '../hashQuery';
import type { Metadata, TrendOrder, TrendRanking } from '../types';
import { BrandMark, useBrandLogos } from './BrandMark';
import { Combobox } from './Combobox';
import { Icon } from './Icon';
import { Pagination } from './Pagination';
import { TrendCard } from './TrendCard';

const PAGE_SIZE = 12;
const ORDERS: TrendOrder[] = ['variation', 'name', 'down', 'up'];

export function Trends({ metadata, onExplore }: { metadata: Metadata | null; onExplore: (make: string, model: string) => void }) {
  // Marca, căutarea, ordinea și pagina sunt în adresă, deci „înapoi” din explorare revine la aceeași listă.
  const [params, go] = useHashQuery('evolutie');
  const make = (params.get('make') ?? '').trim().slice(0, 100), query = (params.get('q') ?? '').trim().slice(0, 100);
  const order = ORDERS.find(option => option === params.get('order')) ?? 'variation';
  const page = pageFrom(params);
  const [draft, setDraft] = useState(make);
  const [search, setSearch] = useState(query);
  const [data, setData] = useState<TrendRanking | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const focusList = useRef(false);
  const logos = useBrandLogos();
  const makes = metadata?.exploration_categories.make ?? [];
  const values = (next: { make?: string; q?: string; order?: TrendOrder; page?: number }) => {
    const chosen = { make, q: query, order, page: 1, ...next };
    return { ...chosen, order: chosen.order === 'variation' ? '' : chosen.order };
  };
  // Căutăm după o scurtă pauză în tastare, nu la fiecare literă.
  useEffect(() => {
    if (search.trim() === query) return;
    const timer = setTimeout(() => go(values({ q: search }), true), 300);
    return () => clearTimeout(timer);
  }, [search, make, order]);
  // „Înapoi” sau un link pot schimba selecția fără formular.
  useEffect(() => setDraft(make), [make]);
  useEffect(() => setSearch(current => current.trim() === query ? current : query), [query]);
  useEffect(() => {
    const controller = new AbortController();
    setData(null); setFailure(null);
    const request = new URLSearchParams({ order, limit: String(PAGE_SIZE), page: String(page) });
    if (make) request.set('make', make);
    if (query) request.set('q', query);
    api.trends(request, controller.signal)
      .then(result => { if (!controller.signal.aborted) setData(result); })
      .catch(error => { if (!isAborted(error) && !controller.signal.aborted) setFailure(errorMessage(error)); });
    return () => controller.abort();
  }, [make, order, page, query, attempt]);
  useEffect(() => { if (data && focusList.current) { focusList.current = false; heading.current?.focus(); } }, [data]);
  function typeMake(value: string) {
    setDraft(value);
    const match = value.trim() ? makes.find(option => normalize(option) === normalize(value)) : '';
    if (match !== undefined && match !== make) go(values({ make: match }));
  }
  // Marca poate fi scrisă înainte să se încarce lista de mărci.
  useEffect(() => { if (draft.trim()) typeMake(draft); }, [metadata]);
  const tabs: { order: TrendOrder; text: string }[] = [
    { order: 'variation', text: 'Au variat cel mai mult' },
    { order: 'name', text: 'Toate modelele (A–Z)' },
    { order: 'down', text: 'Au scăzut cel mai mult' },
    { order: 'up', text: 'Au crescut cel mai mult' },
  ];
  const days = data?.items.reduce<string[]>((longest, item) => item.series.length > longest.length ? item.series.map(point => point.date) : longest, []) ?? [];
  return <>
    <div className="page-heading"><h1>Evoluția prețurilor</h1></div>
    <section className="panel trends-panel" aria-labelledby="trends-title">
      <div className="trends-controls">
        <div className="trends-make"><Combobox id="trends-make" label="Marcă" value={draft} options={makes} onChange={typeMake} placeholder="Toate mărcile" allowCustom={false} icon={value => <BrandMark make={value} logos={logos} />} />
          <div className="field trends-search"><label htmlFor="trends-search">Model</label>
            <div className="input-wrap"><input id="trends-search" type="search" value={search} onChange={event => setSearch(event.target.value)} autoComplete="off"
              placeholder={make ? `Caută un model ${make}${make === 'Mercedes-Benz' ? ', ex. GL' : ''}` : 'Caută un model, ex. Golf'} /><Icon name="search" size={16} /></div></div>
          {(make || search) && <button className="text-button" onClick={() => { setDraft(''); setSearch(''); go(values({ make: '', q: '' })); }}><Icon name="close" size={14} />Resetează</button>}</div>
        <div className="segmented" role="group" aria-label="Ordinea modelelor">{tabs.map(tab => <button key={tab.order} aria-pressed={order === tab.order} onClick={() => { if (tab.order !== order) go(values({ order: tab.order })); }}>{tab.text}</button>)}</div>
      </div>
      <div className="section-heading"><div><h2 id="trends-title" tabIndex={-1} ref={heading}>{make || 'Toate mărcile'}{query && <span className="trends-query"> · „{query}”</span>}</h2>
        <p role="status">{data ? `${number(data.total)} ${data.total === 1 ? 'model' : 'modele'}${days.length > 1 ? `, prețuri comparate între ${date(days[0], true)} și ${date(days[days.length - 1])}` : ''}.` : failure ? '' : 'Se calculează evoluția…'}</p></div></div>
      {data?.market_change_pct != null && <p className="market-change">Pe ansamblul pieței: <strong>{signedPercent(data.market_change_pct)}</strong> pentru o mașină de același fel.</p>}
      {failure ? <div className="error-state" role="alert"><Icon name="info" size={26} /><p>{failure}</p><button className="button button-small button-secondary" onClick={() => setAttempt(value => value + 1)}>Reîncearcă</button></div>
        : data && !data.items.length ? <div className="chart-empty"><Icon name="chart" size={28} /><h3>Niciun model de afișat</h3><p>{query && (order === 'variation' || order === 'name') ? `Niciun model${make ? ` ${make}` : ''} nu începe cu „${query}”.` : order === 'variation' || order === 'name' ? 'Nu avem prețuri valide pentru această marcă.' : `Niciun model nu ${order === 'down' ? 's-a ieftinit' : 's-a scumpit'} între zilele comparate, la mașini de același fel.`}</p></div>
        : <div className="featured-grid trends-grid" aria-busy={!data}>{data ? data.items.map(item => <TrendCard key={`${item.make}:${item.model_family}`} item={item} logos={logos} latest={metadata?.dataset?.end_date ?? undefined} onOpen={() => onExplore(item.make, item.model_family)} />)
          : Array.from({ length: 6 }, (_, index) => <div key={index} className="featured-card skeleton" />)}</div>}
      {!failure && data && <Pagination page={data.page} pageSize={PAGE_SIZE} total={data.total} noun={['model', 'modele']} href={target => buildHash('evolutie', values({ page: target }))} onNavigate={() => { focusList.current = true; }} />}
      {data && <p className="policy-note">Procentul compară mașini de același fel: scoatem automat diferențele de an, rulaj, putere, motor și combustibil, ca prețul să nu pară că sare doar pentru că s-au pus la vânzare mașini mai noi sau mai vechi. „Stabil” înseamnă că schimbarea e mai mică decât marja de eroare. {!make && !query && `În clasament intră modelele cu cel puțin ${data.min_listings} de anunțuri în prima și în ultima zi. `}Sunt prețuri cerute în anunțuri, nu prețuri de vânzare.</p>}
    </section>
  </>;
}
