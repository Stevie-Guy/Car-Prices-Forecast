import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiError, errorMessage, isAborted } from '../api';
import { label } from '../format';
import type { Listing } from '../types';
import { Icon } from './Icon';

const SOURCES = ['autovit', 'autoro'];

/** Caută un anunț după ID. ID-ul e unic doar în cadrul unei platforme, deci platforma se alege explicit. */
export function ListingSearch({ onFound }: { onFound: (listing: Listing) => void }) {
  const [source, setSource] = useState(SOURCES[0]);
  const [id, setId] = useState('');
  const [failure, setFailure] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  /** O căutare pornită pentru alte valori nu mai trebuie să deschidă nimic. */
  function cancel() { controller.current?.abort(); setPending(false); setFailure(null); }
  function search(event: FormEvent) {
    event.preventDefault();
    cancel();
    const value = id.replace(/\s/g, '');
    if (!/^\d{1,20}$/.test(value)) { setFailure('Introdu ID-ul anunțului, format doar din cifre.'); return; }
    const current = new AbortController(); controller.current = current;
    setPending(true);
    api.listing(source, value, current.signal)
      .then(result => { if (!current.signal.aborted) onFound(result.listing); })
      .catch(error => {
        if (isAborted(error) || current.signal.aborted) return;
        setPending(false);
        setFailure(error instanceof ApiError && error.status === 404
          ? `Nu avem un anunț ${label(source)} cu ID-ul ${value}. Verifică ID-ul și platforma aleasă.` : errorMessage(error));
      });
  }
  return <section className="panel id-search-panel" aria-labelledby="id-search-title">
    <div className="id-search-intro"><h2 id="id-search-title">Căutare după ID</h2><p>Alege platforma și introdu ID-ul anunțului ca să-i vezi detaliile și istoricul prețului.</p></div>
    <form className="id-search-form" onSubmit={search} noValidate>
      <div className="segmented" role="group" aria-label="Platforma">{SOURCES.map(key => <button key={key} type="button" aria-pressed={source === key} onClick={() => { cancel(); setSource(key); }}>{label(key)}</button>)}</div>
      <div className={`input-wrap${failure ? ' invalid' : ''}`}><input id="listing-id" aria-label="ID-ul anunțului" inputMode="numeric" autoComplete="off" value={id} onChange={event => { cancel(); setId(event.target.value); }} placeholder={source === 'autovit' ? 'ex. 7043392859' : 'ex. 1234567'} aria-invalid={!!failure} aria-describedby={failure ? 'listing-id-error' : undefined} /></div>
      <button className="button button-primary" type="submit" disabled={pending}>{pending ? <span className="spinner" /> : <Icon name="search" size={17} />}{pending ? 'Se caută…' : 'Caută anunțul'}</button>
      {failure && <p role="alert" className="field-error" id="listing-id-error">{failure}</p>}
    </form>
  </section>;
}
