import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PriceChart } from '../components/PriceChart';
describe('only real daily observations', () => {
  it('starts observing width when an empty chart receives its first point', () => {
    const observe = vi.fn(), disconnect = vi.fn();
    vi.stubGlobal('ResizeObserver', class { observe = observe; disconnect = disconnect; });
    const { rerender, unmount } = render(<PriceChart points={[]} />);
    expect(observe).not.toHaveBeenCalled();
    rerender(<PriceChart points={[{ date: '2026-12-01', median_price_eur: 10000, listing_count: 1 }]} />);
    expect(observe).toHaveBeenCalledTimes(1);
    unmount(); expect(disconnect).toHaveBeenCalledTimes(1); vi.unstubAllGlobals();
  });
  it('joins the observations with a line, but not a single point', () => {
    const points = [{ date: '2026-11-01', median_price_eur: 9000, listing_count: 1 }, { date: '2026-12-01', median_price_eur: 10000, listing_count: 1 }];
    const { rerender } = render(<PriceChart points={points} />);
    expect(document.querySelector('.chart-line')?.getAttribute('d')).toMatch(/^M\S+ \S+ L\S+ \S+$/);
    rerender(<PriceChart points={points.slice(0, 1)} />);
    expect(document.querySelector('.chart-line')).toBeNull();
  });
  it('shows the nearest price when hovering anywhere on the chart', () => {
    render(<PriceChart points={[{ date: '2026-11-01', median_price_eur: 9000, listing_count: 3 }, { date: '2026-12-01', median_price_eur: 10000, listing_count: 4 }]} />);
    const chart = document.querySelector('.chart-canvas svg')!;
    fireEvent.pointerMove(chart, { clientX: 600, clientY: 5 });
    expect(document.querySelector('.chart-tip')?.textContent).toContain('10.000 EUR');
    fireEvent.pointerMove(chart, { clientX: 90, clientY: 200 });
    expect(document.querySelector('.chart-tip')?.textContent).toContain('9.000 EUR');
    fireEvent.pointerLeave(chart);
    expect(document.querySelector('.chart-tip')).toBeNull();
  });
  it('shows percentages, not prices, for the same kind of car', () => {
    render(<PriceChart adjusted points={[{ date: '2026-11-05', median_price_eur: 10000, listing_count: 72 }, { date: '2026-12-12', median_price_eur: 9780, listing_count: 75 }]} />);
    expect(screen.getByText('Schimbarea prețului față de 5 nov.')).toBeTruthy();
    fireEvent.pointerMove(document.querySelector('.chart-canvas svg')!, { clientX: 600, clientY: 5 });
    expect(document.querySelector('.chart-tip')?.textContent).toContain('−2,2%');
    expect(document.querySelector('.price-chart')?.textContent).not.toContain('EUR');
    expect([...document.querySelectorAll('.chart-canvas .axis-label')].map(node => node.textContent)).toContain('0%');
  });
  it('has an honest empty state', () => {
    render(<PriceChart points={[]} />);
    expect(screen.getByText('Nicio observație pentru această selecție')).toBeTruthy();
    expect(document.querySelector('.chart-point')).toBeNull();
  });
  it('explains a single point and exposes the underlying count through keyboard focus and table', () => {
    render(<PriceChart points={[{ date: '2026-12-01', median_price_eur: 10000, listing_count: 7 }]} />);
    expect(screen.getByText(/O singură zi cu date/)).toBeTruthy();
    const point = screen.getByRole('img', { name: /7 anunțuri/ });
    fireEvent.focus(point);
    expect(screen.getByRole('status').textContent).toContain('7 anunțuri');
    expect(screen.getByRole('table', { hidden: true }).textContent).toContain('10.000 EUR');
  });
});
