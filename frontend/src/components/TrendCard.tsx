import type { BrandLogo } from '../brandLogos';
import { date, euro, number, percent } from '../format';
import type { ModelTrend } from '../types';
import { BrandMark } from './BrandMark';
import { CarPhoto } from './CarPhoto';
import { Sparkline } from './Sparkline';

const SCALES = [5000, 10000, 15000, 20000, 30000, 40000, 50000, 75000, 100000, 150000];
/** Zona prețurilor obișnuite pe o scară de la 0 la o sumă rotundă, aleasă pentru fiecare model; linia e mediana. */
function PriceRange({ low, high, median }: { low: number; high: number; median: number }) {
  const max = SCALES.find(value => value >= high * 1.1) ?? Math.ceil(high * 1.1 / 50000) * 50000;
  const at = (value: number) => `${value / max * 100}%`;
  return <span className="range-scale" aria-hidden="true"><small>0</small>
    <span className="range-track"><span className="range-band" style={{ left: at(low), width: at(high - low) }} /><span className="range-median" style={{ left: at(median) }} title={`Preț median: ${euro(median)}`} /></span>
    <small>{euro(max)}</small></span>;
}

/** Un model cu prețul median actual, evoluția lui și zona prețurilor obișnuite; restul datelor sunt în pagina modelului. */
export function TrendCard({ item, logos, latest, onOpen }: { item: ModelTrend; /** Ultima colectare; data apare doar pe modelele fără anunțuri atunci. */ latest?: string; logos: Map<string, BrandLogo> | null; onOpen: () => void }) {
  const adjusted = item.adjusted_series, same = item.same_cars;
  const last = item.series[item.series.length - 1];
  const delta = item.change_pct === null || !item.clear ? 0 : item.change_pct;
  return <button className="featured-card" onClick={onOpen} aria-label={`${item.make} ${item.model_family}: vezi prețurile`}>
    <CarPhoto make={item.make} model={item.model_family} />
    <span className="featured-main">
      <span className="featured-info">
        <span className="featured-make"><BrandMark make={item.make} logos={logos} size={20} />{item.make}</span>
        <strong className="featured-model">{item.model_family}</strong>
        <span className="featured-price">{euro(last.median_price_eur)}</span>
        <span className="featured-meta">preț median{latest && last.date < latest.slice(0, 10) ? `, ${date(last.date, true)}` : ''}</span>
      </span>
      <span className="featured-chart">
        {adjusted && <Sparkline points={adjusted} trend={delta} />}
        {item.change_pct !== null && <span className={`delta ${delta > 0 ? 'up' : delta < 0 ? 'down' : 'flat'}`}>{delta > 0 ? '▲ ' : delta < 0 ? '▼ ' : ''}{item.clear ? percent(delta) : 'stabil'}</span>}
      </span>
    </span>
    {!adjusted && <span className="featured-change">Prea puține anunțuri ca să măsurăm evoluția.</span>}
    {!!same?.count && <span className="featured-moves" title="Mașinile aflate la vânzare și în prima, și în ultima zi comparată">
      <span className="down"><strong>{number(same.cheaper)}</strong> ieftinite</span>
      <span className="up"><strong>{number(same.dearer)}</strong> scumpite</span>
      <span><strong>{number(same.count - same.cheaper - same.dearer)}</strong> același preț</span>
    </span>}
    <span className="featured-stats"><small>Majoritatea prețurilor sunt între</small>{number(item.typical_low_eur)} – {euro(item.typical_high_eur)}
        <PriceRange low={item.typical_low_eur} high={item.typical_high_eur} median={last.median_price_eur} />
    </span>
    {adjusted && !item.reliable && <span className="featured-warning">Puține anunțuri: variația e orientativă.</span>}
  </button>;
}
