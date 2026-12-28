import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import App from '../App';
import { api } from '../api';
import { metadata, trend } from './fixtures';
describe('navigation', () => {
  it('keeps the current view when the skip link changes the hash to main', async () => {
    window.location.hash = '#exploreaza';
    vi.spyOn(api, 'metadata').mockResolvedValue(metadata);
    vi.spyOn(api, 'explore').mockImplementation(() => new Promise(() => {}));
    render(<App />);
    await screen.findByRole('heading', { name: 'Explorează prețurile' });
    fireEvent.click(screen.getByRole('link', { name: 'Sari la conținut' }));
    window.location.hash = '#main'; fireEvent(window, new HashChangeEvent('hashchange'));
    expect(screen.getByRole('heading', { name: 'Explorează prețurile' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Explorează Prețurile' }).getAttribute('aria-current')).toBe('page');
    window.location.hash = '';
  });
  it('opens the dashboard by default and a model card opens the explorer filtered on it', async () => {
    window.location.hash = '';
    vi.spyOn(api, 'metadata').mockResolvedValue(metadata);
    vi.spyOn(api, 'featured').mockResolvedValue({ items: [trend] });
    const explore = vi.spyOn(api, 'explore').mockImplementation(() => new Promise(() => {}));
    render(<App />);
    expect(await screen.findByRole('heading', { name: 'Analiza prețurilor' })).toBeTruthy();
    expect(screen.getByText('▼ 5%')).toBeTruthy();
    fireEvent.click(await screen.findByRole('button', { name: /Dacia Duster/ }));
    await screen.findByRole('heading', { name: 'Explorează prețurile' });
    expect(Object.fromEntries(explore.mock.calls[0][0])).toMatchObject({ make: 'Dacia', model_family: 'Duster' });
    expect(window.location.hash).toBe('#exploreaza?make=Dacia&model_family=Duster');
    window.location.hash = '';
  });
  it('opens the price evolution from the dashboard', async () => {
    window.location.hash = '';
    vi.spyOn(api, 'metadata').mockResolvedValue(metadata);
    vi.spyOn(api, 'featured').mockResolvedValue({ items: [trend] });
    const trends = vi.spyOn(api, 'trends').mockResolvedValue({ items: [trend], total: 1, page: 1, min_listings: 30, market_change_pct: null });
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: 'Explorează evoluția prețurilor' }));
    expect(await screen.findByRole('heading', { name: 'Evoluția prețurilor' })).toBeTruthy();
    // Opens on the biggest movers by default.
    expect(trends.mock.calls[0][0].get('order')).toBe('variation');
    expect(screen.getByRole('button', { name: 'Au variat cel mai mult' }).getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByRole('link', { name: 'Evoluția Prețurilor' }).getAttribute('aria-current')).toBe('page');
    expect(window.location.hash).toBe('#evolutie');
    window.location.hash = '';
  });
  it('shows the new brand and no longer shows the dataset footer', async () => {
    vi.spyOn(api, 'metadata').mockResolvedValue(metadata);
    vi.spyOn(api, 'featured').mockImplementation(() => new Promise(() => {}));
    render(<App />);
    expect(screen.getByRole('link', { name: 'Boleezi — dashboard' })).toBeTruthy();
    expect(screen.queryByText('ANALIZA PIEȚEI AUTO DIN ROMÂNIA')).toBeNull();
    expect(screen.queryByText('Despre date și model')).toBeNull();
    expect(await screen.findByText(/colectate în octombrie – decembrie 2026/)).toBeTruthy();
  });
});
