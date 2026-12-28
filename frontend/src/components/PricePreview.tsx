import { useEffect, useState } from 'react';
import { number } from '../format';
import { BrandMark, useBrandLogos } from './BrandMark';

/** Exemple ilustrative, apropiate de estimările modelului; nu sunt estimări live.
 * Ordinea ține salturile între prețuri rezonabile, ca mișcarea să pară firească. */
const EXAMPLES = [
  { make: 'Volkswagen', model: 'Golf', year: '2019', km: '150.000 km', fuel: 'Motorină', power: '150 CP', price: 13900 },
  { make: 'Toyota', model: 'RAV4', year: '2020', km: '110.000 km', fuel: 'Hibrid', power: '218 CP', price: 24600 },
  { make: 'BMW', model: 'X5', year: '2021', km: '90.000 km', fuel: 'Motorină', power: '286 CP', price: 45200 },
  { make: 'Skoda', model: 'Octavia', year: '2017', km: '190.000 km', fuel: 'Motorină', power: '150 CP', price: 10900 },
  { make: 'Dacia', model: 'Logan', year: '2015', km: '180.000 km', fuel: 'Benzină', power: '90 CP', price: 4400 },
];
type Example = typeof EXAMPLES[number];
const FIELDS: { key: keyof Omit<Example, 'price'>; label: string }[] = [
  { key: 'make', label: 'Marcă' }, { key: 'model', label: 'Model' },
  { key: 'year', label: 'An' }, { key: 'km', label: 'Kilometraj' },
  { key: 'fuel', label: 'Combustibil' }, { key: 'power', label: 'Putere' },
];
const SCALE_MAX = 50000;
/** Un ciclu: câmpurile se completează pe rând, butonul se apasă, cursorul alunecă spre preț, prețul rămâne afișat. */
const FIELD_MS = 600, TYPE_MS = 420, PRESS_MS = 500, MOVE_MS = 2400, HOLD_MS = 3400;
const FILL_MS = FIELDS.length * FIELD_MS;
const CYCLE_MS = FILL_MS + PRESS_MS + MOVE_MS + HOLD_MS;
const BAND = 0.16; // lățimea benzii în jurul prețului, doar vizual

const position = (price: number) => Math.min(0.94, Math.max(0.06, price / SCALE_MAX));
/** Pornește și oprește lin, ca un ac indicator, fără salturi. */
const easeInOut = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

type Phase = 'fill' | 'press' | 'move' | 'hold';
type Frame = { index: number; typed: number[]; active: number; phase: Phase; pos: number; price: number };

function frameAt(elapsed: number): Frame {
  const cycle = Math.floor(elapsed / CYCLE_MS), t = elapsed % CYCLE_MS;
  const index = cycle % EXAMPLES.length, example = EXAMPLES[index];
  const previous = EXAMPLES[(index + EXAMPLES.length - 1) % EXAMPLES.length].price;
  const full = FIELDS.map(field => example[field.key].length);
  if (t < FILL_MS) {
    const active = Math.floor(t / FIELD_MS), progress = Math.min(1, (t - active * FIELD_MS) / TYPE_MS);
    const typed = full.map((length, j) => (j < active ? length : j > active ? 0 : Math.ceil(length * progress)));
    return { index, typed, active, phase: 'fill', pos: position(previous), price: previous };
  }
  if (t < FILL_MS + PRESS_MS) return { index, typed: full, active: -1, phase: 'press', pos: position(previous), price: previous };
  if (t < FILL_MS + PRESS_MS + MOVE_MS) {
    // Prețul afișat urmează cursorul, deci cifrele și scala spun mereu același lucru.
    const k = easeInOut((t - FILL_MS - PRESS_MS) / MOVE_MS), price = previous + (example.price - previous) * k;
    return { index, typed: full, active: -1, phase: 'move', pos: position(price), price: Math.round(price / 100) * 100 };
  }
  return { index, typed: full, active: -1, phase: 'hold', pos: position(example.price), price: example.price };
}

/** Fără animație: primul exemplu, completat și estimat. */
const STATIC = frameAt(CYCLE_MS - 1);
const STATUS: Record<Phase, string> = { fill: 'Se completează…', press: 'Se trimit datele…', move: 'Se estimează…', hold: 'Estimat' };

/** Animație decorativă pentru cardul „Vezi prețul unei mașini”: un formular se completează singur, apoi prețul se estimează. */
export function PricePreview() {
  const [frame, setFrame] = useState<Frame>(STATIC);
  const logos = useBrandLogos();
  useEffect(() => {
    const reduced = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced || typeof window.requestAnimationFrame !== 'function') return;
    let handle = 0;
    const start = performance.now();
    const tick = (now: number) => { setFrame(frameAt(Math.max(0, now - start))); handle = requestAnimationFrame(tick); };
    handle = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(handle);
  }, []);
  const example = EXAMPLES[frame.index], center = position(example.price);
  const makeDone = frame.typed[0] === example.make.length;
  return <div className={`price-preview phase-${frame.phase} ${frame.phase === 'hold' ? 'settled' : 'searching'}`} aria-hidden="true">
    <div className="sketch-form">{FIELDS.map((field, j) => <div key={field.key} className={`sketch-field ${frame.active === j ? 'active' : ''}`}>
      <span className="sketch-label">{field.label}</span>
      <span className="sketch-value">{j === 0 && makeDone && <BrandMark make={example.make} logos={logos} size={14} />}{example[field.key].slice(0, frame.typed[j])}{frame.active === j && <span className="sketch-caret" />}</span>
    </div>)}</div>
    <div className="sketch-button">Calculează prețul</div>
    <div className="preview-row"><div className="preview-price">{number(frame.price)}<span>EUR</span></div><span className="preview-status">{STATUS[frame.phase]}</span></div>
    <div className="scale-track preview-track">
      <span className="scale-band preview-band" style={{ left: `${(center - BAND / 2) * 100}%`, width: `${BAND * 100}%` }} />
      <span className="scale-marker" style={{ left: `${frame.pos * 100}%` }} />
    </div>
    <div className="scale-labels"><span>0 EUR</span><span>50.000+ EUR</span></div>
  </div>;
}
