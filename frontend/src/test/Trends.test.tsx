import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { api } from '../api';
import { Trends } from '../components/Trends';
import { metadata, trend } from './fixtures';

const withMakes = { ...metadata, exploration_categories: metadata.categories };
function Page({ onExplore = () => {} }: { onExplore?: (make: string, model: string) => void }) {
  if (!window.location.hash) window.location.hash = '#evolutie?order=name';
  return <Trends metadata={withMakes} onExplore={onExplore} />;
}
it('ranks models, filters by a complete make only and opens a model', async () => {
  const trends = vi.spyOn(api, 'trends').mockResolvedValue({ items: [trend], total: 1, page: 1, min_listings: 30, market_change_pct: -1.9 });
  const onExplore = vi.fn();
  render(<Page onExplore={onExplore} />);
  const lastQuery = () => Object.fromEntries(trends.mock.calls[trends.mock.calls.length - 1][0]);
  expect(await screen.findByText('−500 EUR')).toBeTruthy();
  expect(screen.getByText('−1,9%')).toBeTruthy();
  expect(document.querySelector('.featured-moves')?.textContent).toBe('40 ieftinite2 scumpite58 același preț');
  expect(lastQuery()).toEqual({ order: 'name', limit: '12', page: '1' });
  fireEvent.click(screen.getByRole('button', { name: 'Au scăzut cel mai mult' }));
  await waitFor(() => expect(lastQuery().order).toBe('down'));
  const calls = trends.mock.calls.length;
  fireEvent.change(screen.getByRole('combobox', { name: 'Marcă' }), { target: { value: 'Dac' } });
  expect(trends.mock.calls.length).toBe(calls);
  fireEvent.change(screen.getByRole('combobox', { name: 'Marcă' }), { target: { value: 'dacia' } });
  await waitFor(() => expect(lastQuery()).toEqual({ order: 'down', limit: '12', page: '1', make: 'Dacia' }));
  expect(screen.getByRole('button', { name: 'Toate modelele (A–Z)' })).toBeTruthy();
  fireEvent.click(await screen.findByRole('button', { name: /Dacia Duster/ }));
  expect(onExplore).toHaveBeenCalledWith('Dacia', 'Duster');
});
it('moves between numbered pages and warns when a change rests on few listings', async () => {
  const trends = vi.spyOn(api, 'trends').mockResolvedValue({ items: [{ ...trend, reliable: false }], total: 40, page: 1, min_listings: 30, market_change_pct: -1.9 });
  render(<Page />);
  expect(await screen.findByText(/Puține anunțuri/)).toBeTruthy();
  fireEvent.click(screen.getByRole('link', { name: 'Pagina 4' }));
  await waitFor(() => expect(trends.mock.calls[trends.mock.calls.length - 1][0].get('page')).toBe('4'));
  expect(window.location.hash).toBe('#evolutie?order=name&page=4');
});
it('calls a change within its margin of error stable', async () => {
  vi.spyOn(api, 'trends').mockResolvedValue({ items: [{ ...trend, clear: false }], total: 1, page: 1, min_listings: 30, market_change_pct: null });
  render(<Page />);
  expect(await screen.findAllByText('stabil')).toHaveLength(2);
  expect(screen.queryByText(/5%/)).toBeNull();
});
it('applies a make typed before the list of makes arrives', async () => {
  const trends = vi.spyOn(api, 'trends').mockResolvedValue({ items: [trend], total: 1, page: 1, min_listings: 30, market_change_pct: null });
  const { rerender } = render(<Trends metadata={null} onExplore={() => {}} />);
  fireEvent.change(screen.getByRole('combobox', { name: 'Marcă' }), { target: { value: 'Dacia' } });
  expect(window.location.hash).toBe('');
  rerender(<Trends metadata={withMakes} onExplore={() => {}} />);
  await waitFor(() => expect(trends.mock.calls[trends.mock.calls.length - 1][0].get('make')).toBe('Dacia'));
  expect(window.location.hash).toBe('#evolutie?make=Dacia');
});

it('searches the models of a make by the start of their name, after a short pause', async () => {
  const trends = vi.spyOn(api, 'trends').mockResolvedValue({ items: [trend], total: 1, page: 1, min_listings: 30, market_change_pct: null });
  render(<Page />);
  const lastQuery = () => Object.fromEntries(trends.mock.calls[trends.mock.calls.length - 1][0]);
  await screen.findByText('−500 EUR');
  fireEvent.change(screen.getByRole('combobox', { name: 'Marcă' }), { target: { value: 'dacia' } });
  await waitFor(() => expect(lastQuery()).toEqual({ order: 'name', limit: '12', page: '1', make: 'Dacia' }));
  fireEvent.change(screen.getByRole('searchbox', { name: 'Model' }), { target: { value: ' du ' } });
  await waitFor(() => expect(lastQuery()).toEqual({ order: 'name', limit: '12', page: '1', make: 'Dacia', q: 'du' }));
  expect(screen.getByRole('heading', { level: 2 }).textContent).toBe('Dacia · „du”');
  trends.mockResolvedValue({ items: [], total: 0, page: 1, min_listings: 30, market_change_pct: null });
  fireEvent.change(screen.getByRole('searchbox', { name: 'Model' }), { target: { value: 'xyz' } });
  expect(await screen.findByText('Niciun model Dacia nu începe cu „xyz”.')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Resetează' }));
  await waitFor(() => expect(lastQuery()).toEqual({ order: 'name', limit: '12', page: '1' }));
  expect((screen.getByRole('searchbox', { name: 'Model' }) as HTMLInputElement).value).toBe('');
});
