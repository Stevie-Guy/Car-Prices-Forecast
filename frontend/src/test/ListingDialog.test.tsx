import { act, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../api';
import { ListingDialog } from '../components/ListingDialog';
import type { Listing, ListingDetail } from '../types';
const listing: Listing = { source: 'autoro', listing_id: 'same-id', title: 'Anunț auto de test', make: 'Dacia', model_family: 'Duster', year: 2020, mileage_km: 50000, fuel: 'diesel', region: 'Cluj', seller_type: 'PrivateSeller', engine_cc: null, power_hp: null, vat: 'no', price_eur: 10000, scraped_at: '2026-12-01' };
const detail: ListingDetail = { listing, history: [], policy: { min_price_eur: 500, max_price_eur: 150000, ron_per_eur: 4.97, daily_rule: 'latest', population: 'Test population', notes: [] } };
describe('composite listing identity', () => {
  it('keys history by source and ID, aborting an older source request', async () => {
    let resolve!: (value: ListingDetail) => void;
    const spy = vi.spyOn(api, 'listing').mockImplementationOnce(() => new Promise(done => { resolve = done; })).mockResolvedValueOnce({ ...detail, listing: { ...listing, source: 'autovit', price_eur: 13579 } });
    const { rerender } = render(<ListingDialog listing={listing} onClose={vi.fn()} />);
    expect(spy.mock.calls[0].slice(0, 2)).toEqual(['autoro', 'same-id']);
    rerender(<ListingDialog listing={{ ...listing, source: 'autovit' }} onClose={vi.fn()} />);
    await screen.findByText('13.579 EUR');
    expect(spy.mock.calls[1].slice(0, 2)).toEqual(['autovit', 'same-id']);
    expect(spy.mock.calls[0][2].aborted).toBe(true);
    await act(async () => resolve(detail));
    expect(screen.getByText('13.579 EUR')).toBeTruthy();
    expect(screen.queryByText('10.000 EUR')).toBeNull();
  });
});
