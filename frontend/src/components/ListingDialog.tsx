import { useEffect, useRef, useState } from 'react';
import { api, errorMessage, isAborted } from '../api';
import { date, euro, label, number } from '../format';
import type { Listing, ListingDetail } from '../types';
import { Icon } from './Icon';
import { PriceChart } from './PriceChart';

export function ListingDialog({ listing, onClose }: { listing: Listing; onClose: () => void }) {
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
  const car = detail?.listing ?? listing;
  return <dialog ref={dialog} className="listing-dialog" aria-labelledby="listing-title" onCancel={event => { event.preventDefault(); onClose(); }} onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
    <div className="dialog-content"><div className="dialog-heading"><div><p className="eyebrow">DETALII ȘI ISTORIC</p><h2 id="listing-title">{car.title || [car.make, car.model_family].filter(Boolean).join(' ') || 'Anunț auto'}</h2><p>{label(car.source)} <span aria-hidden="true">·</span> ID {car.listing_id}</p></div><button className="icon-button" onClick={onClose} aria-label="Închide detaliile"><Icon name="close" /></button></div>
      <div className="dialog-price"><div><span>Ultimul preț cerut valid</span><strong>{euro(car.price_eur)}</strong></div><p>Observat la {date(car.scraped_at)}<br />Nu indică disponibilitatea actuală a anunțului.</p></div>
      <dl className="listing-specs">{[
        ['An fabricație', car.year != null ? String(car.year) : 'Nespecificat'],
        ['Kilometraj', car.mileage_km != null ? `${number(car.mileage_km)} km` : 'Nespecificat'],
        ['Combustibil', label(car.fuel)], ['Județ', label(car.region)], ['Vânzător', label(car.seller_type)],
        ['Cilindree', car.engine_cc != null ? `${number(car.engine_cc)} cm³` : 'Nespecificată'],
        ['Putere', car.power_hp != null ? `${number(car.power_hp)} CP` : 'Nespecificată'], ['TVA deductibil', label(car.vat)],
      ].map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
      <div className="section-heading"><div><h3>Prețul acestui anunț</h3><p>Cel mult o observație validă pe zi, cea mai recentă.</p></div></div>
      {!detail && !failure && <div className="loading-state" role="status"><span className="spinner" />Se încarcă istoricul…</div>}
      {failure && <div role="alert" className="inline-error"><p>{failure}</p><button className="button button-secondary button-small" onClick={() => setAttempt(value => value + 1)}><Icon name="refresh" size={16} />Reîncearcă</button></div>}
      {detail && <><PriceChart history points={detail.history.map(point => ({ date: point.date, median_price_eur: point.price_eur, listing_count: 1 }))} /><p className="policy-note">{detail.policy.population} Conversie fixă: {detail.policy.ron_per_eur.toLocaleString('ro-RO')} RON/EUR. Prețuri valide: {euro(detail.policy.min_price_eur)} – {euro(detail.policy.max_price_eur)}.</p></>}
    </div>
  </dialog>;
}
