export interface Categories {
  make: string[];
  model_family: string[];
  fuel: string[];
  region: string[];
  seller_type: string[];
  vat: string[];
  models_by_make: Record<string, string[]>;
}
export interface ModelStatus {
  available: boolean;
  status: string;
  message: string;
  model_name: string | null;
  current_year: number | null;
  data_period: string | null;
  metrics: Record<string, number> | null;
  models?: ModelOption[];
}
export interface ModelOption { name: string; metrics: Record<string, number>; default: boolean }
export interface Limits {
  year: { min: number; max: number };
  mileage_km: { min: number; max: number };
  engine_cc: { min: number; max: number };
  power_hp: { min: number; max: number };
}
export interface SavedReport {
  unique_listings?: number;
  total_snapshots_used?: number;
  weighting?: string;
  selection?: string;
  best_model?: string;
  test_results?: Record<string, Record<string, number>>;
  cv_results?: Record<string, Record<string, { mean: number; std: number }>>;
}
export interface Metadata {
  model: ModelStatus;
  categories: Categories;
  category_source: 'model' | 'database' | 'mixed' | 'unavailable';
  category_warning: string | null;
  exploration_categories: Categories;
  limits: Limits;
  exploration_limits?: Limits;
  dataset: {
    total_listings: number;
    total_snapshots: number;
    start_date: string | null;
    end_date: string | null;
    collection_days: string[];
    sources: { source: string; count: number }[];
  } | null;
  report: SavedReport | null;
  database: { available: boolean; message: string };
}
export interface PredictInput {
  make: string;
  model_family: string;
  year: number;
  mileage_km: number;
  fuel: string;
  region?: string | null;
  seller_type?: string | null;
  vat?: 'yes' | 'no' | null;
  engine_cc: number | null;
  power_hp: number | null;
  model_name?: string | null;
  allow_unknown_categories: boolean;
}
export interface Prediction {
  price_eur: number;
  interval: { low_eur: number; high_eur: number; method: string; available: boolean };
  model: Pick<ModelStatus, 'model_name' | 'current_year' | 'data_period' | 'metrics'>;
  input: PredictInput;
  warnings: string[];
}
export interface FieldIssue { message: string; suggestions?: string[] }
export interface ApiErrorBody {
  error: { code: string; message: string; fields: Record<string, FieldIssue> };
}
export interface Listing {
  source: string;
  listing_id: string;
  title: string | null;
  make: string | null;
  model_family: string | null;
  year: number | null;
  mileage_km: number | null;
  fuel: string | null;
  region: string | null;
  seller_type: string | null;
  engine_cc: number | null;
  power_hp: number | null;
  vat: string | null;
  price_eur: number;
  scraped_at: string;
  url?: string | null;
  history?: { date: string; price_eur: number }[];
}
export interface Policy {
  min_price_eur: number;
  max_price_eur: number;
  ron_per_eur: number;
  daily_rule: string;
  population: string;
  notes: string[];
}
export interface DailyPoint { date: string; median_price_eur: number; listing_count: number }
/** Prețurile unui an de fabricație în ultima colectare; `low`–`high` cuprinde 80% dintre anunțuri. */
export interface YearPoint { year: number; median_price_eur: number; listing_count: number; low_eur: number; high_eur: number }
export interface Exploration {
  items: Listing[];
  total: number;
  page: number;
  page_size: number;
  series: DailyPoint[];
  trend?: ModelTrend | null;
  policy: Policy;
}
export interface ModelTrend {
  make: string;
  model_family: string;
  total: number;
  series: DailyPoint[];
  /** Prețul aceluiași fel de mașină în timp; null când sunt prea puține anunțuri. */
  adjusted_series: DailyPoint[] | null;
  /** Schimbarea până în ultima zi, măsurată din fiecare zi anterioară. */
  changes?: { date: string; change_pct: number; margin_pct: number; clear: boolean }[];
  change_eur: number | null;
  change_pct: number | null;
  margin_pct: number | null;
  variation_pct: number | null;
  clear: boolean;
  same_cars: { count: number; cheaper: number; dearer: number } | null;
  typical_low_eur: number;
  typical_high_eur: number;
  median_year: number;
  /** Doar în `explore`; anii cu puține anunțuri lipsesc. */
  by_year?: YearPoint[];
  median_mileage_km: number | null;
  median_power_hp: number | null;
  reliable: boolean;
}
export type TrendOrder = 'name' | 'variation' | 'down' | 'up';
export interface TrendRanking { items: ModelTrend[]; total: number; page: number; min_listings: number; market_change_pct: number | null }
export interface ListingDetail {
  listing: Listing;
  history: { date: string; scraped_at: string; price_eur: number }[];
  policy: Policy;
}
