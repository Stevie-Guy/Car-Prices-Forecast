import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api, ApiError } from '../api';
import { Estimator } from '../components/Estimator';
import type { Exploration, Listing, Prediction } from '../types';
import { metadata, prediction } from './fixtures';
const props = { metadata, metadataLoading: false, metadataError: null, onRetry: vi.fn(), onExplore: vi.fn() };
const market = { items: [], total: 12, page: 1, page_size: 1, series: [{ date: '2026-12-12', median_price_eur: 11000, listing_count: 12 }], policy: {} } as unknown as Exploration;
function fill() {
  for (const [id, value] of Object.entries({ make: 'Volkswagen', model_family: 'Golf', year: '2019', mileage_km: '180000', fuel: 'diesel', power_hp: '150', engine_cc: '1968' })) {
    fireEvent.change(document.getElementById(`car-${id}`)!, { target: { value } });
  }
}
const submit = () => fireEvent.submit(screen.getByRole('form', { name: 'Detaliile mașinii' }));
beforeEach(() => { vi.spyOn(api, 'explore').mockResolvedValue(market); vi.spyOn(api, 'similar').mockResolvedValue({ items: [] }); });
describe('prediction lifecycle', () => {
  it('shows model unavailable without inventing a result and leaves the form visible', () => {
    const spy = vi.spyOn(api, 'predict');
    render(<Estimator {...props} metadata={{ ...metadata, model: { ...metadata.model, available: false, message: 'Artifact absent' } }} />);
    expect(screen.getByText(/Artifact absent/)).toBeTruthy();
    expect(screen.getByRole('combobox', { name: /Marcă/ })).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Calculează prețul' }) as HTMLButtonElement).disabled).toBe(true);
    expect(spy).not.toHaveBeenCalled();
  });
  it('no longer asks for county, seller type or VAT', () => {
    render(<Estimator {...props} />);
    for (const name of [/Județ/, /Vânzător/, /TVA/]) expect(screen.queryByLabelText(name)).toBeNull();
  });
  it('does not send the request while power or engine size are missing', () => {
    const spy = vi.spyOn(api, 'predict');
    render(<Estimator {...props} />); fill();
    fireEvent.change(document.getElementById('car-power_hp')!, { target: { value: '' } });
    submit();
    expect(spy).not.toHaveBeenCalled();
    expect(document.getElementById('car-power_hp')!.getAttribute('aria-invalid')).toBe('true');
  });
  it('invalidates an in-flight result on ANY form change even if the server ignores abort', async () => {
    let resolve!: (value: Prediction) => void;
    const spy = vi.spyOn(api, 'predict').mockImplementation(() => new Promise(done => { resolve = done; }));
    render(<Estimator {...props} />); fill(); submit();
    expect(spy).toHaveBeenCalledTimes(1);
    const signal = spy.mock.calls[0][1];
    fireEvent.change(document.getElementById('car-mileage_km')!, { target: { value: '190000' } });
    expect(signal.aborted).toBe(true);
    await act(async () => resolve(prediction));
    expect(screen.queryByText('PREȚ ESTIMAT')).toBeNull();
  });
  it('shows the price against the market median and removes it when a field changes', async () => {
    vi.spyOn(api, 'predict').mockResolvedValue(prediction);
    render(<Estimator {...props} />); fill(); submit();
    expect(await screen.findByText('PREȚ ESTIMAT')).toBeTruthy();
    expect(await screen.findByText('11.000 EUR')).toBeTruthy();
    expect(screen.getByText('peste mediană')).toBeTruthy();
    expect(api.explore).toHaveBeenCalledWith(expect.any(URLSearchParams), expect.anything());
    const query = vi.mocked(api.explore).mock.calls[0][0];
    expect(Object.fromEntries(query)).toMatchObject({ make: 'Volkswagen', model_family: 'Golf', fuel: 'diesel', year_min: '2018', year_max: '2020' });
    fireEvent.change(document.getElementById('car-power_hp')!, { target: { value: '110' } });
    expect(screen.queryByText('PREȚ ESTIMAT')).toBeNull();
    expect(screen.getByText('Ai schimbat detaliile.')).toBeTruthy();
    fireEvent.change(screen.getByRole('combobox', { name: /Marcă/ }), { target: { value: 'Dacia' } });
    expect((screen.getByRole('combobox', { name: /Model/ }) as HTMLInputElement).value).toBe('');
  });
  it('lists similar listings under the estimate and hides them when the form changes', async () => {
    vi.spyOn(api, 'predict').mockResolvedValue(prediction);
    const similar = vi.mocked(api.similar).mockRejectedValueOnce(new Error('Serviciu oprit')).mockResolvedValue({ items: [{ source: 'autovit', listing_id: '1', title: 'Golf asemănător', make: 'Volkswagen', model_family: 'Golf', year: 2019, mileage_km: 175000, fuel: 'diesel', region: 'Cluj', seller_type: null, engine_cc: 1968, power_hp: 150, vat: null, price_eur: 12000, scraped_at: '2026-12-12T10:00:00Z' } as Listing] });
    render(<Estimator {...props} />); fill();
    expect(screen.queryByText('Anunțuri similare')).toBeNull();
    submit();
    expect(await screen.findByText('Serviciu oprit')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Reîncearcă' }));
    expect(await screen.findByText('Golf asemănător')).toBeTruthy();
    expect(Object.fromEntries(similar.mock.calls[0][0])).toEqual({ make: 'Volkswagen', model_family: 'Golf', fuel: 'diesel', year: '2019', mileage_km: '180000', power_hp: '150', engine_cc: '1968' });
    expect(screen.queryByText(/eroarea medie a modelului/)).toBeNull();
    fireEvent.change(document.getElementById('car-power_hp')!, { target: { value: '110' } });
    expect(screen.queryByText('Anunțuri similare')).toBeNull();
  });
  it('uses the default model and recalculates when another model is chosen', async () => {
    const spy = vi.spyOn(api, 'predict').mockResolvedValue(prediction);
    render(<Estimator {...props} />); fill(); submit();
    await screen.findByText('PREȚ ESTIMAT');
    expect(spy.mock.calls[0][0].model_name).toBe('Test model');
    fireEvent.click(screen.getByRole('radio', { name: /Alt model/ }));
    await waitFor(() => expect(spy).toHaveBeenCalledTimes(2));
    expect(spy.mock.calls[1][0].model_name).toBe('Alt model');
  });
  it('requires explicit unknown-category confirmation and preserves custom input', async () => {
    const spy = vi.spyOn(api, 'predict').mockRejectedValueOnce(new ApiError(422, { code: 'unknown_categories', message: 'Marca nu este cunoscută.', fields: { make: { message: 'Categorie necunoscută', suggestions: ['Dacia'] } } })).mockResolvedValueOnce(prediction);
    render(<Estimator {...props} />); fill();
    fireEvent.change(screen.getByRole('combobox', { name: /Marcă/ }), { target: { value: 'Marca nouă' } });
    fireEvent.change(screen.getByRole('combobox', { name: /Model/ }), { target: { value: 'Model nou' } });
    submit();
    const checkbox = await screen.findByRole('checkbox');
    expect((screen.getByRole('button', { name: 'Calculează prețul' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(checkbox); submit();
    await waitFor(() => expect(spy).toHaveBeenCalledTimes(2));
    expect(spy.mock.calls[1][0]).toMatchObject({ make: 'Marca nouă', model_family: 'Model nou', allow_unknown_categories: true, engine_cc: 1968, power_hp: 150 });
  });
  it('does not render an inverted or unavailable legacy interval', async () => {
    vi.spyOn(api, 'predict').mockResolvedValue({ ...prediction, interval: { low_eur: 500, high_eur: 120, method: 'global_mae', available: false } });
    render(<Estimator {...props} />); fill(); submit();
    expect(await screen.findByText('Marja nu este disponibilă pentru această estimare')).toBeTruthy();
    expect(screen.queryByText(/500 EUR – 120 EUR/)).toBeNull();
  });
});
