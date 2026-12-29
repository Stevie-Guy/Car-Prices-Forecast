import { useCallback, useEffect, useRef, useState } from 'react';
import { api, errorMessage, isAborted } from '../api';
import { date } from '../format';
import type { Listing, ModelTrend } from '../types';
import { useBrandLogos } from './BrandMark';
import { Icon } from './Icon';
import { ListingSearch } from './ListingSearch';
import { PricePreview } from './PricePreview';
import { TrendCard } from './TrendCard';

const FEATURED_COUNT = 4;

export function Dashboard({ onExplore, onCalculate, onTrends, onListing }: {
  onExplore: (make: string, model: string) => void; onCalculate: () => void; onTrends: () => void; onListing: (listing: Listing) => void;
}) {
  const [items, setItems] = useState<ModelTrend[] | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  const logos = useBrandLogos();
  const load = useCallback(() => {
    controller.current?.abort();
    const current = new AbortController(); controller.current = current;
    setItems(null); setFailure(null);
    api.featured(FEATURED_COUNT, current.signal)
      .then(result => { if (!current.signal.aborted) setItems(result.items); })
      .catch(error => { if (!isAborted(error)) setFailure(errorMessage(error)); });
  }, []);
  const latest = items?.map(item => item.series[item.series.length - 1].date).sort().pop();
  useEffect(() => { load(); return () => controller.current?.abort(); }, [load]);
  return <div className="dashboard-layout">
      <ListingSearch onFound={onListing} />
      <section className="panel featured-panel" aria-labelledby="featured-title">
        <div className="section-heading"><div><h1 id="featured-title">Analiza prețurilor</h1><p>Prețul median cerut{latest ? ` pe ${date(latest, true)}` : ''} și evoluția lui între colectări. Apasă pe un model pentru detalii.</p></div>
          <div className="featured-actions"><button className="button button-small button-secondary" onClick={load} disabled={!items && !failure}><Icon name="refresh" size={15} />Alte modele</button>
          <button className="button button-small button-primary" onClick={onTrends}>Explorează evoluția prețurilor<Icon name="arrow" size={15} /></button></div></div>
        {failure ? <div className="error-state" role="alert"><Icon name="info" size={26} /><p>{failure}</p><button className="button button-small button-secondary" onClick={load}>Reîncearcă</button></div>
          : <div className="featured-grid" aria-busy={!items}>{items ? items.map(item => <TrendCard key={`${item.make}:${item.model_family}`} item={item} logos={logos} latest={latest} onOpen={() => onExplore(item.make, item.model_family)} />)
            : Array.from({ length: FEATURED_COUNT }, (_, index) => <div key={index} className="featured-card skeleton" />)}</div>}
      </section>
      <section className="panel cta-panel" aria-labelledby="cta-title">
        <span className="cta-icon"><Icon name="car" size={30} /></span>
        <h2 id="cta-title">Vezi prețul unei mașini</h2>
        <p>Introdu marca, modelul, anul, kilometrajul și motorizarea. Îți arătăm prețul estimat și cum se compară cu anunțurile similare.</p>
        <PricePreview />
        <button className="button button-primary" onClick={onCalculate}>Introdu datele mașinii<Icon name="arrow" size={18} /></button>
      </section>
    </div>;
}
