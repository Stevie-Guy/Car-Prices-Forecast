// Isolated fixtures. Never imported by production components.
import type { Metadata, Prediction } from '../types';
export const metadata: Metadata = {
  model: { available: true, status: 'ready', message: '', model_name: 'Test model', current_year: 2026, data_period: 'octombrie–decembrie 2026', metrics: { MAE_EUR: 1000 } },
  categories: { make: ['Dacia', 'Volkswagen'], model_family: ['Duster', 'Golf'], fuel: ['diesel', 'petrol', 'petrol-cng'], region: ['Bucuresti', 'Cluj'], seller_type: ['PrivateSeller', 'CrosslistedSeller'], vat: ['yes', 'no'], models_by_make: { Dacia: ['Duster'], Volkswagen: ['Golf'] } },
  exploration_categories: { make: [], model_family: [], fuel: [], region: [], seller_type: [], vat: [], models_by_make: {} },
  category_source: 'model', category_warning: null,
  limits: { year: { min: 1990, max: 2026 }, mileage_km: { min: 0, max: 1000000 }, engine_cc: { min: 500, max: 8000 }, power_hp: { min: 20, max: 1200 } },
  dataset: { total_listings: 10, total_snapshots: 20, start_date: '2026-10-01', end_date: '2026-12-01', collection_days: ['2026-10-01', '2026-12-01'], sources: [{ source: 'autovit', count: 10 }] },
  report: null, database: { available: true, message: '' },
};
export const prediction: Prediction = {
  price_eur: 12345, interval: { low_eur: 11345, high_eur: 13345, method: 'global_mae', available: true },
  model: metadata.model,
  input: { make: 'Volkswagen', model_family: 'Golf', year: 2019, mileage_km: 180000, fuel: 'diesel', region: 'Cluj', seller_type: 'PrivateSeller', vat: 'no', engine_cc: null, power_hp: null, allow_unknown_categories: false },
  warnings: [],
};
