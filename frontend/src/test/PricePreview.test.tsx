import { act, render } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PricePreview } from '../components/PricePreview';

describe('price preview animation', () => {
  afterEach(() => vi.unstubAllGlobals());

  function driveFrames() {
    const callbacks: FrameRequestCallback[] = [];
    vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => callbacks.push(cb));
    vi.stubGlobal('cancelAnimationFrame', () => undefined);
    return (timestamp: number) => act(() => { callbacks.splice(0).forEach(cb => cb(timestamp)); });
  }

  it('types the form field by field, then glides to the price, even if the first frame is stamped before the start', () => {
    const frame = driveFrames();
    // Fixed clock during mount: on a busy machine a slow render would shift the animation's start.
    const start = 1000;
    const clock = vi.spyOn(performance, 'now').mockReturnValue(start);
    const { container } = render(<PricePreview />);
    clock.mockRestore();
    const preview = () => container.querySelector('.price-preview')!;
    const values = () => [...container.querySelectorAll('.sketch-value')].map(el => el.textContent);
    const price = () => Number(container.querySelector('.preview-price')!.firstChild!.textContent!.replace(/\./g, ''));
    frame(start - 5);  // rAF timestamps can precede performance.now() at mount
    expect(preview().className).toContain('phase-fill');
    expect(values()).toEqual(['', '', '', '', '', '']);
    frame(start + 200);  // halfway through typing the make
    expect(values()[0]!.length).toBeGreaterThan(0);
    expect('Volkswagen'.startsWith(values()[0]!)).toBe(true);
    expect(values()[1]).toBe('');
    frame(start + 3800);  // every field filled, the button is pressed
    expect(preview().className).toContain('phase-press');
    expect(values().slice(1)).toEqual(['Golf', '2019', '150.000 km', 'Motorină', '150 CP']);
    // From the previous example (Logan, 4.400) to the Golf: only forward, never random.
    let previous = 4400;
    for (const at of [4200, 4700, 5200, 5700, 6400]) {
      frame(start + at);
      expect(preview().className).toContain('phase-move');
      expect(price()).toBeGreaterThanOrEqual(previous);
      expect(price()).toBeLessThanOrEqual(13900);
      previous = price();
    }
    frame(start + 7500);
    expect(preview().className).toContain('settled');
    expect(price()).toBe(13900);
    frame(start + 9900 * 4 + 7500);  // cycles keep going through the examples
    expect(values()[0]).toMatch(/Dacia$/);  // after the brand mark (initials until the logos load)
    expect(values()[1]).toBe('Logan');
    expect(price()).toBe(4400);
  });

  it('stays still when the user prefers reduced motion', () => {
    const frame = driveFrames();
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('reduce') }));
    const { container } = render(<PricePreview />);
    frame(performance.now() + 1000);
    expect(container.querySelector('.price-preview')!.className).toContain('settled');
    expect(container.textContent).toContain('13.900');
    expect(container.textContent).toContain('Golf');
  });
});
