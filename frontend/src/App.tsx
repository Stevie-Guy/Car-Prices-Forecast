import { useCallback, useEffect, useRef, useState } from 'react';
import { api, errorMessage, isAborted } from './api';
import { period } from './format';
import type { Metadata } from './types';
import { DataContext } from './components/DataContext';
import { Estimator } from './components/Estimator';
import { Explorer } from './components/Explorer';
import { Icon } from './components/Icon';

type View = 'estimate' | 'explore';
const initialView = (): View => window.location.hash === '#exploreaza' ? 'explore' : 'estimate';
export default function App() {
  const [view, setView] = useState<View>(initialView);
  const [metadata, setMetadata] = useState<Metadata | null>(null);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const loadMetadata = useCallback(() => {
    controller.current?.abort(); const requestController = new AbortController(); controller.current = requestController;
    const version = ++generation.current;
    setLoading(true); setFailure(null);
    api.metadata(requestController.signal).then(result => { if (version === generation.current) setMetadata(result); }).catch(error => { if (!isAborted(error) && version === generation.current) { setFailure(errorMessage(error)); setMetadata(null); } }).finally(() => { if (version === generation.current) setLoading(false); });
  }, []);
  useEffect(() => { loadMetadata(); return () => { generation.current++; controller.current?.abort(); }; }, [loadMetadata]);
  useEffect(() => {
    const onHash = () => {
      if (window.location.hash === '#estimeaza') setView('estimate');
      else if (window.location.hash === '#exploreaza') setView('explore');
    };
    window.addEventListener('hashchange', onHash); return () => window.removeEventListener('hashchange', onHash);
  }, []);
  function navigate(next: View) {
    setView(next); window.location.hash = next === 'estimate' ? 'estimeaza' : 'exploreaza';
  }
  return <>
    <a className="skip-link" href="#main">Sari la conținut</a>
    <header className="site-header"><div className="header-inner"><a href="#estimeaza" className="brand" onClick={() => setView('estimate')} aria-label="Reper Auto — estimator"><span className="monogram" aria-hidden="true">r<span>.</span></span><span>reper<span className="brand-light">auto</span><small>PREȚURI AUTO, ÎN CONTEXT</small></span></a>
      <nav aria-label="Navigare principală"><a href="#estimeaza" aria-current={view === 'estimate' ? 'page' : undefined} onClick={() => setView('estimate')}><Icon name="car" size={17} />Estimează prețul</a><a href="#exploreaza" aria-current={view === 'explore' ? 'page' : undefined} onClick={() => setView('explore')}><Icon name="chart" size={17} />Explorează datele</a></nav>
      <span className="dataset-pill"><Icon name="calendar" size={14} /><span>{loading ? 'Se încarcă perioada…' : metadata?.dataset ? period(metadata.dataset.start_date, metadata.dataset.end_date) : 'Perioadă indisponibilă'}</span></span>
    </div></header>
    <main id="main" className="app-main"><div hidden={view !== 'estimate'}><Estimator metadata={metadata} metadataLoading={loading} metadataError={failure} onRetry={loadMetadata} onExplore={() => navigate('explore')} /></div>
      {view === 'explore' && <><Explorer metadata={metadata} onRetryMetadata={loadMetadata} />{failure && <div className="notice notice-warm" role="status"><Icon name="info" /><div><strong>Opțiunile filtrelor nu sunt disponibile.</strong><p>{failure} Poți introduce filtrele manual; rezultatele vin direct din API.</p></div><button className="button button-small button-white" onClick={loadMetadata}>Reîncearcă</button></div>}</>}
      <DataContext metadata={metadata} />
    </main>
    <footer className="site-footer"><div><span className="footer-brand">reper<span>auto</span></span><p>Un reper informat. Decizia îți aparține.</p></div><p>Proiect universitar · Piața auto second-hand din România<br />Prețuri cerute din date colectate, nu cotații live.</p></footer>
  </>;
}
