import type { CSSProperties } from 'react';
type IconName = 'arrow' | 'chevron' | 'search' | 'car' | 'chart' | 'info' | 'refresh' | 'check' | 'close' | 'calendar' | 'sliders' | 'external' | 'trend';
const paths: Record<IconName, React.ReactNode> = {
  arrow: <><path d="M5 12h14m-5-5 5 5-5 5" /></>,
  chevron: <path d="m8 10 4 4 4-4" />,
  search: <><circle cx="10.5" cy="10.5" r="6.5" /><path d="m16 16 4.5 4.5" /></>,
  car: <><path d="m4 10 2-5h12l2 5M3 10h18v8H3zm3 8v2m12-2v2M7 14h.01M17 14h.01" /></>,
  chart: <><path d="M4 4v16h17M8 14l4-5 4 3 5-7" /><circle cx="8" cy="14" r=".5" /><circle cx="12" cy="9" r=".5" /></>,
  trend: <path d="m3 17 6-6 4 4 8-9m-6 0h6v6" />,
  info: <><circle cx="12" cy="12" r="9" /><path d="M12 11v6m0-10v.1" /></>,
  refresh: <><path d="M20 10a8 8 0 1 0-1 8M20 4v6h-6" /></>,
  check: <path d="m5 12 4 4L19 6" />,
  close: <path d="m6 6 12 12M6 18 18 6" />,
  calendar: <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M7 3v4m10-4v4M3 11h18" /></>,
  sliders: <><path d="M4 7h7m5 0h4M4 17h3m5 0h8" /><circle cx="13" cy="7" r="2" /><circle cx="9" cy="17" r="2" /></>,
  external: <><path d="M14 4h6v6m0-6-9 9M9 4H4v16h16v-5" /></>,
};
export function Icon({ name, size = 20, className = '', style }: { name: IconName; size?: number; className?: string; style?: CSSProperties }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={className} style={style}>{paths[name]}</svg>;
}
