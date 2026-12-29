import { number } from '../format';

/** 1 … 4 [5] 6 … 20. Un gol de o singură pagină arată chiar pagina, nu „…”. */
export function pageItems(page: number, last: number): (number | 'gap')[] {
  const shown = [...new Set([1, page - 1, page, page + 1, last])].filter(value => value >= 1 && value <= last).sort((a, b) => a - b);
  return shown.flatMap((value, index) => {
    const skipped = index ? value - shown[index - 1] - 1 : 0;
    return skipped === 1 ? [value - 1, value] : skipped > 1 ? ['gap' as const, value] : [value];
  });
}

/** Paginile sunt linkuri, deci fiecare are adresa ei. */
export function Pagination({ page, pageSize, total, noun, href, onNavigate }: {
  page: number; pageSize: number; total: number; noun: [one: string, many: string]; href: (page: number) => string; onNavigate?: () => void;
}) {
  if (!total) return null;
  const last = Math.max(1, Math.ceil(total / pageSize));
  const step = (target: number, text: string) => target >= 1 && target <= last
    ? <a className="page-step" href={href(target)} onClick={onNavigate}>{text}</a> : <span className="page-step" aria-disabled="true">{text}</span>;
  return <div className="pagination">
    <p>{number((page - 1) * pageSize + 1)}–{number(Math.min(page * pageSize, total))} din {number(total)} {total === 1 ? noun[0] : noun[1]}</p>
    {last > 1 && <nav aria-label="Pagini">{step(page - 1, 'Înapoi')}
      {pageItems(page, last).map((item, index) => item === 'gap' ? <span key={`gap-${index}`} className="page-gap" aria-hidden="true">…</span>
        : <a key={item} className="page-number" href={href(item)} onClick={onNavigate} aria-label={`Pagina ${item}`} aria-current={item === page ? 'page' : undefined}>{number(item)}</a>)}
      {step(page + 1, 'Înainte')}</nav>}
  </div>;
}
