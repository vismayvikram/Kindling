import React, { useState, useEffect } from 'react';
import Header from './components/Header';
import LandingPage from './components/LandingPage';
import SearchPage from './components/SearchPage';
import PaperPage from './components/PaperPage';
import OrphanBoard from './components/OrphanBoard';
import RepoPage from './components/RepoPage';
import AdoptionBrief from './components/AdoptionBrief';
import InstitutionAudit from './components/InstitutionAudit';
import MethodologyPage from './components/MethodologyPage';
import { isFixturesEnabled } from './data/dataService';

export default function App() {
  // Lens state: 'researcher' | 'contributor'
  const [lens, setLens] = useState(() => localStorage.getItem('kindling_lens') || 'researcher');

  // Theme state: 'light' | 'dark'
  const [theme, setTheme] = useState(() => localStorage.getItem('kindling_theme') || 'light');

  // Client-side hash routing
  const [currentRoute, setCurrentRoute] = useState(() => {
    const hash = window.location.hash.replace(/^#\/?/, '');
    return hash || 'landing';
  });

  // Theme application
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('kindling_theme', theme);
  }, [theme]);

  // Hash listener
  useEffect(() => {
    const handleHashChange = () => {
      const hash = window.location.hash.replace(/^#\/?/, '');
      setCurrentRoute(hash || 'landing');
    };

    window.addEventListener('hashchange', handleHashChange);
    return () => window.removeEventListener('hashchange', handleHashChange);
  }, []);

  const handleNavigate = (route) => {
    window.location.hash = `#/${route}`;
    setCurrentRoute(route);
    window.scrollTo(0, 0);
  };

  const handleSelectLens = (selectedLens) => {
    setLens(selectedLens);
    localStorage.setItem('kindling_lens', selectedLens);
  };

  const handleToggleTheme = () => {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));
  };

  // Route routing parser
  let pageContent = null;
  const route = currentRoute;

  if (route.startsWith('paper/')) {
    const rawDoi = route.slice('paper/'.length);
    const decodedDoi = decodeURIComponent(rawDoi);
    pageContent = (
      <PaperPage
        doi={decodedDoi}
        onNavigateRepo={(repo) => handleNavigate(`repo/${repo}`)}
        onNavigateBrief={(repo) => handleNavigate(`brief/${repo}`)}
        onBack={() => handleNavigate('search')}
        onSwitchLensToContributor={() => handleSelectLens('contributor')}
      />
    );
  } else if (route.startsWith('repo/')) {
    const repoFullName = route.slice('repo/'.length);
    pageContent = (
      <RepoPage
        repoFullName={repoFullName}
        onSelectPaper={(doi) => handleNavigate(`paper/${encodeURIComponent(doi)}`)}
        onNavigateBrief={(repo) => handleNavigate(`brief/${repo}`)}
        onBack={() => handleNavigate(lens === 'contributor' ? 'orphans' : 'search')}
      />
    );
  } else if (route.startsWith('brief/')) {
    const repoFullName = route.slice('brief/'.length);
    pageContent = (
      <AdoptionBrief
        repoFullName={repoFullName}
        onBack={() => handleNavigate('orphans')}
        onNavigatePaper={(doi) => handleNavigate(`paper/${encodeURIComponent(doi)}`)}
      />
    );
  } else if (route.startsWith('orphans')) {
    pageContent = (
      <OrphanBoard
        onNavigateBrief={(repo) => handleNavigate(`brief/${repo}`)}
        onNavigatePaper={(doi) => handleNavigate(`paper/${encodeURIComponent(doi)}`)}
      />
    );
  } else if (route.startsWith('search')) {
    let initialQ = '';
    if (route.includes('?q=')) {
      initialQ = decodeURIComponent(route.split('?q=')[1] || '');
    }
    pageContent = (
      <SearchPage
        initialQuery={initialQ}
        onNavigate={handleNavigate}
      />
    );
  } else if (route === 'audit') {
    pageContent = (
      <InstitutionAudit
        onNavigatePaper={(doi) => handleNavigate(`paper/${encodeURIComponent(doi)}`)}
        onNavigateBrief={(repo) => handleNavigate(`brief/${repo}`)}
      />
    );
  } else if (route === 'methodology') {
    pageContent = (
      <MethodologyPage
        onBack={() => handleNavigate('landing')}
        onNavigatePaper={(doi) => handleNavigate(`paper/${encodeURIComponent(doi)}`)}
      />
    );
  } else {
    // Default to Landing Page (SPEC 8.8)
    pageContent = (
      <LandingPage
        onNavigate={handleNavigate}
        onSelectLens={handleSelectLens}
      />
    );
  }

  return (
    <div className={`kindling-app theme-${theme}`}>
      {/* Fixture Mode Warning Banner if VITE_USE_FIXTURES=1 (STEP 2) */}
      {isFixturesEnabled() && (
        <aside
          style={{
            background: 'var(--color-sheet)',
            borderBottom: '2px solid var(--color-iron)',
            color: 'var(--color-iron)',
            padding: '8px 16px',
            textAlign: 'center',
            fontSize: '12px',
            fontFamily: 'var(--font-display)',
            fontWeight: 600
          }}
          aria-label="Fixture Mode Banner"
        >
          Fixture data mode active (VITE_USE_FIXTURES=1) — not connected to live backend.
        </aside>
      )}

      <Header
        currentRoute={currentRoute}
        onNavigate={handleNavigate}
        lens={lens}
        onSelectLens={handleSelectLens}
        theme={theme}
        onToggleTheme={handleToggleTheme}
      />
      <div className="page-container">
        {pageContent}
      </div>
    </div>
  );
}
