import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { api, ApiError } from '../api';
import { Estimator } from '../components/Estimator';
import type { Prediction } from '../types';
import { metadata, prediction } from './fixtures';
const props = { metadata, metadataLoading: false, metadataError: null, onRetry: vi.fn(), onExplore: vi.fn() };
function fill() {
  for (const [id, value] of Object.entries({ make: 'Volkswagen', model_family: 'Golf', year: '2019', mileage_km: '180000', fuel: 'diesel', region: 'Cluj', seller_type: 'PrivateSeller' })) {
    fireEvent.change(document.getElementById(`car-${id}`)!, { target: { value } });
  }
}
describe('prediction lifecycle', () => {
  it('shows model unavailable without inventing a result and leaves the form visible', () => {
    const spy = vi.spyOn(api, 'predict');
    render(<Estimator {...props} metadata={{ ...metadata, model: { ...metadata.model, available: false, message: 'Artifact absent' } }} />);
    expect(screen.getByText(/Artifact absent/)).toBeTruthy();
    expect(screen.getByRole('combobox', { name: /Marcă/ })).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Estimează prețul' }) as HTMLButtonElement).disabled).toBe(true);
    expect(spy).not.toHaveBeenCalled();
  });
  it('invalidates an in-flight result on ANY form change even if the server ignores abort', async () => {
    let resolve!: (value: Prediction) => void;
    const spy = vi.spyOn(api, 'predict').mockImplementation(() => new Promise(done => { resolve = done; }));
    render(<Estimator {...props} />); fill();
    fireEvent.submit(screen.getByRole('form', { name: 'Detaliile mașinii' }));
    expect(spy).toHaveBeenCalledTimes(1);
    const signal = spy.mock.calls[0][1];
    fireEvent.change(screen.getByLabelText('TVA deductibil'), { target: { value: 'yes' } });
    expect(signal.aborted).toBe(true);
    await act(async () => resolve(prediction));
    expect(screen.queryByText('12.345')).toBeNull();
    expect(screen.queryByText('Preț cerut estimat')).toBeNull();
  });
  it('removes an already displayed result when an optional field changes and resets incompatible models', async () => {
    vi.spyOn(api, 'predict').mockResolvedValue(prediction);
    render(<Estimator {...props} />); fill();
    fireEvent.submit(screen.getByRole('form'));
    await screen.findByText('Preț cerut estimat');
    fireEvent.change(document.getElementById('car-power_hp')!, { target: { value: '150' } });
    expect(screen.queryByText('Preț cerut estimat')).toBeNull();
    expect(screen.getByText('Ai schimbat detaliile.')).toBeTruthy();
    fireEvent.change(screen.getByRole('combobox', { name: /Marcă/ }), { target: { value: 'Dacia' } });
    expect((screen.getByRole('combobox', { name: /Model/ }) as HTMLInputElement).value).toBe('');
  });
  it('requires explicit unknown-category confirmation and preserves custom input', async () => {
    const spy = vi.spyOn(api, 'predict').mockRejectedValueOnce(new ApiError(422, { code: 'unknown_categories', message: 'Marca nu este cunoscută.', fields: { make: { message: 'Categorie necunoscută', suggestions: ['Dacia'] } } })).mockResolvedValueOnce(prediction);
    render(<Estimator {...props} />); fill();
    fireEvent.change(screen.getByRole('combobox', { name: /Marcă/ }), { target: { value: 'Marca nouă' } });
    fireEvent.change(screen.getByRole('combobox', { name: /Model/ }), { target: { value: 'Model nou' } });
    fireEvent.submit(screen.getByRole('form'));
    const checkbox = await screen.findByRole('checkbox');
    expect((screen.getByRole('button', { name: 'Estimează prețul' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(checkbox); fireEvent.submit(screen.getByRole('form'));
    await waitFor(() => expect(spy).toHaveBeenCalledTimes(2));
    expect(spy.mock.calls[1][0]).toMatchObject({ make: 'Marca nouă', model_family: 'Model nou', allow_unknown_categories: true, engine_cc: null, power_hp: null });
  });
  it('does not render an inverted or unavailable legacy interval', async () => {
    vi.spyOn(api, 'predict').mockResolvedValue({ ...prediction, interval: { low_eur: 500, high_eur: 120, method: 'global_mae', available: false } });
    render(<Estimator {...props} />); fill(); fireEvent.submit(screen.getByRole('form'));
    expect(await screen.findByText('Marja nu este disponibilă pentru această estimare')).toBeTruthy();
    expect(screen.queryByText(/500 EUR – 120 EUR/)).toBeNull();
  });
});
