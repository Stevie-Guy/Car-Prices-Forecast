const integerFormatter = new Intl.NumberFormat('ro-RO', { maximumFractionDigits: 0 });
export const number = (value: number) => integerFormatter.format(value);
export const percent = (value: number) => `${Math.abs(value).toLocaleString('ro-RO', { maximumFractionDigits: 1 })}%`;
export const signedPercent = (value: number) => `${value > 0 ? '+' : value < 0 ? '−' : ''}${percent(value)}`;
export const euro = (value: number) => `${number(value)} EUR`;
export function date(value: string | null | undefined, short = false): string {
  if (!value) return 'Nedisponibilă';
  const parsed = new Date(value.slice(0, 10) + 'T12:00:00');
  return Number.isFinite(parsed.getTime())
    ? new Intl.DateTimeFormat('ro-RO', { day: 'numeric', month: short ? 'short' : 'long', ...(short ? {} : { year: 'numeric' }) }).format(parsed)
    : value;
}
export function period(start: string | null | undefined, end: string | null | undefined) {
  return start && end ? start.slice(0, 10) === end.slice(0, 10) ? date(start) : `${date(start, true)} – ${date(end)}` : 'Perioadă nedisponibilă';
}
const labels: Record<string, string> = {
  diesel: 'Motorină', petrol: 'Benzină', hybrid: 'Hibrid', 'plugin-hybrid': 'Hibrid plug-in',
  electric: 'Electric', 'petrol-lpg': 'Benzină + GPL', 'petrol-cng': 'Benzină + GNC', other: 'Alt combustibil',
  PrivateSeller: 'Persoană fizică', ProfessionalSeller: 'Dealer / firmă', CrosslistedSeller: 'Vânzător cu publicare multiplă',
  yes: 'Da', no: 'Nu', autovit: 'Autovit', autoro: 'Auto.ro',
  'Regresie Liniara': 'Regresie liniară', 'Retea Neuronala': 'Rețea neuronală',
};
export const label = (value: string | null | undefined) => value ? labels[value] ?? value : 'Nespecificat';
/** "octombrie – decembrie 2026": doar lunile colectării, fără zile. */
export function monthRange(start: string | null | undefined, end: string | null | undefined): string | null {
  if (!start || !end) return null;
  const month = (value: string, withYear: boolean) => new Intl.DateTimeFormat('ro-RO', { month: 'long', ...(withYear ? { year: 'numeric' } : {}) }).format(new Date(value.slice(0, 10) + 'T12:00:00'));
  const sameYear = start.slice(0, 4) === end.slice(0, 4);
  const first = month(start, !sameYear), last = month(end, true);
  return first === last.replace(/\s\d{4}$/, '') ? last : `${first} – ${last}`;
}
