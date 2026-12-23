import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import { MotionConfig } from 'framer-motion';
import { AlertTriangle, Menu } from 'lucide-react';
import ChatWorkspace from './components/ChatWorkspace';
import DataSourceWizard from './components/DataSourceWizard';
import Login from './components/Login';
import PreviewModal from './components/PreviewModal';
import SettingsModal from './components/SettingsModal';
import Sidebar from './components/Sidebar';
import { request } from './lib/api';
import { loadSettings, resolveTheme, saveSettings } from './lib/settings';

// The chart library is large, so it is loaded when somebody opens the charts.
const ArtifactPanel = lazy(() => import('./components/ArtifactPanel'));

const isPhone = () => window.innerWidth < 900;

export default function App() {
  const [session, setSession] = useState(null); // what this visitor may do
  const [sources, setSources] = useState([]);
  const [notice, setNotice] = useState(null); // a problem in the settings of the server
  const [failure, setFailure] = useState(null); // the server cannot be reached, or an action did not work

  const [conversation, setConversation] = useState(0);
  const [charts, setCharts] = useState(null);
  const [open, setOpen] = useState(null); // "wizard", "preferences" or a database
  const [menu, setMenu] = useState(() => !isPhone());

  const [settings, setSettings] = useState(loadSettings);
  const [theme, setTheme] = useState(() => resolveTheme(settings.theme));

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  useEffect(() => {
    if (settings.theme !== 'system') return undefined;
    const light = window.matchMedia?.('(prefers-color-scheme: light)');
    const follow = () => setTheme(resolveTheme('system'));
    light?.addEventListener('change', follow);
    return () => light?.removeEventListener('change', follow);
  }, [settings.theme]);

  const changeSettings = (next) => {
    setSettings(next);
    setTheme(resolveTheme(next.theme));
    saveSettings(next);
  };

  // The session comes first: it brings the cookie that all other requests need.
  const load = useCallback(async () => {
    try {
      const who = await request('/api/session');
      if (who.access !== 'locked') {
        const list = await request('/api/sources');
        setSources(list.sources);
        setNotice(list.notice);
      }
      setSession(who);
      setFailure(null);
    } catch (error) {
      setFailure(error.message);
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the state is set after the server has answered
    load();
  }, [load]);

  const newAnalysis = () => {
    setCharts(null);
    setConversation((n) => n + 1);
  };

  const act = async (path, options) => {
    try {
      await request(path, options);
      await load();
    } catch (error) {
      setFailure(error.message);
    }
  };

  const logout = async () => {
    await act('/api/logout', { method: 'POST' });
    setSession({ access: 'locked', can_connect: false, password_needed: true });
    newAnalysis();
  };

  if (session?.access === 'locked') return <Login onLogin={load} />;

  // On a phone, the menu lies above the page and closes after every choice.
  const fromMenu = (action) => (...args) => {
    if (isPhone()) setMenu(false);
    action(...args);
  };
  const problem = failure ?? notice;

  return (
    <MotionConfig reducedMotion="user">
      <div className="app-container">
        {menu && session && (
          <>
            <button className="menu-shade" aria-label="Close menu" tabIndex={-1} onClick={() => setMenu(false)} />
            <Sidebar
              sources={sources}
              session={session}
              onNewAnalysis={fromMenu(newAnalysis)}
              onConnect={fromMenu(() => setOpen('wizard'))}
              onOpenSource={fromMenu(setOpen)}
              onDisconnect={(name) => act(`/api/sources/${encodeURIComponent(name)}`, { method: 'DELETE' })}
              onPreferences={fromMenu(() => setOpen('preferences'))}
              onLogout={logout}
              onClose={() => setMenu(false)}
            />
          </>
        )}

        <main className="main-content">
          <header className="top-bar">
            {!menu && <button className="icon-button framed" onClick={() => setMenu(true)} aria-label="Open menu"><Menu size={18} /></button>}
            {sources.length > 0 && (
              <span className="connection">
                <span className={`dot ${sources.some((s) => s.problem) ? 'bad' : ''}`} />
                {sources.length === 1 ? sources[0].name : `${sources.length} databases connected`}
              </span>
            )}
          </header>
          {problem && (
            <div className="notice" role="alert">
              <AlertTriangle size={16} /> <span>{problem}</span>
              {failure && <button className="link-button" onClick={load}>Try again</button>}
            </div>
          )}
          <ChatWorkspace key={conversation} sources={sources} showSteps={settings.steps} onShowCharts={setCharts} onLocked={load} />
        </main>

        {charts && <Suspense fallback={null}><ArtifactPanel data={charts} theme={theme} onClose={() => setCharts(null)} /></Suspense>}
        {open === 'wizard' && <DataSourceWizard onClose={() => setOpen(null)} onConnected={load} />}
        {open === 'preferences' && <SettingsModal settings={settings} onChange={changeSettings} onClose={() => setOpen(null)} />}
        {open?.name && <PreviewModal source={open} onClose={() => setOpen(null)} />}
      </div>
    </MotionConfig>
  );
}
