import { useEffect, useState } from 'react';
import type { BrandLogo } from '../brandLogos';
import { normalize } from '../form';

// Logo-urile (~59 KB comprimat) se încarcă separat, o singură dată, la prima folosire.
let cache: Map<string, BrandLogo> | null = null;
let pending: Promise<Map<string, BrandLogo>> | null = null;
function loadLogos() {
  pending ??= import('../brandLogos').then(module => {
    cache = new Map(Object.entries(module.BRAND_LOGOS).map(([make, logo]) => [normalize(make), logo]));
    return cache;
  });
  return pending;
}
export function useBrandLogos() {
  const [logos, setLogos] = useState(cache);
  useEffect(() => { if (!logos) void loadLogos().then(setLogos); }, [logos]);
  return logos;
}
function readable(hex: string) {
  // Culorile foarte deschise (ex. alb) nu se văd pe fundalul alb al insignei.
  const value = parseInt(hex.slice(1), 16);
  const luminance = (0.299 * (value >> 16) + 0.587 * ((value >> 8) & 255) + 0.114 * (value & 255)) / 255;
  return luminance > 0.82 ? '#1d2d43' : hex;
}
const initials = (make: string) => make.replace(/[^\p{L}\p{N}\s-]/gu, '').split(/[\s-]+/).filter(Boolean).map(word => word[0]).join('').slice(0, 2).toUpperCase() || '?';

/** Logo-ul mărcii, sau inițialele ei când nu avem logo. Nimic pentru un text gol. */
export function BrandMark({ make, logos, size = 22 }: { make: string; logos: Map<string, BrandLogo> | null; size?: number }) {
  if (!make.trim()) return null;
  const logo = logos?.get(normalize(make));
  return <span className="brand-mark" style={{ width: size, height: size }} aria-hidden="true">
    {logo ? <svg viewBox="0 0 24 24" width={size * 0.72} height={size * 0.72}><path d={logo.path} fill={readable(logo.color)} fillRule="evenodd" /></svg>
      : <span className="brand-initials" style={{ fontSize: size * 0.38 }}>{initials(make)}</span>}
  </span>;
}
