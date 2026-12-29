import { fireEvent, render, screen } from '@testing-library/react';
import { existsSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import carImages from '../carImages.json';
import { CarPhoto } from '../components/CarPhoto';
import { PhotoCredits } from '../components/PhotoCredits';

describe('car photos', () => {
  it('has a local file, an author, a license and a source for every photo', () => {
    for (const [name, photo] of Object.entries(carImages)) {
      expect(existsSync(`public/cars/${photo.image}`), name).toBe(true);
      expect(photo.author && photo.license, name).toBeTruthy();
      expect(photo.source_url, name).toMatch(/^https:\/\/commons\.wikimedia\.org\//);
      expect(photo.license_url, name).toMatch(/^(https:\/\/.*)?$/);
    }
  });
  it('shows the photo with its credit and falls back to the silhouette', async () => {
    const { container, rerender } = render(<CarPhoto make="Volkswagen" model="Golf" />);
    expect(await screen.findByText(/^Foto: .+ · CC/)).toBeTruthy();
    expect(container.querySelector('img')!.getAttribute('src')).toBe('/cars/volkswagen-golf.webp');
    fireEvent.error(container.querySelector('img')!);
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('svg')).toBeTruthy();
    rerender(<CarPhoto make="Wartburg" model="353" />);
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('svg')).toBeTruthy();
  });
  it('links every photo to its source on the credits page', async () => {
    render(<PhotoCredits />);
    const link = (await screen.findByText('Volkswagen Golf')).closest('a')!;  // role queries over ~400 links are slow in jsdom
    expect(link.getAttribute('href')).toBe(carImages['Volkswagen|Golf'].source_url);
    expect(document.querySelectorAll('.credits-list li')).toHaveLength(Object.keys(carImages).length);
  });
});
