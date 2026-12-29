import { useCallback, useEffect, useMemo, useState } from 'react';

/** Adresa are forma `#pagina?make=Dacia&page=3`: selecția rămâne la reîncărcare, în linkuri și la „înapoi”. */
export function splitHash(hash: string): { name: string; query: string } {
  const at = hash.indexOf('?');
  return { name: (at < 0 ? hash : hash.slice(0, at)).replace(/^#/, ''), query: at < 0 ? '' : hash.slice(at + 1) };
}
/** Valorile goale și prima pagină nu apar în adresă. */
export function buildHash(name: string, values: Record<string, string | number>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    const text = String(value).trim();
    if (text && !(key === 'page' && text === '1')) params.set(key, text);
  }
  const query = params.toString();
  return `#${name}${query ? `?${query}` : ''}`;
}
/** Numărul paginii din adresă; orice valoare greșită înseamnă prima pagină. */
export const pageFrom = (params: URLSearchParams) => {
  const text = params.get('page') ?? '';
  return /^\d{1,5}$/.test(text) ? Math.max(1, Number(text)) : 1;
};
export function useHashQuery(name: string) {
  const [query, setQuery] = useState(() => { const hash = splitHash(window.location.hash); return hash.name === name ? hash.query : ''; });
  useEffect(() => {
    const onHash = () => { const hash = splitHash(window.location.hash); if (hash.name === name) setQuery(hash.query); };
    window.addEventListener('hashchange', onHash); return () => window.removeEventListener('hashchange', onHash);
  }, [name]);
  const params = useMemo(() => new URLSearchParams(query), [query]);
  /** `replace` nu adaugă un pas în istoricul browserului (ex. la tastare). */
  const go = useCallback((values: Record<string, string | number>, replace = false) => {
    const hash = buildHash(name, values);
    if (replace) window.history.replaceState(null, '', hash); else window.location.hash = hash;
    setQuery(splitHash(hash).query);
  }, [name]);
  return [params, go] as const;
}
