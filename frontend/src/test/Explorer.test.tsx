import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../api';
import { Explorer } from '../components/Explorer';
import type { Exploration } from '../types';
import { metadata, trend } from './fixtures';
const empty: Exploration = { items: [], total: 0, page: 1, page_size: 20, series: [], policy: { min_price_eur: 500, max_price_eur: 150000, ron_per_eur: 4.97, daily_rule: 'latest_valid_per_day', population: 'Test population', notes: [] } };
const props = { metadata, onRetryMetadata: vi.fn() };
describe('server-side exploration', () => {
  it('validates years using database limits rather than model training reference year', async () => {
    const spy = vi.spyOn(api, 'explore').mockResolvedValue(empty);
    render(<Explorer {...props} metadata={{ ...metadata, model: { ...metadata.model, current_year: 2024 }, exploration_limits: metadata.limits }} />);
    await screen.findByText('Nu am găsit anunțuri');
    fireEvent.change(screen.getByLabelText('An de la'), { target: { value: '1989' } });
    fireEvent.submit(screen.getByRole('form'));
    expect(screen.getByRole('alert').textContent).toContain('1990 și 2026'); expect(spy).toHaveBeenCalledTimes(1);
    fireEvent.change(screen.getByLabelText('An de la'), { target: { value: '2025' } });
    fireEvent.submit(screen.getByRole('form'));
    await waitFor(() => expect(spy).toHaveBeenCalledTimes(2));
    expect(spy.mock.calls[1][0].get('year_min')).toBe('2025');
  });
  it('ignores an old response after applying a newer selection, even when abort is ignored', async () => {
    let resolve!: (value: Exploration) => void;
    const spy = vi.spyOn(api, 'explore').mockImplementationOnce(() => new Promise(done => { resolve = done; })).mockResolvedValueOnce(empty);
    render(<Explorer {...props} />);
    fireEvent.change(screen.getByRole('combobox', { name: 'Marcă' }), { target: { value: 'Dacia' } });
    fireEvent.submit(screen.getByRole('form'));
    await screen.findByText('Nu am găsit anunțuri');
    expect(spy.mock.calls[0][1].aborted).toBe(true);
    expect(spy.mock.calls[1][0].get('make')).toBe('Dacia');
    await act(async () => resolve({ ...empty, total: 1234567 }));
    expect(screen.queryByText('1.234.567')).toBeNull();
    expect(screen.getByText('Nu am găsit anunțuri')).toBeTruthy();
  });
  it('offers a real retry and never fills a failed request with fabricated listings', async () => {
    const spy = vi.spyOn(api, 'explore').mockRejectedValueOnce(new Error('Conexiune întreruptă')).mockResolvedValueOnce(empty);
    render(<Explorer {...props} />);
    await screen.findByText('Conexiune întreruptă');
    expect(screen.queryByRole('table')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Reîncearcă' }));
    await screen.findByText('Nu am găsit anunțuri');
    expect(spy).toHaveBeenCalledTimes(2);
  });
  it('names the selected model and shows how each listing changed its price', async () => {
    const car = { source: 'autovit', listing_id: '1', title: 'Opel Insignia', make: 'Opel', model_family: 'Insignia', year: 2018, mileage_km: 90000, fuel: 'diesel', region: 'Cluj', seller_type: null, engine_cc: null, power_hp: null, vat: null, price_eur: 9000, scraped_at: '2026-12-12', url: 'https://www.autovit.ro/x',
      history: [{ date: '2026-11-05', price_eur: 10000 }, { date: '2026-12-12', price_eur: 9000 }] };
    vi.spyOn(api, 'explore').mockResolvedValue({ ...empty, total: 1, items: [car] });
    vi.spyOn(api, 'listing').mockResolvedValue({ listing: car, history: [], policy: empty.policy });
    window.location.hash = '#exploreaza?make=Opel&model_family=Insignia';
    render(<Explorer {...props} />);
    expect(await screen.findByRole('heading', { name: 'Opel Insignia' })).toBeTruthy();
    await waitFor(() => expect(document.querySelector('.selection-head img')?.getAttribute('src')).toBe('/cars/opel-insignia.webp'));
    expect(screen.getByText('▼ 1.000 EUR (10%)')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /^Detalii/ }));
    expect((await screen.findByRole('link', { name: 'Vezi anunțul pe Autovit' })).getAttribute('href')).toBe('https://www.autovit.ro/x');
  });
  it('recalculates the change and the points from the chosen day', async () => {
    const point = (day: string, price: number) => ({ date: day, median_price_eur: price, listing_count: 50 });
    const series = [point('2026-11-05', 10000), point('2026-11-18', 8000), point('2026-12-12', 9000)];
    vi.spyOn(api, 'explore').mockResolvedValue({ ...empty, total: 50, series, trend: { ...trend, series, adjusted_series: series, change_pct: -10, clear: true, changes: [
      { date: '2026-11-05', change_pct: -10, margin_pct: 1, clear: true }, { date: '2026-11-18', change_pct: 12.5, margin_pct: 1, clear: true }] } });
    render(<Explorer {...props} />);
    const select = await screen.findByLabelText('față de');
    expect(document.querySelector('.chart-change .delta')?.textContent).toBe('−10%');
    fireEvent.change(select, { target: { value: '2026-11-18' } });
    expect(document.querySelector('.chart-change .delta')?.textContent).toBe('+12,5%');
    expect([...document.querySelectorAll('.chart-point')].map(node => node.getAttribute('aria-label')?.match(/: (\S+%)/)?.[1])).toEqual(['+25%', '0%', '+12,5%']);
  });
  it('shows the price per manufacturing year and how many listings got cheaper', async () => {
    const year = (value: number, price: number) => ({ year: value, median_price_eur: price, listing_count: 20, low_eur: price - 1000, high_eur: price + 1000 });
    const spy = vi.spyOn(api, 'explore').mockResolvedValue({ ...empty, total: 300, series: trend.series, trend: { ...trend, by_year: [year(2015, 7000), year(2016, 8000), year(2019, 12000)] } });
    const { unmount } = render(<Explorer {...props} />);
    const tab = await screen.findByRole('button', { name: 'Preț pe ani' });
    expect(document.querySelector('.same-cars')?.textContent).toContain('40 ieftinite (40%)');
    expect(document.querySelector('.year-chart')).toBeNull();
    expect([...document.querySelectorAll('.model-facts dd')].map(node => node.textContent)).toEqual(['150', '2017', '120.000 km', '115 CP']);
    fireEvent.click(tab);
    expect(tab.getAttribute('aria-pressed')).toBe('true');
    expect(document.querySelectorAll('.price-chart')).toHaveLength(1);
    expect(document.querySelector('.same-cars')).toBeNull();
    const points = document.querySelectorAll('.year-chart .chart-point');
    expect(points[2].getAttribute('aria-label')).toBe('2019: 12.000 EUR, majoritatea între 11.000 și 13.000 EUR, 20 anunțuri');
    // 2016 și 2019 nu sunt ani consecutivi: linia se întrerupe.
    expect(document.querySelector('.year-chart .chart-line')?.getAttribute('d')?.match(/M/g)).toHaveLength(2);
    unmount();
    spy.mockResolvedValue({ ...empty, total: 300, series: trend.series, trend: { ...trend, by_year: [year(2015, 7000)] } });
    render(<Explorer {...props} />);
    await screen.findByText('300 anunțuri');
    expect(screen.queryByRole('button', { name: 'Preț pe ani' })).toBeNull();
  });
  it('keeps filters, sorting and page in the address, with numbered page links', async () => {
    const spy = vi.spyOn(api, 'explore').mockImplementation(async query => ({ ...empty, total: 400, page: Number(query.get('page')) }));
    const last = () => Object.fromEntries(spy.mock.calls[spy.mock.calls.length - 1][0]);
    window.location.hash = '#exploreaza?make=Dacia&sort=price_asc&page=5';
    render(<Explorer {...props} />);
    const current = await screen.findByRole('link', { name: 'Pagina 5' });
    expect(current.getAttribute('aria-current')).toBe('page');
    expect(last()).toMatchObject({ make: 'Dacia', sort: 'price_asc', page: '5' });
    expect([...document.querySelectorAll('.pagination nav > *')].map(node => node.textContent)).toEqual(['Înapoi', '1', '…', '4', '5', '6', '…', '20', 'Înainte']);
    expect(screen.getByRole('link', { name: 'Pagina 20' }).getAttribute('href')).toBe('#exploreaza?make=Dacia&sort=price_asc&page=20');
    fireEvent.click(screen.getByRole('link', { name: 'Pagina 6' }));
    await waitFor(() => expect(last().page).toBe('6'));
    expect(window.location.hash).toContain('page=6');
    await screen.findByRole('link', { name: 'Pagina 7' });
    fireEvent.change(screen.getByLabelText('Sortează'), { target: { value: 'recent' } });
    await waitFor(() => expect(last()).toMatchObject({ make: 'Dacia', sort: 'recent', page: '1' }));
    expect(window.location.hash).toBe('#exploreaza?make=Dacia');
  });
  it('ignores invalid values in the address', async () => {
    const spy = vi.spyOn(api, 'explore').mockResolvedValue(empty);
    window.location.hash = '#exploreaza?page=-3&sort=nope&year_min=abc';
    render(<Explorer {...props} />);
    await screen.findByText('Nu am găsit anunțuri');
    expect(Object.fromEntries(spy.mock.calls[0][0])).toEqual({ page: '1', page_size: '20', sort: 'recent' });
  });
});
