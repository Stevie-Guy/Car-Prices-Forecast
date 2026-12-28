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
