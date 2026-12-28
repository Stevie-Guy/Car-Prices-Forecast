import { useState } from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { Combobox } from '../components/Combobox';
function Example() {
  const [value, setValue] = useState('');
  return <Combobox id="county" label="Județ" options={['Bucuresti', 'Cluj', 'Iasi']} value={value} onChange={setValue} />;
}
describe('accessible searchable combobox', () => {
  it('searches without diacritics and chooses a value using the keyboard', () => {
    render(<Example />); const input = screen.getByRole('combobox', { name: 'Județ' });
    fireEvent.focus(input); fireEvent.change(input, { target: { value: 'cl' } });
    fireEvent.keyDown(input, { key: 'ArrowDown' });
    expect(input.getAttribute('aria-activedescendant')).toBeTruthy();
    fireEvent.keyDown(input, { key: 'Enter' });
    expect((input as HTMLInputElement).value).toBe('Cluj'); expect(input.getAttribute('aria-expanded')).toBe('false');
  });
  it('keeps a custom category instead of silently replacing it and supports Escape', () => {
    render(<Example />); const input = screen.getByRole('combobox');
    fireEvent.change(input, { target: { value: 'Regiune nouă' } });
    expect(screen.getByText('Folosește „Regiune nouă”')).toBeTruthy();
    fireEvent.keyDown(input, { key: 'Escape' });
    expect((input as HTMLInputElement).value).toBe('Regiune nouă'); expect(input.getAttribute('aria-expanded')).toBe('false');
  });
});
