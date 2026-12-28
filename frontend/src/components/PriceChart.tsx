import { useEffect, useId, useRef, useState } from 'react';
import type { PointerEvent } from 'react';
import { date, euro, number, signedPercent } from '../format';
import type { DailyPoint } from '../types';
import { Icon } from './Icon';

/** Trepte rotunde (0,5%, 1%, 2%…) care cuprind toate valorile și linia de 0%. */
function percentTicks(values: number[]) {
  const min = Math.min(0, ...values), max = Math.max(0, ...values);
  const step = [0.5, 1, 2, 5, 10, 20, 50].find(size => (max - min) / size <= 4) ?? 100;
  const first = Math.floor(min / step), last = Math.max(Math.ceil(max / step), first + 2);
  return Array.from({ length: last - first + 1 }, (_, index) => (first + index) * step);
}

/** Cu `adjusted`, graficul arată schimbarea în procente față de o zi aleasă, nu prețuri. */
export function PriceChart({ points, history = false, adjusted = false, trend, since: baseDate }: { points: DailyPoint[]; history?: boolean; adjusted?: boolean; /** Semnul evoluției; implicit, ultimul punct față de primul. */ trend?: number; /** Ziua față de care se calculează procentele; implicit, prima. */ since?: string }) {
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
  const basePoint = validPoints.find(point => point.date === baseDate) ?? validPoints[0];
  const base = basePoint.median_price_eur;
  const values = validPoints.map(point => adjusted ? (point.median_price_eur / base - 1) * 100 : point.median_price_eur);
  const show = (value: number) => adjusted ? signedPercent(Math.abs(value) < 0.05 ? 0 : value) : euro(value);
  const since = date(basePoint.date, true);
  const min = Math.min(...values), max = Math.max(...values);
  const padding = Math.max((max - min) * 0.3, max * 0.06, 1);
  const ticks = adjusted ? percentTicks(values) : [0, 1, 2, 3].map(index => Math.max(0, min - padding) + (max + padding - Math.max(0, min - padding)) * index / 3);
  const low = ticks[0], high = ticks[ticks.length - 1];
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
  const selected = active !== null ? validPoints[active] ?? null : null;
  const direction = trend ?? values[values.length - 1] - values[0];
  const color = direction > 0 ? '#2f7d5b' : direction < 0 ? '#b64238' : '#5f7188';
  const line = validPoints.map((_, index) => `${index ? 'L' : 'M'}${x(index).toFixed(1)} ${y(values[index]).toFixed(1)}`).join(' ');
  function hover(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const position = (event.clientX - box.left) * (width / (box.width || width));
    let nearest = 0;
    for (let index = 1; index < validPoints.length; index++) if (Math.abs(x(index) - position) < Math.abs(x(nearest) - position)) nearest = index;
    setActive(nearest);
  }
  const tipWidth = 132, tipHeight = history ? 44 : 58;
  const tipX = active === null ? 0 : Math.max(0, Math.min(width - tipWidth, x(active) - tipWidth / 2));
  const pointY = selected && active !== null ? y(values[active]) : 0;
  const tipY = pointY - tipHeight - 14 < 0 ? pointY + 14 : pointY - tipHeight - 14;
  return <figure className="price-chart">
    <div className="chart-topline"><span className="chart-legend"><span className="legend-dot" style={{ background: color }} />{history ? 'Preț observat' : adjusted ? `Schimbarea prețului față de ${since}` : 'Preț median cerut'}{!adjusted && ' · EUR'}</span><span className="sr-only" role="status">{selected ? <><strong>{date(selected.date, true)} · {show(values[active!])}</strong>{!history && ` · ${number(selected.listing_count)} ${selected.listing_count === 1 ? 'anunț' : 'anunțuri'}`}</> : `${number(validPoints.length)} ${validPoints.length === 1 ? 'zi de colectare' : 'zile de colectare'}`}</span></div>
    <div ref={root} className="chart-canvas"><svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} role="group" onPointerMove={hover} onPointerDown={hover} onPointerLeave={() => setActive(null)} aria-labelledby={`${id}-title ${id}-desc`}>
      <title id={`${id}-title`}>{history ? 'Istoricul prețului cerut în EUR' : adjusted ? 'Schimbarea în procente a prețului cerut pentru același fel de mașină' : 'Mediana prețului cerut, pe zilele reale de colectare'}</title>
      <desc id={`${id}-desc`}>{adjusted ? 'Fiecare punct este o zi de colectare, cu schimbarea față de ziua aleasă, pentru același fel de mașină.' : 'Fiecare punct este o observație reală.'} Folosește Tab pentru detalii sau deschide tabelul de sub grafic. Linia unește observațiile consecutive; zilele lipsă nu sunt estimate.</desc>
      <defs><linearGradient id={`${id}-fill`} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={color} stopOpacity=".28" /><stop offset="1" stopColor={color} stopOpacity="0" /></linearGradient></defs>
      <rect width={width} height={height} fill="transparent" />
      {ticks.map(value => <g key={value}><line x1={left} x2={width - right} y1={y(value)} y2={y(value)} stroke={adjusted && value === 0 ? '#9aa5b1' : '#e6e9ed'} strokeDasharray={adjusted && value === 0 ? undefined : '3 5'} /><text x={left - 12} y={y(value) + 4} textAnchor="end" className="axis-label">{adjusted ? signedPercent(value) : number(value)}</text></g>)}
      {xTicks.map(index => <text key={index} x={x(index)} y={height - 14} textAnchor="middle" className="axis-label">{date(validPoints[index].date, true)}</text>)}
      {active !== null && validPoints[active] && <line x1={x(active)} x2={x(active)} y1={top} y2={height - bottom} stroke="#a5afbf" strokeDasharray="3 4" />}
      {validPoints.length > 1 && <><path className="chart-area" d={`${line} L${x(validPoints.length - 1).toFixed(1)} ${height - bottom} L${x(0).toFixed(1)} ${height - bottom} Z`} fill={`url(#${id}-fill)`} />
        <path className="chart-line" d={line} fill="none" stroke={color} strokeWidth={2.8} strokeLinecap="round" strokeLinejoin="round" /></>}
      {validPoints.map((point, index) => <g key={`${point.date}-${index}`} role="img" tabIndex={0} className="chart-point" aria-label={`${date(point.date)}: ${show(values[index])}${history ? '' : `, ${number(point.listing_count)} ${point.listing_count === 1 ? 'anunț' : 'anunțuri'}`}`} onFocus={() => setActive(index)} onBlur={() => setActive(null)}>
        <circle cx={x(index)} cy={y(values[index])} r={16} fill="transparent" /><circle cx={x(index)} cy={y(values[index])} r={active === index ? 7 : 5} fill={color} stroke="white" strokeWidth={2.5} />
      </g>)}
      {selected && <g className="chart-tip" transform={`translate(${tipX.toFixed(1)} ${tipY.toFixed(1)})`} aria-hidden="true">
        <rect width={tipWidth} height={tipHeight} rx="8" />
        <text x={tipWidth / 2} y="17" className="tip-date">{date(selected.date, true)}</text>
        <text x={tipWidth / 2} y="35" className="tip-price">{show(values[active!])}</text>
        {!history && <text x={tipWidth / 2} y="50" className="tip-date">{number(selected.listing_count)} {selected.listing_count === 1 ? 'anunț' : 'anunțuri'}</text>}
      </g>}
    </svg></div>
    {validPoints.length === 1 && <figcaption>O singură zi cu date, deci încă nu există o evoluție.</figcaption>}
    <details className="chart-table-details"><summary>Vezi valorile în tabel <Icon name="chevron" size={16} /></summary><div className="table-scroll"><table className="data-table compact-table"><caption className="sr-only">Valorile reprezentate în grafic</caption><thead><tr><th scope="col">Ziua colectării</th><th scope="col">{history ? 'Preț cerut' : adjusted ? `Schimbare față de ${since}` : 'Preț median cerut'}</th>{!history && <th scope="col">Anunțuri</th>}</tr></thead><tbody>{validPoints.map((point, index) => <tr key={`${point.date}-${index}`}><td>{date(point.date)}</td><td>{show(values[index])}</td>{!history && <td>{number(point.listing_count)}</td>}</tr>)}</tbody></table></div></details>
  </figure>;
}
