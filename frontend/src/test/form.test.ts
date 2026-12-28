import { describe, expect, it } from 'vitest';
import { compatibleModel, emptyForm, modelsFor, normalize, parseInteger, toInput, validateForm } from '../form';
import { metadata } from './fixtures';
const filled = { ...emptyForm, make: ' Volkswagen ', model_family: 'Golf', year: '2019', mileage_km: '180.000', fuel: 'petrol-cng', region: 'Cluj', seller_type: 'CrosslistedSeller' };
describe('Romanian form semantics', () => {
  it('parses exact integers and Romanian thousands separators without treating empty as zero', () => {
    expect(parseInteger('180.000')).toBe(180000); expect(parseInteger('180 000')).toBe(180000);
    expect(parseInteger('0')).toBe(0);
    for (const value of ['', ' ', '-1', '10,5', 'abc', '1e5', 'Infinity']) expect(parseInteger(value)).toBeNull();
  });
  it('preserves API categories, sends optional numeric missing values as null and VAT as no', () => {
    expect(validateForm(filled, metadata.limits)).toEqual({});
    expect(toInput(filled, false)).toMatchObject({ make: 'Volkswagen', fuel: 'petrol-cng', seller_type: 'CrosslistedSeller', engine_cc: null, power_hp: null, mileage_km: 180000, vat: 'no', allow_unknown_categories: false });
  });
  it('enforces the model reference year, mileage boundaries and optional nonzero engine', () => {
    expect(Object.keys(validateForm({ ...filled, year: '2027', mileage_km: '1000001', engine_cc: '0', power_hp: '19' }, metadata.limits))).toHaveLength(4);
    expect(validateForm({ ...filled, mileage_km: '0' }, metadata.limits)).toEqual({});
    expect(validateForm({ ...filled, make: 'a'.repeat(101) }, metadata.limits)).toHaveProperty('make');
  });
  it('resets an incompatible model, but keeps a compatible case/diacritic-insensitive model', () => {
    expect(compatibleModel('Dacia', 'Golf', metadata.categories)).toBe('');
    expect(compatibleModel('volkswagen', 'Golf', metadata.categories)).toBe('Golf');
    expect(modelsFor('custom make', metadata.categories)).toEqual([]);
    expect(normalize('București')).toBe('bucuresti');
  });
  it('requires explicit consent only when supplied; never silently replaces a custom category', () => {
    expect(toInput({ ...filled, make: 'Marca proprie' }, true)).toMatchObject({ make: 'Marca proprie', allow_unknown_categories: true });
  });
});
