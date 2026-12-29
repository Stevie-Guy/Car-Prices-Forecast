// Isolated fixtures. Never imported by production components.
import type { Metadata, ModelTrend, Prediction } from '../types';
export const metadata: Metadata = {
  model: { available: true, status: 'ready', message: '', model_name: 'Test model', current_year: 2026, data_period: 'octombrie–decembrie 2026', metrics: { MAE_EUR: 1000 },
    models: [{ name: 'Test model', metrics: { MAE_EUR: 1000 }, default: true }, { name: 'Alt model', metrics: { MAE_EUR: 2000 }, default: false }] },
  categories: { make: ['Dacia', 'Volkswagen'], model_family: ['Duster', 'Golf'], fuel: ['diesel', 'petrol', 'petrol-cng'], region: ['Bucuresti', 'Cluj'], seller_type: ['PrivateSeller', 'CrosslistedSeller'], vat: ['yes', 'no'], models_by_make: { Dacia: ['Duster'], Volkswagen: ['Golf'] } },
  exploration_categories: { make: [], model_family: [], fuel: [], region: [], seller_type: [], vat: [], models_by_make: {} },
  category_source: 'model', category_warning: null,
  limits: { year: { min: 1990, max: 2026 }, mileage_km: { min: 0, max: 1000000 }, engine_cc: { min: 500, max: 8000 }, power_hp: { min: 20, max: 1200 } },
  dataset: { total_listings: 10, total_snapshots: 20, start_date: '2026-10-01', end_date: '2026-12-01', collection_days: ['2026-10-01', '2026-12-01'], sources: [{ source: 'autovit', count: 10 }] },
  report: null, database: { available: true, message: '' },
};
export const prediction: Prediction = {
  price_eur: 12345, interval: { low_eur: 11345, high_eur: 13345, method: 'global_mae', available: true },
  model: { model_name: 'Test model', current_year: 2026, data_period: null, metrics: { MAE_EUR: 1000 } },
  input: { make: 'Volkswagen', model_family: 'Golf', year: 2019, mileage_km: 180000, fuel: 'diesel', engine_cc: 1968, power_hp: 150, allow_unknown_categories: false },
  warnings: [],
};
export const trend: ModelTrend = {
  make: 'Dacia', model_family: 'Duster', total: 300,
  series: [{ date: '2026-11-01', median_price_eur: 10000, listing_count: 150 }, { date: '2026-12-01', median_price_eur: 9500, listing_count: 150 }],
  adjusted_series: [{ date: '2026-11-01', median_price_eur: 10000, listing_count: 150 }, { date: '2026-12-01', median_price_eur: 9500, listing_count: 150 }],
  margin_pct: 1.2, clear: true, same_cars: { count: 100, cheaper: 40, dearer: 2 },
  change_eur: -500, change_pct: -5, variation_pct: 5.3, typical_low_eur: 7000, typical_high_eur: 12000,
  median_year: 2017, median_mileage_km: 120000, median_power_hp: 115, reliable: true,
};
