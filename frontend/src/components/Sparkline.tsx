import { useId } from 'react';
import type { DailyPoint } from '../types';

/** Graficul mic din cardurile dashboard-ului: doar forma evoluției, fără axe. */
export function Sparkline({ points, width = 150, height = 56, trend }: { points: DailyPoint[]; /** Semnul evoluției; 0 = fără schimbare clară. */ trend?: number; width?: number; height?: number }) {
  const gradient = useId();
  const values = points.map(point => point.median_price_eur).filter(Number.isFinite);
  if (values.length < 2) return <svg width={width} height={height} aria-hidden="true" />;
  const min = Math.min(...values), max = Math.max(...values);
  const span = max - min || 1, pad = 6;
  const coords = values.map((value, index) => [
    pad + (index / (values.length - 1)) * (width - 2 * pad),
    max === min ? height / 2 : pad + (1 - (value - min) / span) * (height - 2 * pad),
  ]);
  const line = coords.map(([x, y], index) => `${index ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`).join(' ');
  const direction = trend ?? values[values.length - 1] - values[0];
  const color = trend === 0 ? '#7b8794' : direction >= 0 ? '#2f7d5b' : '#b64238';
  const [lastX, lastY] = coords[coords.length - 1];
  return <svg className="sparkline" width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
    <defs><linearGradient id={gradient} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={color} stopOpacity=".22" /><stop offset="1" stopColor={color} stopOpacity="0" /></linearGradient></defs>
    <path d={`${line} L${lastX.toFixed(1)} ${height} L${pad} ${height} Z`} fill={`url(#${gradient})`} />
    <path d={line} fill="none" stroke={color} strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    <circle cx={lastX} cy={lastY} r="3.4" fill={color} stroke="#fff" strokeWidth="1.5" />
  </svg>;
}
