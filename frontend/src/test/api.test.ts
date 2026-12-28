import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, request } from '../api';
afterEach(() => vi.unstubAllGlobals());
describe('API errors', () => {
  it('keeps field suggestions and error codes on unknown_categories', async () => {
    const error = { error: { code: 'unknown_categories', message: 'Categorie necunoscută', fields: { make: { message: 'Verifică marca', suggestions: ['Dacia'] } } } };
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(error), { status: 422 })));
    await expect(request('/predict')).rejects.toMatchObject({ status: 422, detail: error.error });
  });
  it('handles a non-JSON upstream error without exposing technical HTML', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('<html>internal path</html>', { status: 502 })));
    await expect(request('/metadata')).rejects.toThrow('Serviciul nu este disponibil');
  });
  it('explains network failures and propagates AbortError', async () => {
    const fetchMock = vi.fn().mockRejectedValueOnce(new TypeError('Failed to fetch')).mockRejectedValueOnce(new DOMException('Aborted', 'AbortError'));
    vi.stubGlobal('fetch', fetchMock);
    await expect(request('/metadata')).rejects.toThrow('Nu putem contacta');
    await expect(request('/metadata')).rejects.toMatchObject({ name: 'AbortError' });
    expect(new ApiError(503, { code: 'unavailable', message: 'Indisponibil', fields: {} }).message).toBe('Indisponibil');
  });
});
