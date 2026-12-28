import { describe, expect, it } from 'vitest';
import { compatibleModel, emptyForm, modelsFor, normalize, parseInteger, toInput, validateForm } from '../form';
import { metadata } from './fixtures';
const filled = { ...emptyForm, make: ' Volkswagen ', model_family: 'Golf', year: '2019', mileage_km: '180.000', fuel: 'petrol-cng', engine_cc: '1.398', power_hp: '110' };
describe('Romanian form semantics', () => {
  it('parses exact integers and Romanian thousands separators without treating empty as zero', () => {
    expect(parseInteger('180.000')).toBe(180000); expect(parseInteger('180 000')).toBe(180000);
    expect(parseInteger('0')).toBe(0);
    for (const value of ['', ' ', '-1', '10,5', 'abc', '1e5', 'Infinity']) expect(parseInteger(value)).toBeNull();
  });
  it('sends no region, seller or VAT, and passes the chosen model', () => {
    expect(validateForm(filled, metadata.limits)).toEqual({});
    const input = toInput(filled, false, 'Alt model');
    expect(input).toMatchObject({ make: 'Volkswagen', fuel: 'petrol-cng', engine_cc: 1398, power_hp: 110, mileage_km: 180000, model_name: 'Alt model', allow_unknown_categories: false });
    for (const field of ['region', 'seller_type', 'vat']) expect(input).not.toHaveProperty(field);
  });
  it('requires power and engine size, except engine size for electric cars', () => {
    const errors = validateForm({ ...filled, engine_cc: '', power_hp: '' }, metadata.limits);
    expect(Object.keys(errors).sort()).toEqual(['engine_cc', 'power_hp']);
    expect(validateForm({ ...filled, fuel: 'electric', engine_cc: '' }, metadata.limits)).toEqual({});
    expect(validateForm({ ...filled, fuel: 'electric', engine_cc: '', power_hp: '' }, metadata.limits)).toHaveProperty('power_hp');
  });
  it('enforces the model reference year, mileage boundaries and nonzero engine', () => {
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
