import type { Categories, FieldIssue, Limits, PredictInput } from './types';

// Județul, tipul vânzătorului și TVA-ul lipsesc intenționat: pe anunțuri de test schimbă eroarea cu ~60 EUR.
export interface CarForm {
  make: string; model_family: string; year: string; mileage_km: string; fuel: string; engine_cc: string; power_hp: string;
}
export type FormField = keyof CarForm;
export type FormErrors = Partial<Record<FormField, FieldIssue>>;
export const emptyForm: CarForm = { make: '', model_family: '', year: '', mileage_km: '', fuel: '', engine_cc: '', power_hp: '' };
export const normalize = (value: string) => value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('ro-RO').trim();
export function parseInteger(value: string): number | null {
  // Dots and spaces are Romanian thousands separators, not decimal fractions.
  const text = value.trim().replace(/[.\s\u00a0\u202f]/g, '');
  return /^\d+$/.test(text) && Number.isSafeInteger(Number(text)) ? Number(text) : null;
}
export function compatibleModel(make: string, model: string, categories: Categories): string {
  const key = Object.keys(categories.models_by_make).find(key => normalize(key) === normalize(make));
  return key && categories.models_by_make[key].some(value => normalize(value) === normalize(model)) ? model : '';
}
export function modelsFor(make: string, categories: Categories): string[] {
  if (!make.trim()) return categories.model_family;
  const key = Object.keys(categories.models_by_make).find(key => normalize(key) === normalize(make));
  return key ? categories.models_by_make[key] : [];
}
/** Electricele nu au cilindree; pentru restul, capacitatea și puterea sunt obligatorii. */
export const engineOptional = (fuel: string) => fuel === 'electric';
export function validateForm(form: CarForm, limits: Limits): FormErrors {
  const errors: FormErrors = {};
  for (const field of ['make', 'model_family', 'fuel'] as const) {
    if (!form[field].trim()) errors[field] = { message: 'Completează acest câmp.' };
    else if (form[field].trim().length > 100) errors[field] = { message: 'Folosește cel mult 100 de caractere.' };
  }
  for (const field of ['year', 'mileage_km', 'engine_cc', 'power_hp'] as const) {
    if (field === 'engine_cc' && engineOptional(form.fuel) && !form[field].trim()) continue;
    if (!form[field].trim()) { errors[field] = { message: 'Completează acest câmp.' }; continue; }
    const val = parseInteger(form[field]);
    const range = limits[field];
    if (val === null) errors[field] = { message: 'Introdu un număr întreg, folosind doar cifre (ex. 180000).' };
    else if (val < range.min || val > range.max) errors[field] = { message: `Alege o valoare între ${range.min.toLocaleString('ro-RO')} și ${range.max.toLocaleString('ro-RO')}.` };
  }
  return errors;
}
export function toInput(form: CarForm, allowUnknown: boolean, modelName: string | null = null): PredictInput {
  return {
    make: form.make.trim(), model_family: form.model_family.trim(), year: parseInteger(form.year)!,
    mileage_km: parseInteger(form.mileage_km)!, fuel: form.fuel.trim(), engine_cc: parseInteger(form.engine_cc),
    power_hp: parseInteger(form.power_hp), model_name: modelName, allow_unknown_categories: allowUnknown,
  };
}
