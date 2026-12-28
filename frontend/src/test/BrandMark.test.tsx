import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { BRAND_LOGOS } from '../brandLogos';
import { BrandMark } from '../components/BrandMark';
const logos = new Map([['bmw', BRAND_LOGOS.BMW], ['mercedes-benz', BRAND_LOGOS['Mercedes-Benz']]].map(([k, v]) => [k as string, v as typeof BRAND_LOGOS.BMW]));
describe('brand logos', () => {
  it('has a logo for the most common makes, including the hand-drawn Mercedes star', () => {
    for (const make of ['BMW', 'Volkswagen', 'Audi', 'Dacia', 'Mercedes-Benz', 'Skoda', 'Ford']) expect(BRAND_LOGOS[make], make).toBeTruthy();
  });
  it('shows the logo case-insensitively and falls back to initials', () => {
    const { container, rerender } = render(<BrandMark make="bmw" logos={logos} />);
    expect(container.querySelector('path')?.getAttribute('d')).toBe(BRAND_LOGOS.BMW.path);
    rerender(<BrandMark make="Land Rover" logos={logos} />);
    expect(container.textContent).toBe('LR');
    rerender(<BrandMark make="  " logos={logos} />);
    expect(container.innerHTML).toBe('');
  });
});
