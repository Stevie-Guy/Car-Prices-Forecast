import { useCallback, useEffect, useRef, useState } from 'react';
import { api, errorMessage, isAborted } from './api';
import { monthRange } from './format';
import { buildHash, splitHash } from './hashQuery';
import type { Listing, Metadata } from './types';
import { Dashboard } from './components/Dashboard';
import { Estimator } from './components/Estimator';
import { Explorer } from './components/Explorer';
import { Icon } from './components/Icon';
import { Logo } from './components/Logo';
import { PhotoCredits } from './components/PhotoCredits';
import { Trends } from './components/Trends';

type View = 'dashboard' | 'estimate' | 'trends' | 'explore' | 'credits';
const HASHES: Record<View, string> = { dashboard: 'dashboard', estimate: 'calculeaza', trends: 'evolutie', explore: 'exploreaza', credits: 'credite-foto' };
function viewFromHash(address: string): View | null {
  const hash = `#${splitHash(address).name}`;
  if (hash === '#calculeaza' || hash === '#estimeaza') return 'estimate';
  if (hash === '#evolutie') return 'trends';
  if (hash === '#exploreaza') return 'explore';
  if (hash === '#credite-foto') return 'credits';
  if (hash === '#dashboard' || hash === '#') return 'dashboard';
  return null;  // ex. #main de la linkul „Sari la conținut”: pagina rămâne aceeași
}

export default function App() {
  const [view, setView] = useState<View>(() => viewFromHash(window.location.hash) ?? 'dashboard');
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
    const onHash = () => { const next = viewFromHash(window.location.hash); if (next) setView(next); };
    window.addEventListener('hashchange', onHash); return () => window.removeEventListener('hashchange', onHash);
  }, []);
  function navigate(next: View, values: Record<string, string> = {}) {
    window.location.hash = buildHash(HASHES[next], values); setView(next); window.scrollTo?.({ top: 0 });
  }
  function exploreModel(make: string, model_family: string) {
    navigate('explore', { make, model_family });
  }
  /** Modelul anunțului, ca la o căutare manuală, cu detaliile anunțului deschise. */
  function openListing({ make, model_family, source, listing_id }: Listing) {
    navigate('explore', { make: make ?? '', model_family: model_family ?? '', anunt: `${source}:${listing_id}` });
  }
  const link = (target: View, icon: 'chart' | 'car' | 'trend' | 'search', text: string) => <a href={`#${HASHES[target]}`} aria-current={view === target ? 'page' : undefined} onClick={() => setView(target)}><Icon name={icon} size={17} />{text}</a>;
  const period = monthRange(metadata?.dataset?.start_date, metadata?.dataset?.end_date);
  return <>
    <a className="skip-link" href="#main">Sari la conținut</a>
    <header className="site-header"><div className="header-inner"><a href="#dashboard" className="brand" onClick={() => setView('dashboard')} aria-label="Boleezi — dashboard"><Logo /></a>
      <nav aria-label="Navigare principală">{link('dashboard', 'chart', 'Dashboard')}{link('estimate', 'car', 'Calculează Prețurile')}{link('trends', 'trend', 'Evoluția Prețurilor')}{link('explore', 'search', 'Explorează Prețurile')}</nav>
    </div></header>
    <main id="main" className="app-main">
      {view === 'dashboard' && <Dashboard onExplore={exploreModel} onCalculate={() => navigate('estimate')} onTrends={() => navigate('trends')} onListing={openListing} />}
      {view === 'trends' && <Trends metadata={metadata} onExplore={exploreModel} />}
      {view === 'credits' && <PhotoCredits />}
      <div hidden={view !== 'estimate'}><Estimator metadata={metadata} metadataLoading={loading} metadataError={failure} onRetry={loadMetadata} onExplore={() => navigate('explore')} /></div>
      {view === 'explore' && <><Explorer metadata={metadata} onRetryMetadata={loadMetadata} />{failure && <div className="notice notice-warm" role="status"><Icon name="info" /><div><strong>Opțiunile filtrelor nu sunt disponibile.</strong><p>{failure} Poți introduce filtrele manual.</p></div><button className="button button-small button-white" onClick={loadMetadata}>Reîncearcă</button></div>}</>}
    </main>
    <footer className="site-footer"><div><span className="footer-brand">boleezi</span><p>Proiect universitar · Piața auto second-hand din România · <a href="#credite-foto" onClick={() => navigate('credits')}>Credite foto</a></p></div><p>Prețuri cerute din anunțuri Autovit și Auto.ro{period ? `, colectate în ${period}` : ''}.</p></footer>
  </>;
}
