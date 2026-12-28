import { useCallback, useEffect, useRef, useState } from 'react';
import { api, errorMessage, isAborted } from './api';
import { monthRange } from './format';
import type { Metadata } from './types';
import { Dashboard } from './components/Dashboard';
import { Estimator } from './components/Estimator';
import { Explorer } from './components/Explorer';
import { Icon } from './components/Icon';
import { Logo } from './components/Logo';
import { Trends } from './components/Trends';
import type { TrendSelection } from './components/Trends';

type View = 'dashboard' | 'estimate' | 'trends' | 'explore';
const HASHES: Record<View, string> = { dashboard: 'dashboard', estimate: 'calculeaza', trends: 'evolutie', explore: 'exploreaza' };
function viewFromHash(hash: string): View | null {
  if (hash === '#calculeaza' || hash === '#estimeaza') return 'estimate';
  if (hash === '#evolutie') return 'trends';
  if (hash === '#exploreaza') return 'explore';
  if (hash === '#dashboard' || hash === '') return 'dashboard';
  return null;  // ex. #main de la linkul „Sari la conținut”: pagina rămâne aceeași
}
interface ExploreTarget { make: string; model_family: string; key: number }

export default function App() {
  const [view, setView] = useState<View>(() => viewFromHash(window.location.hash) ?? 'dashboard');
  const [exploreTarget, setExploreTarget] = useState<ExploreTarget | null>(null);
  // Păstrată aici ca „înapoi” din explorare să revină la aceeași marcă.
  const [trendSelection, setTrendSelection] = useState<TrendSelection>({ make: '', order: 'variation' });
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
  function navigate(next: View) {
    setView(next); window.location.hash = HASHES[next]; window.scrollTo?.({ top: 0 });
  }
  function exploreModel(make: string, model_family: string) {
    setExploreTarget({ make, model_family, key: Date.now() }); navigate('explore');
  }
  const link = (target: View, icon: 'chart' | 'car' | 'trend' | 'search', text: string) => <a href={`#${HASHES[target]}`} aria-current={view === target ? 'page' : undefined} onClick={() => { if (target === 'explore') setExploreTarget(null); setView(target); }}><Icon name={icon} size={17} />{text}</a>;
  const period = monthRange(metadata?.dataset?.start_date, metadata?.dataset?.end_date);
  return <>
    <a className="skip-link" href="#main">Sari la conținut</a>
    <header className="site-header"><div className="header-inner"><a href="#dashboard" className="brand" onClick={() => setView('dashboard')} aria-label="Boleezi — dashboard"><Logo /></a>
      <nav aria-label="Navigare principală">{link('dashboard', 'chart', 'Dashboard')}{link('estimate', 'car', 'Calculează Prețurile')}{link('trends', 'trend', 'Evoluția Prețurilor')}{link('explore', 'search', 'Explorează Prețurile')}</nav>
    </div></header>
    <main id="main" className="app-main">
      {view === 'dashboard' && <Dashboard onExplore={exploreModel} onCalculate={() => navigate('estimate')} onTrends={() => navigate('trends')} />}
      {view === 'trends' && <Trends metadata={metadata} selection={trendSelection} onSelect={setTrendSelection} onExplore={exploreModel} />}
      <div hidden={view !== 'estimate'}><Estimator metadata={metadata} metadataLoading={loading} metadataError={failure} onRetry={loadMetadata} onExplore={() => navigate('explore')} /></div>
      {view === 'explore' && <><Explorer key={exploreTarget?.key ?? 'all'} metadata={metadata} onRetryMetadata={loadMetadata} initialFilters={exploreTarget ? { make: exploreTarget.make, model_family: exploreTarget.model_family } : undefined} />{failure && <div className="notice notice-warm" role="status"><Icon name="info" /><div><strong>Opțiunile filtrelor nu sunt disponibile.</strong><p>{failure} Poți introduce filtrele manual.</p></div><button className="button button-small button-white" onClick={loadMetadata}>Reîncearcă</button></div>}</>}
    </main>
    <footer className="site-footer"><div><span className="footer-brand">boleezi</span><p>Proiect universitar · Piața auto second-hand din România</p></div><p>Prețuri cerute din anunțuri Autovit și Auto.ro{period ? `, colectate în ${period}` : ''}.</p></footer>
  </>;
}
