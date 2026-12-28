import type { ApiErrorBody, Exploration, Listing, ListingDetail, Metadata, ModelTrend, PredictInput, Prediction, TrendRanking } from './types';

export class ApiError extends Error {
  constructor(public status: number, public detail: ApiErrorBody['error']) {
    super(detail.message);
    this.name = 'ApiError';
  }
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...options,
      headers: { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
    });
  } catch (error) {
    if (isAborted(error)) throw error;
    throw new Error('Nu putem contacta serviciul local. Verifică dacă API-ul este pornit și încearcă din nou.');
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    if (isErrorBody(body)) throw new ApiError(response.status, body.error);
    throw new Error(response.status >= 500
      ? 'Serviciul nu este disponibil momentan. Datele tale au rămas în formular. Încearcă din nou.'
      : 'Cererea nu a putut fi procesată. Verifică valorile și încearcă din nou.');
  }
  if (body === null) throw new Error('Serviciul a trimis un răspuns necunoscut. Încearcă din nou.');
  return body as T;
}
function isErrorBody(value: unknown): value is ApiErrorBody {
  return typeof value === 'object' && value !== null && 'error' in value
    && typeof value.error === 'object' && value.error !== null
    && 'message' in value.error && typeof value.error.message === 'string'
    && 'code' in value.error && typeof value.error.code === 'string'
    && 'fields' in value.error && typeof value.error.fields === 'object' && value.error.fields !== null;
}
export const isAborted = (error: unknown) => typeof error === 'object' && error !== null && 'name' in error && error.name === 'AbortError';
export const errorMessage = (error: unknown) => error instanceof Error ? error.message : 'A apărut o problemă neașteptată. Încearcă din nou.';
export const api = {
  metadata: (signal: AbortSignal) => request<Metadata>('/metadata', { signal }),
  predict: (input: PredictInput, signal: AbortSignal) => request<Prediction>('/predict', { method: 'POST', body: JSON.stringify(input), signal }),
  explore: (query: URLSearchParams, signal: AbortSignal) => request<Exploration>(`/explore?${query}`, { signal }),
  similar: (query: URLSearchParams, signal: AbortSignal) => request<{ items: Listing[] }>(`/similar?${query}`, { signal }),
  featured: (count: number, signal: AbortSignal) => request<{ items: ModelTrend[] }>(`/featured?count=${count}`, { signal }),
  trends: (query: URLSearchParams, signal: AbortSignal) => request<TrendRanking>(`/trends?${query}`, { signal }),
  listing: (source: string, id: string, signal: AbortSignal) => request<ListingDetail>(`/listings/${encodeURIComponent(source)}/${encodeURIComponent(id)}`, { signal }),
};
