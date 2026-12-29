import type { BrandLogo } from '../brandLogos';
import { date, euro, label, number, percent } from '../format';
import type { Listing } from '../types';
import { BrandMark } from './BrandMark';
import { Icon } from './Icon';
import { Sparkline } from './Sparkline';

/** Un anunț din listă: mașina, evoluția prețului ei și prețul actual. */
export function ListingRow({ item, logos, onOpen }: { item: Listing; logos: Map<string, BrandLogo> | null; onOpen: () => void }) {
  const title = item.title || [item.make, item.model_family].filter(Boolean).join(' ') || 'Anunț auto';
  const history = item.history ?? [];
  const first = history[0]?.price_eur ?? item.price_eur;
  const difference = item.price_eur - first;
  // Prețurile în lei sunt convertite, deci diferențele sub 0,1% nu sunt schimbări reale.
  const change = Math.abs(difference) < first * 0.001 ? 0 : difference;
  const specs = [item.year, item.mileage_km != null && `${number(item.mileage_km)} km`, item.fuel && label(item.fuel), item.power_hp != null && `${number(item.power_hp)} CP`, item.region].filter(Boolean);
  return <li className="listing-row">
    <BrandMark make={item.make ?? ''} logos={logos} size={40} />
    <div className="listing-car"><strong>{title}</strong><span>{specs.join(' · ')}</span><small>{label(item.source)} · văzut pe {date(item.scraped_at, true)}</small></div>
    <div className="listing-trend">{history.length > 1 ? <>
      <Sparkline points={history.map(point => ({ date: point.date, median_price_eur: point.price_eur, listing_count: 1 }))} width={110} height={34} trend={change} />
      <small className={change < 0 ? 'down' : change > 0 ? 'up' : undefined}>{change ? `${change < 0 ? '▼' : '▲'} ${euro(Math.abs(change))} (${percent(change / first * 100)})` : 'Preț neschimbat'}</small>
    </> : <small>Un singur preț colectat</small>}</div>
    <strong className="listing-price">{euro(item.price_eur)}</strong>
    <button className="button button-small button-secondary" onClick={onOpen} aria-label={`Detalii: ${title}, ${euro(item.price_eur)}`}>Detalii<Icon name="arrow" size={14} /></button>
  </li>;
}
