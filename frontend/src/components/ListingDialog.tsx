import { useEffect, useRef, useState } from 'react';
import { api, errorMessage, isAborted } from '../api';
import { date, euro, label, number } from '../format';
import type { Listing, ListingDetail } from '../types';
import { Icon } from './Icon';
import { PriceChart } from './PriceChart';

/** Platforma și ID-ul ajung; restul, dacă e cunoscut, se vede până se încarcă detaliile. */
export type ListingRef = Pick<Listing, 'source' | 'listing_id'> & Partial<Listing>;

export function ListingDialog({ listing, onClose }: { listing: ListingRef; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [detail, setDetail] = useState<ListingDetail | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.showModal();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.body.style.overflow = overflow; previous?.focus(); };
  }, []);
  useEffect(() => {
    const controller = new AbortController(); let current = true;
    setDetail(null); setFailure(null);
    api.listing(listing.source, listing.listing_id, controller.signal).then(data => { if (current) setDetail(data); }).catch(error => { if (current && !isAborted(error)) setFailure(errorMessage(error)); });
    return () => { current = false; controller.abort(); };
  }, [listing.source, listing.listing_id, attempt]);
  const car: ListingRef = detail?.listing ?? listing;
  return <dialog ref={dialog} className="listing-dialog" aria-labelledby="listing-title" onCancel={event => { event.preventDefault(); onClose(); }} onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
    <div className="dialog-content"><div className="dialog-heading"><div><p className="eyebrow">DETALII ȘI ISTORIC</p><h2 id="listing-title">{car.title || [car.make, car.model_family].filter(Boolean).join(' ') || 'Anunț auto'}</h2><p>{label(car.source)} <span aria-hidden="true">·</span> ID {car.listing_id}</p></div><button className="icon-button" onClick={onClose} aria-label="Închide detaliile"><Icon name="close" /></button></div>
      {car.price_eur !== undefined && <><div className="dialog-price"><div><span>Ultimul preț cerut</span><strong>{euro(car.price_eur)}</strong></div><div className="dialog-link"><p>Observat la {date(car.scraped_at)}</p>{car.url && <a className="button button-primary" href={car.url} target="_blank" rel="noopener noreferrer">Vezi anunțul pe {label(car.source)}<Icon name="external" size={16} /></a>}</div></div>
      <dl className="listing-specs">{[
        ['An fabricație', car.year != null ? String(car.year) : 'Nespecificat'],
        ['Kilometraj', car.mileage_km != null ? `${number(car.mileage_km)} km` : 'Nespecificat'],
        ['Combustibil', label(car.fuel)], ['Județ', label(car.region)], ['Vânzător', label(car.seller_type)],
        ['Cilindree', car.engine_cc != null ? `${number(car.engine_cc)} cm³` : 'Nespecificată'],
        ['Putere', car.power_hp != null ? `${number(car.power_hp)} CP` : 'Nespecificată'], ['TVA deductibil', label(car.vat)],
      ].map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
      <div className="section-heading"><div><h3>Evoluția prețului</h3></div></div></>}
      {!detail && !failure && <div className="loading-state" role="status"><span className="spinner" />{car.price_eur === undefined ? 'Se încarcă anunțul…' : 'Se încarcă istoricul…'}</div>}
      {failure && <div role="alert" className="inline-error"><p>{failure}</p><button className="button button-secondary button-small" onClick={() => setAttempt(value => value + 1)}><Icon name="refresh" size={16} />Reîncearcă</button></div>}
      {detail && <><PriceChart history points={detail.history.map(point => ({ date: point.date, median_price_eur: point.price_eur, listing_count: 1 }))} /><p className="policy-note">Prețurile în lei sunt convertite la {detail.policy.ron_per_eur.toLocaleString('ro-RO')} RON/EUR.</p></>}
    </div>
  </dialog>;
}
