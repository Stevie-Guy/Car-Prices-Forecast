import { useEffect, useId, useRef, useState } from 'react';
import type { PointerEvent } from 'react';
import { euro, number } from '../format';
import type { YearPoint } from '../types';
import { Icon } from './Icon';

const COLOR = '#467cb2', RANGE = '#c9dbed';
const listings = (count: number) => `${number(count)} ${count === 1 ? 'anunț' : 'anunțuri'}`;

/** Prețul median pe an de fabricație, cu intervalul care cuprinde 80% dintre anunțuri. */
export function YearChart({ points }: { points: YearPoint[] }) {
  const root = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  const [active, setActive] = useState<number | null>(null);
  const id = useId();
  useEffect(() => {
    const element = root.current;
    if (!element || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(entries => setWidth(Math.max(260, Math.floor(entries[0].contentRect.width))));
    observer.observe(element); return () => observer.disconnect();
  }, []);
  useEffect(() => { setActive(null); }, [points]);
  const height = 280, left = width < 400 ? 54 : 66, right = 16, top = 16, bottom = 36;
  const first = points[0].year, last = points[points.length - 1].year;
  const slot = (width - left - right) / (last - first + 1);
  const max = Math.max(...points.map(point => point.high_eur));
  const step = [500, 1000, 2000, 5000, 10000, 20000, 50000].find(size => max / size <= 5) ?? 100000;
  const ticks = Array.from({ length: Math.ceil(max / step) + 1 }, (_, index) => index * step);
  const x = (year: number) => left + (year - first + 0.5) * slot;
  const y = (price: number) => top + (1 - price / ticks[ticks.length - 1]) * (height - top - bottom);
  const every = Math.ceil(40 / slot);
  const labels = Array.from({ length: last - first + 1 }, (_, index) => first + index).filter(year => (last - year) % every === 0);
  const line = points.map((point, index) => `${index && points[index - 1].year === point.year - 1 ? 'L' : 'M'}${x(point.year).toFixed(1)} ${y(point.median_price_eur).toFixed(1)}`).join(' ');
  const bar = Math.max(4, Math.min(18, slot * 0.6));
  const selected = active === null ? null : points[active] ?? null;
  function hover(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const position = (event.clientX - box.left) * (width / (box.width || width));
    let nearest = 0;
    points.forEach((point, index) => { if (Math.abs(x(point.year) - position) < Math.abs(x(points[nearest].year) - position)) nearest = index; });
    setActive(nearest);
  }
  const tipWidth = 158, tipHeight = 74;
  // În stânga barei: acolo prețurile sunt mai mici și locul e liber. Trece în dreapta când nu încape.
  const before = selected ? x(selected.year) - bar / 2 - 10 - tipWidth : 0;
  const tipX = selected && before < left ? Math.min(width - tipWidth, x(selected.year) + bar / 2 + 10) : before;
  return <figure className="price-chart year-chart">
    <div className="chart-topline"><span className="chart-legend"><span className="legend-dot" style={{ background: COLOR }} />Preț median cerut · EUR</span><span className="chart-legend"><span className="legend-range" style={{ background: RANGE }} />80% dintre prețuri</span></div>
    <div ref={root} className="chart-canvas"><svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} role="group" onPointerMove={hover} onPointerDown={hover} onPointerLeave={() => setActive(null)} aria-labelledby={`${id}-title`}>
      <title id={`${id}-title`}>Preț median pe ani</title>
      <rect width={width} height={height} fill="transparent" />
      {ticks.map(value => <g key={value}><line x1={left} x2={width - right} y1={y(value)} y2={y(value)} stroke="#e6e9ed" strokeDasharray={value ? '3 5' : undefined} /><text x={left - 10} y={y(value) + 4} textAnchor="end" className="axis-label">{number(value)}</text></g>)}
      {labels.map(year => <text key={year} x={x(year)} y={height - 12} textAnchor="middle" className="axis-label">{year}</text>)}
      {points.map((point, index) => <rect key={point.year} x={x(point.year) - bar / 2} width={bar} y={y(point.high_eur)} height={Math.max(1, y(point.low_eur) - y(point.high_eur))} rx={Math.min(4, bar / 2)} fill={active === index ? '#a9c6e2' : RANGE} />)}
      <path className="chart-line" d={line} fill="none" stroke={COLOR} strokeWidth={2} strokeLinejoin="round" />
      {points.map((point, index) => <g key={point.year} role="img" tabIndex={0} className="chart-point" aria-label={`${point.year}: ${euro(point.median_price_eur)}, majoritatea între ${number(point.low_eur)} și ${euro(point.high_eur)}, ${listings(point.listing_count)}`} onFocus={() => setActive(index)} onBlur={() => setActive(null)}>
        <circle cx={x(point.year)} cy={y(point.median_price_eur)} r={active === index ? 6 : 4} fill={COLOR} stroke="white" strokeWidth={2} />
      </g>)}
      {selected && <g className="chart-tip" transform={`translate(${tipX.toFixed(1)} ${top})`} aria-hidden="true">
        <rect width={tipWidth} height={tipHeight} rx="8" />
        <text x={tipWidth / 2} y="17" className="tip-date">{selected.year} · {listings(selected.listing_count)}</text>
        <text x={tipWidth / 2} y="37" className="tip-price">{euro(selected.median_price_eur)}</text>
        <text x={tipWidth / 2} y="60" className="tip-date">{number(selected.low_eur)} – {euro(selected.high_eur)}</text>
      </g>}
    </svg></div>
    <details className="chart-table-details"><summary>Vezi valorile în tabel <Icon name="chevron" size={16} /></summary><div className="table-scroll"><table className="data-table compact-table"><caption className="sr-only">Prețul pe an de fabricație</caption><thead><tr><th scope="col">An</th><th scope="col">Preț median cerut</th><th scope="col">80% dintre prețuri</th><th scope="col">Anunțuri</th></tr></thead><tbody>{points.map(point => <tr key={point.year}><td>{point.year}</td><td>{euro(point.median_price_eur)}</td><td>{number(point.low_eur)} – {euro(point.high_eur)}</td><td>{number(point.listing_count)}</td></tr>)}</tbody></table></div></details>
  </figure>;
}
