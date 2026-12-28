const integerFormatter = new Intl.NumberFormat('ro-RO', { maximumFractionDigits: 0 });
export const number = (value: number) => integerFormatter.format(value);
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
};
export const label = (value: string | null | undefined) => value ? labels[value] ?? value : 'Nespecificat';
