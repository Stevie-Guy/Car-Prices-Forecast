import { useEffect, useId, useRef, useState } from 'react';
import { date, euro, number } from '../format';
import type { DailyPoint } from '../types';
import { Icon } from './Icon';

export function PriceChart({ points, history = false }: { points: DailyPoint[]; history?: boolean }) {
  const root = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  const [active, setActive] = useState<number | null>(null);
  const id = useId();
  useEffect(() => {
    const element = root.current;
    if (!element || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(entries => setWidth(Math.max(260, Math.floor(entries[0].contentRect.width))));
    observer.observe(element); return () => observer.disconnect();
  }, [points.length > 0]);
  useEffect(() => { setActive(null); }, [points]);
  const validPoints = points.filter(point => Number.isFinite(point.median_price_eur) && Number.isFinite(new Date(point.date).getTime())).sort((a, b) => a.date.localeCompare(b.date));
  if (!validPoints.length) return <div className="chart-empty"><Icon name="chart" size={30} /><h3>Nicio observație pentru această selecție</h3><p>Încearcă filtre mai largi. Graficul apare doar când există prețuri valide colectate.</p></div>;
  const values = validPoints.map(point => point.median_price_eur);
  const min = Math.min(...values), max = Math.max(...values);
  const padding = Math.max((max - min) * 0.3, max * 0.06, 1);
  const low = Math.max(0, min - padding), high = max + padding;
  const height = 256, left = width < 400 ? 64 : 76, right = 25, top = 24, bottom = 44;
  const times = validPoints.map(point => new Date(point.date).getTime());
  const start = times[0], end = times[times.length - 1];
  const x = (index: number) => start === end ? left + (width - left - right) / 2 : left + ((times[index] - start) / (end - start)) * (width - left - right);
  const y = (price: number) => top + (1 - (price - low) / (high - low)) * (height - top - bottom);
  // Real dates can cluster closely. Keep only tick labels that fit; never add synthetic dates.
  const xTicks: number[] = [];
  for (let index = 0; index < validPoints.length; index++) {
    if (index === 0 || index === validPoints.length - 1 || (x(index) - x(xTicks[xTicks.length - 1]) >= 68 && x(validPoints.length - 1) - x(index) >= 68)) xTicks.push(index);
  }
  const selected = active !== null ? validPoints[active] : null;
  return <figure className="price-chart">
    <div className="chart-topline"><span className="chart-legend"><span className="legend-dot" />{history ? 'Preț observat' : 'Preț median cerut'} · EUR</span><span className="chart-observation" role="status">{selected ? <><strong>{date(selected.date, true)} · {euro(selected.median_price_eur)}</strong>{!history && ` · ${number(selected.listing_count)} ${selected.listing_count === 1 ? 'anunț' : 'anunțuri'}`}</> : `${number(validPoints.length)} ${validPoints.length === 1 ? 'zi de colectare' : 'zile de colectare'}`}</span></div>
    <div ref={root} className="chart-canvas"><svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} role="group" aria-labelledby={`${id}-title ${id}-desc`}>
      <title id={`${id}-title`}>{history ? 'Istoricul prețului cerut în EUR' : 'Mediana prețului cerut, pe zilele reale de colectare'}</title>
      <desc id={`${id}-desc`}>Fiecare punct este o observație reală. Folosește Tab pentru detalii sau deschide tabelul de sub grafic. Nu sunt interpolate zile lipsă.</desc>
      {[0, 1, 2, 3].map(index => {
        const value = low + (high - low) * index / 3;
        return <g key={index}><line x1={left} x2={width - right} y1={y(value)} y2={y(value)} stroke="#e6e9ed" strokeDasharray="3 5" /><text x={left - 12} y={y(value) + 4} textAnchor="end" className="axis-label">{number(value)}</text></g>;
      })}
      {xTicks.map(index => <text key={index} x={x(index)} y={height - 14} textAnchor="middle" className="axis-label">{date(validPoints[index].date, true)}</text>)}
      {active !== null && validPoints[active] && <line x1={x(active)} x2={x(active)} y1={top} y2={height - bottom} stroke="#a5afbf" strokeDasharray="3 4" />}
      {validPoints.map((point, index) => <g key={`${point.date}-${index}`} role="img" tabIndex={0} className="chart-point" aria-label={`${date(point.date)}: ${euro(point.median_price_eur)}${history ? '' : `, ${number(point.listing_count)} ${point.listing_count === 1 ? 'anunț' : 'anunțuri'}`}`} onFocus={() => setActive(index)} onBlur={() => setActive(null)} onMouseEnter={() => setActive(index)} onMouseLeave={() => setActive(null)}>
        <title>{date(point.date)} · {euro(point.median_price_eur)}{!history && ` · ${number(point.listing_count)} ${point.listing_count === 1 ? 'anunț' : 'anunțuri'}`}</title>
        <circle cx={x(index)} cy={y(point.median_price_eur)} r={16} fill="transparent" /><circle cx={x(index)} cy={y(point.median_price_eur)} r={active === index ? 7 : 5} fill="#b64238" stroke="white" strokeWidth={2.5} />
      </g>)}
    </svg></div>
    <figcaption>{validPoints.length === 1 ? 'O singură zi cu date. Nu se poate descrie o evoluție în timp.' : 'Punctele indică doar zilele observate. Nu completăm perioadele fără date.'} {!history && 'Selecția de anunțuri poate fi diferită de la o colectare la alta.'}</figcaption>
    <details className="chart-table-details"><summary>Vezi valorile în tabel <Icon name="chevron" size={16} /></summary><div className="table-scroll"><table className="data-table compact-table"><caption className="sr-only">Valorile reale reprezentate în grafic</caption><thead><tr><th scope="col">Ziua colectării</th><th scope="col">{history ? 'Preț cerut' : 'Preț median cerut'}</th>{!history && <th scope="col">Anunțuri</th>}</tr></thead><tbody>{validPoints.map((point, index) => <tr key={`${point.date}-${index}`}><td>{date(point.date)}</td><td>{euro(point.median_price_eur)}</td>{!history && <td>{number(point.listing_count)}</td>}</tr>)}</tbody></table></div></details>
  </figure>;
}
