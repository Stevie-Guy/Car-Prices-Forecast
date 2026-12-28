import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import App from '../App';
import { api } from '../api';
import { metadata } from './fixtures';
describe('navigation', () => {
  it('keeps the current view when the skip link changes the hash to main', async () => {
    window.location.hash = '#exploreaza';
    vi.spyOn(api, 'metadata').mockResolvedValue(metadata);
    vi.spyOn(api, 'explore').mockImplementation(() => new Promise(() => {}));
    render(<App />);
    await screen.findByRole('heading', { name: 'Privește prețul în context.' });
    fireEvent.click(screen.getByRole('link', { name: 'Sari la conținut' }));
    window.location.hash = '#main'; fireEvent(window, new HashChangeEvent('hashchange'));
    expect(screen.getByRole('heading', { name: 'Privește prețul în context.' })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Explorează datele' }).getAttribute('aria-current')).toBe('page');
    window.location.hash = '';
  });
});
