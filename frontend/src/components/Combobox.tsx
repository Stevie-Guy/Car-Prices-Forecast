import { useId, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { normalize } from '../form';
import { Icon } from './Icon';

const MAX_SHOWN = 300;
const alphabetical = new Intl.Collator('ro', { sensitivity: 'base' });

interface Props {
  id: string;
  label: string;
  value: string;
  options: string[];
  onChange: (value: string) => void;
  placeholder?: string;
  error?: string;
  hint?: string;
  required?: boolean;
  allowCustom?: boolean;
  disabled?: boolean;
  /** Opțional: o iconiță afișată lângă fiecare opțiune și lângă valoarea aleasă. */
  icon?: (value: string) => ReactNode;
}
export function Combobox({ id, label, value, options, onChange, placeholder = 'Caută sau scrie…', error, hint, required, allowCustom = true, disabled, icon }: Props) {
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [query, setQuery] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const sorted = useMemo(() => [...options].sort(alphabetical.compare), [options]);
  const filtered = useMemo(() => sorted.filter(option => normalize(option).includes(normalize(query ?? ''))).slice(0, MAX_SHOWN), [sorted, query]);
  const showCustom = allowCustom && value.trim() !== '' && !options.some(option => normalize(option) === normalize(value));
  const count = filtered.length + (showCustom ? 1 : 0);
  function select(index: number) {
    if (index < 0) return;
    if (index < filtered.length) onChange(filtered[index]);
    else if (showCustom) onChange(value.trim());
    setOpen(false); setActive(-1); setQuery(null);
  }
  function move(index: number) {
    const next = Math.max(0, Math.min(count - 1, index));
    setActive(next);
    requestAnimationFrame(() => document.getElementById(`${listId}-${next}`)?.scrollIntoView?.({ block: 'nearest' }));
  }
  return <div className="field combobox" ref={root} onBlur={event => {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) { setOpen(false); setActive(-1); setQuery(null); }
  }}>
    <label htmlFor={id}>{label}{required && <span className="sr-only"> (obligatoriu)</span>}</label>
    <div className={`input-wrap ${error ? 'invalid' : ''} ${icon && value.trim() ? 'has-icon' : ''}`}>
      {icon && value.trim() && <span className="combo-icon">{icon(value)}</span>}
      <input id={id} role="combobox" autoComplete="off" aria-autocomplete="list" aria-expanded={open} aria-controls={open ? listId : undefined}
        aria-activedescendant={open && active >= 0 ? `${listId}-${active}` : undefined}
        aria-required={required} aria-invalid={!!error} aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
        value={value} placeholder={placeholder} disabled={disabled}
        onFocus={() => { setQuery(null); setOpen(true); }}
        onChange={event => { onChange(event.target.value); setQuery(event.target.value); setOpen(true); setActive(-1); }}
        onKeyDown={event => {
          if (event.key === 'ArrowDown') { event.preventDefault(); setOpen(true); move(active + 1); }
          else if (event.key === 'ArrowUp') { event.preventDefault(); setOpen(true); move(active < 0 ? count - 1 : active - 1); }
          else if (event.key === 'Enter' && open && active >= 0) { event.preventDefault(); select(active); }
          else if (event.key === 'Escape') { event.preventDefault(); setOpen(false); setActive(-1); }
          else if (event.key === 'Tab') { setOpen(false); setActive(-1); }
        }} />
      <Icon name="chevron" size={17} />
    </div>
    {open && <ul id={listId} role="listbox" aria-label={label} className="combo-list">
      {filtered.map((option, index) => <li key={option} id={`${listId}-${index}`} role="option" aria-selected={active === index}
        className={active === index ? 'active' : ''} onPointerDown={event => { event.preventDefault(); select(index); }} onPointerMove={() => setActive(index)}>
        <span className="combo-option">{icon?.(option)}<span>{option}</span></span>{normalize(value) === normalize(option) && <Icon name="check" size={15} />}
      </li>)}
      {showCustom && <li id={`${listId}-${filtered.length}`} role="option" aria-selected={active === filtered.length}
        className={`custom-option ${active === filtered.length ? 'active' : ''}`} onPointerDown={event => { event.preventDefault(); select(filtered.length); }}>
        Folosește „{value.trim()}” <small>Valoare introdusă manual</small>
      </li>}
      {!count && <li className="combo-empty" role="presentation">{options.length ? 'Nicio opțiune găsită.' : 'Nu sunt opțiuni disponibile.'}{allowCustom && ' Poți introduce o valoare manual.'}</li>}
      {options.length > MAX_SHOWN && !query && <li className="combo-empty" role="presentation">Scrie pentru a restrânge lista.</li>}
    </ul>}
    {error ? <p className="field-error" id={`${id}-error`}>{error}</p> : hint && <p className="field-hint" id={`${id}-hint`}>{hint}</p>}
  </div>;
}
