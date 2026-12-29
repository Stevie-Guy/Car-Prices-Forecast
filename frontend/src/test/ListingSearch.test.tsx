import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { api, ApiError } from '../api';
import type { Listing, ListingDetail } from '../types';
import { metadata } from './fixtures';

const listing: Listing = { source: 'autoro', listing_id: '123', title: 'Duster de test', make: 'Dacia', model_family: 'Duster', year: 2020, mileage_km: 50000, fuel: 'diesel', region: 'Cluj', seller_type: 'PrivateSeller', engine_cc: null, power_hp: null, vat: 'no', price_eur: 10000, scraped_at: '2026-12-01' };
const detail: ListingDetail = { listing, history: [], policy: { min_price_eur: 500, max_price_eur: 150000, ron_per_eur: 4.97, daily_rule: 'latest', population: 'Test', notes: [] } };
function openDashboard() {
  window.location.hash = '';
  vi.spyOn(api, 'metadata').mockResolvedValue(metadata);
  vi.spyOn(api, 'featured').mockImplementation(() => new Promise(() => {}));
  render(<App />);
}
const type = (value: string) => fireEvent.change(screen.getByLabelText('ID-ul anunțului'), { target: { value } });
const submit = () => fireEvent.click(screen.getByRole('button', { name: 'Caută anunțul' }));

describe('search by listing ID', () => {
  afterEach(() => { window.location.hash = ''; });
  it('opens the model of the listing with its details, on the chosen platform', async () => {
    openDashboard();
    const find = vi.spyOn(api, 'listing').mockResolvedValue(detail);
    const explore = vi.spyOn(api, 'explore').mockImplementation(() => new Promise(() => {}));
    fireEvent.click(screen.getByRole('button', { name: 'Auto.ro' }));
    type(' 123 '); submit();
    expect(await screen.findByRole('heading', { name: 'Duster de test' })).toBeTruthy();
    expect(find.mock.calls.every(call => call[0] === 'autoro' && call[1] === '123')).toBe(true);
    expect(Object.fromEntries(explore.mock.calls[0][0])).toMatchObject({ make: 'Dacia', model_family: 'Duster' });
    expect(new URLSearchParams(window.location.hash.split('?')[1]).get('anunt')).toBe('autoro:123');
    const requests = explore.mock.calls.length;
    fireEvent.click(screen.getByLabelText('Închide detaliile'));
    await waitFor(() => expect(document.querySelector('.listing-dialog')).toBeNull());
    expect(window.location.hash).toBe('#exploreaza?make=Dacia&model_family=Duster');
    expect(explore.mock.calls.length).toBe(requests);
  });
  it('explains a wrong ID and stays on the dashboard', async () => {
    openDashboard();
    const find = vi.spyOn(api, 'listing').mockRejectedValue(new ApiError(404, { code: 'listing_not_found', message: 'x', fields: {} }));
    type('abc'); submit();
    expect(screen.getByRole('alert').textContent).toContain('doar din cifre');
    expect(find).not.toHaveBeenCalled();
    type('999'); submit();
    expect((await screen.findByText(/Nu avem un anunț Autovit cu ID-ul 999/))).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Căutare după ID' })).toBeTruthy();
  });
  it('ignores the answer for a platform that is no longer selected', async () => {
    openDashboard();
    let resolve!: (value: ListingDetail) => void;
    vi.spyOn(api, 'listing').mockImplementation(() => new Promise(done => { resolve = done; }));
    type('123'); submit();
    fireEvent.click(screen.getByRole('button', { name: 'Auto.ro' }));
    resolve(detail); await Promise.resolve();
    expect(screen.getByRole('heading', { name: 'Căutare după ID' })).toBeTruthy();
    expect(window.location.hash).toBe('');
  });
});
