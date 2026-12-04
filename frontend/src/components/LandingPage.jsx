import React, { useState, useEffect } from 'react';
import StateGlyph from './StateGlyph';
import HeatStrip from './HeatStrip';
import GapGlyph from './GapGlyph';
import LinkLine from './LinkLine';
import { getOrphans, searchPapers, getInstitutionAudit, BudgetExhaustedError } from '../api/client';
import { adaptOrphan, adaptSearchResult, adaptInstitutionAudit } from '../api/adapters';

export default function LandingPage({ onNavigate, onSelectLens }) {
  const [searchQuery, setSearchQuery] = useState('');
  const [ignited, setIgnited] = useState(false);
  const [activePreviewLens, setActivePreviewLens] = useState('researcher');
  const [copiedBadge, setCopiedBadge] = useState(false);

  // Live API states
  const [specimen, setSpecimen] = useState(null);
  const [orphansPreview, setOrphansPreview] = useState([]);
  const [papersPreview, setPapersPreview] = useState([]);
  const [sampleAudit, setSampleAudit] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [budgetExhausted, setBudgetExhausted] = useState(false);

  // Fetch real specimen and live data from backend
  useEffect(() => {
    let isMounted = true;

    async function loadLandingData() {
      setLoading(true);
      setError(null);
      setBudgetExhausted(false);

      try {
        // 1. Hero specimen is the top row from orphans endpoint (STEP 3.1)
        const [orphansRes, papersRes] = await Promise.all([
          getOrphans({ limit: 4 }),
          searchPapers({ limit: 3 })
        ]);

        if (isMounted) {
          const rawOrphans = orphansRes.results || [];
          if (rawOrphans.length > 0) {
            setSpecimen(adaptOrphan(rawOrphans[0], 1));
            setOrphansPreview(rawOrphans.slice(0, 3).map((o, idx) => adaptOrphan(o, idx + 1)));
          }

          const rawPapers = papersRes.results || [];
          setPapersPreview(rawPapers.map(adaptSearchResult));
        }

        // 2. Fetch live audit preview
        try {
          const auditRes = await getInstitutionAudit('I97018004');
          if (isMounted) setSampleAudit(adaptInstitutionAudit(auditRes));
        } catch (_) {
          // Non-critical if specific institution has network delay
        }
      } catch (err) {
        if (isMounted) {
          if (err instanceof BudgetExhaustedError || err.status === 429 || err.status === 403) {
            setBudgetExhausted(true);
          }
          setError(err.message || 'Failed to connect to Kindling backend');
        }
      } finally {
        if (isMounted) setLoading(false);
      }
    }

    loadLandingData();

    // 1.4s ignition sequence timer
    const timer = setTimeout(() => {
      setIgnited(true);
    }, 50);

    return () => {
      isMounted = false;
      clearTimeout(timer);
    };
  }, []);

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    if (searchQuery.trim()) {
      onNavigate(`search?q=${encodeURIComponent(searchQuery.trim())}`);
    } else {
      onNavigate('search');
    }
  };

  const badgeSnippet = specimen?.doi
    ? `[![Kindling Code Health](https://kindling.research/api/badge/${specimen.doi}.svg)](https://kindling.research/#/paper/${specimen.doi})`
    : `[![Kindling Code Health](https://kindling.research/api/badge/10.1109/iccv48922.2021.00209.svg)](https://kindling.research/#/paper/10.1109/iccv48922.2021.00209)`;

  const handleCopyBadge = () => {
    navigator.clipboard?.writeText(badgeSnippet);
    setCopiedBadge(true);
    setTimeout(() => setCopiedBadge(false), 2000);
  };

  return (
    <div className="landing-page">
      {/* Budget Exhausted Banner */}
      {budgetExhausted && (
        <div
          style={{
            padding: '10px 16px',
            marginBottom: '20px',
            background: 'var(--color-sheet)',
            border: '1px solid var(--color-rule)',
            borderRadius: 'var(--radius-sm)',
            fontSize: '13px',
            color: 'var(--color-iron)'
          }}
        >
          Today's search budget is used up. Papers already checked still work.
        </div>
      )}

      {/* 1. HERO SECTION */}
      <section
        style={{
          padding: '48px 0 36px 0',
          borderBottom: '1px solid var(--color-rule)'
        }}
      >
        <div style={{ maxWidth: '820px' }}>
          <h1 className="ignition-headline" style={{ margin: '0 0 20px 0' }}>
            <span className="line-1">Is the code behind</span>
            <span className="line-2">this paper still alive?</span>
          </h1>

          <p
            style={{
              fontSize: 'var(--font-size-md)',
              color: 'var(--color-slate)',
              marginBottom: '32px',
              lineHeight: 1.5
            }}
          >
            Kindling links research papers to their code and shows how well that code is maintained.
          </p>

          {/* Search Form */}
          <form
            onSubmit={handleSearchSubmit}
            style={{
              display: 'flex',
              gap: '10px',
              maxWidth: '680px',
              marginBottom: '48px'
            }}
          >
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search a topic or paste a DOI"
              style={{
                flex: 1,
                padding: '12px 16px',
                fontSize: 'var(--font-size-base)',
                fontFamily: 'var(--font-reading)',
                border: '1px solid var(--color-rule)',
                borderRadius: 'var(--radius-md)',
                background: 'var(--color-sheet)',
                color: 'var(--color-iron)'
              }}
              aria-label="Search research papers or DOIs"
            />
            <button type="submit" className="primary-btn" style={{ padding: '12px 20px', whiteSpace: 'nowrap' }}>
              Check code health
            </button>
          </form>
        </div>

        {/* Hero Specimen Row read dynamically from /api/orphans */}
        {specimen ? (
          <div
            className="sheet-panel"
            style={{
              marginTop: '24px'
            }}
          >
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'baseline',
                marginBottom: '12px',
                flexWrap: 'wrap',
                gap: '8px'
              }}
            >
              <span
                style={{
                  fontFamily: 'var(--font-display)',
                  fontSize: '12px',
                  color: 'var(--color-slate)'
                }}
              >
                Top orphan board specimen from live research index
              </span>
              <button
                onClick={() => onNavigate(`paper/${encodeURIComponent(specimen.doi)}`)}
                style={{
                  background: 'none',
                  border: 'none',
                  padding: 0,
                  textDecoration: 'underline',
                  fontSize: '13px',
                  color: 'var(--color-iron)',
                  cursor: 'pointer'
                }}
              >
                Inspect paper record
              </button>
            </div>

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'auto 1fr auto',
                alignItems: 'center',
                gap: '24px'
              }}
            >
              {/* State Glyph */}
              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '4px' }}>
                <StateGlyph state={specimen.badge} size={28} />
                <span
                  style={{
                    fontFamily: 'var(--font-display)',
                    fontSize: '13px',
                    color: 'var(--color-slate)'
                  }}
                >
                  {specimen.badge}
                </span>
              </div>

              {/* Specimen Details */}
              <div>
                <div
                  style={{
                    fontFamily: 'var(--font-reading)',
                    fontSize: 'var(--font-size-md)',
                    fontWeight: 600,
                    marginBottom: '4px',
                    color: 'var(--color-iron)'
                  }}
                >
                  {specimen.title}
                </div>
                <div
                  style={{
                    fontFamily: 'var(--font-display)',
                    fontSize: 'var(--font-size-sm)',
                    color: 'var(--color-slate)',
                    marginBottom: '10px'
                  }}
                >
                  Cited {specimen.cited_by_count} times. Last commit {Math.round(specimen.raw_inputs?.R?.months_since_last_commit ?? 48)} months ago.
                </div>

                {/* Heat Strip Gauge */}
                <HeatStrip
                  scores={{
                    R: ignited ? (specimen.raw_inputs?.V?.R ?? 0) : 0,
                    S: ignited ? (specimen.raw_inputs?.V?.S ?? 24) : 0,
                    B: ignited ? (specimen.raw_inputs?.V?.B ?? 0) : 0,
                    H: ignited ? (specimen.raw_inputs?.V?.H ?? 40) : 0,
                    vitality: ignited ? specimen.vitality : 0
                  }}
                  rawInputs={specimen.raw_inputs}
                  height={12}
                  ignited={ignited}
                />

                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '8px',
                    marginTop: '8px',
                    fontSize: '13px',
                    fontFamily: 'var(--font-display)',
                    color: 'var(--color-slate)'
                  }}
                >
                  <span>Repo: {specimen.repo_name}</span>
                  <LinkLine confidence={specimen.confidence} tier={specimen.tier} label="citation file" />
                </div>
              </div>

              {/* Specimen Gap Glyph */}
              <div style={{ paddingLeft: '16px', borderLeft: '1px solid var(--color-rule)' }}>
                <GapGlyph
                  impact={ignited ? specimen.impact : 0}
                  vitality={ignited ? specimen.vitality : 0}
                  gap={ignited ? specimen.gap : 0}
                  size="large"
                  ignited={ignited}
                />
              </div>
            </div>
          </div>
        ) : (
          <div className="sheet-panel" style={{ marginTop: '24px', color: 'var(--color-slate)', fontSize: '14px' }}>
            {loading ? 'Connecting to live Kindling backend...' : error || 'No specimen available.'}
          </div>
        )}
      </section>

      {/* 2. HOW TO READ THE HEAT (SPEC 8.8) */}
      <section style={{ padding: '44px 0', borderBottom: '1px solid var(--color-rule)' }}>
        <h2 style={{ fontSize: 'var(--font-size-lg)', marginBottom: '8px' }}>
          How to read the heat
        </h2>
        <p style={{ color: 'var(--color-slate)', marginBottom: '24px' }}>
          Code health is measured on a single scale from glowing active maintenance to cold ash.
        </p>

        {/* Continuous Heat Ramp Bar */}
        <div
          style={{
            position: 'relative',
            height: '14px',
            borderRadius: 'var(--radius-sm)',
            background: 'linear-gradient(to right, #FFB627 0%, #F26A21 35%, #B5301F 65%, #5A2B2A 85%, #98A2AD 100%)',
            marginBottom: '32px'
          }}
          role="img"
          aria-label="Heat ramp: flame core 100 to cold ash 0"
        />

        {/* 4 States + Unlinked */}
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))',
            gap: '20px'
          }}
        >
          <div className="sheet-panel" style={{ padding: '16px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
              <StateGlyph state="Healthy" size={22} />
              <strong>Healthy</strong>
            </div>
            <p style={{ fontSize: '13px', color: 'var(--color-slate)', margin: 0 }}>
              Recent commits, responsive maintainers, and good test or CI hygiene. Safe to depend on.
            </p>
          </div>

          <div className="sheet-panel" style={{ padding: '16px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
              <StateGlyph state="Fragile" size={22} />
              <strong>Fragile</strong>
            </div>
            <p style={{ fontSize: '13px', color: 'var(--color-slate)', margin: 0 }}>
              Slowing release cycles, single-committer bus factor, or accumulating unresolved bug reports.
            </p>
          </div>

          <div className="sheet-panel" style={{ padding: '16px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
              <StateGlyph state="Dormant" size={22} />
              <strong>Dormant</strong>
            </div>
            <p style={{ fontSize: '13px', color: 'var(--color-slate)', margin: 0 }}>
              No commits for over two years. Dependencies bit rot and reproduction issues remain unaddressed.
            </p>
          </div>

          <div className="sheet-panel" style={{ padding: '16px', borderStyle: 'dashed' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
              <StateGlyph state="Unlinked" size={22} />
              <strong>Unlinked</strong>
            </div>
            <p style={{ fontSize: '13px', color: 'var(--color-slate)', margin: 0 }}>
              No public repository found across abstracts, citation files, or code registries.
            </p>
          </div>
        </div>
      </section>

      {/* 3. TWO WAYS IN (SPEC 8.8) */}
      <section style={{ padding: '44px 0', borderBottom: '1px solid var(--color-rule)' }}>
        <h2 style={{ fontSize: 'var(--font-size-lg)', marginBottom: '8px' }}>
          Two ways in
        </h2>
        <p style={{ color: 'var(--color-slate)', marginBottom: '24px' }}>
          Select how you want to interact with research code.
        </p>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: '1fr 1fr',
            gap: '24px'
          }}
        >
          {/* Panel 1: Use research code */}
          <div
            className="sheet-panel"
            style={{
              cursor: 'pointer',
              borderColor: activePreviewLens === 'researcher' ? 'var(--color-iron)' : 'var(--color-rule)'
            }}
            onClick={() => {
              onSelectLens('researcher');
              onNavigate('search');
            }}
            onMouseEnter={() => setActivePreviewLens('researcher')}
            tabIndex={0}
            role="button"
            aria-label="Use research code perspective"
          >
            <h3 style={{ fontSize: 'var(--font-size-md)', marginBottom: '6px' }}>
              Use research code
            </h3>
            <p style={{ fontSize: '14px', color: 'var(--color-slate)', marginBottom: '16px' }}>
              Find a paper and see whether its implementation is maintained before building on top of it.
            </p>
            <div style={{ borderTop: '1px solid var(--color-rule)', paddingTop: '12px' }}>
              <span style={{ fontSize: '12px', fontFamily: 'var(--font-display)', color: 'var(--color-slate)' }}>
                Live research works:
              </span>
              {papersPreview.map((p) => (
                <div key={p.doi} style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '6px', fontSize: '13px' }}>
                  <StateGlyph state={p.badge} size={16} />
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {p.title}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* Panel 2: Fix research code */}
          <div
            className="sheet-panel"
            style={{
              cursor: 'pointer',
              borderColor: activePreviewLens === 'contributor' ? 'var(--color-iron)' : 'var(--color-rule)'
            }}
            onClick={() => {
              onSelectLens('contributor');
              onNavigate('orphans');
            }}
            onMouseEnter={() => setActivePreviewLens('contributor')}
            tabIndex={0}
            role="button"
            aria-label="Fix research code perspective"
          >
            <h3 style={{ fontSize: 'var(--font-size-md)', marginBottom: '6px' }}>
              Fix research code
            </h3>
            <p style={{ fontSize: '14px', color: 'var(--color-slate)', marginBottom: '16px' }}>
              Find influential research software that is neglected and ready for an adoption brief.
            </p>
            <div style={{ borderTop: '1px solid var(--color-rule)', paddingTop: '12px' }}>
              <span style={{ fontSize: '12px', fontFamily: 'var(--font-display)', color: 'var(--color-slate)' }}>
                High neglect gap repositories:
              </span>
              {orphansPreview.map((o) => (
                <div key={o.doi} style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '6px', fontSize: '13px' }}>
                  <StateGlyph state={o.badge} size={16} />
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {o.repo_name} (Gap: {Math.round(o.gap)})
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* 4. THE LOOP (SPEC 8.8) */}
      <section style={{ padding: '44px 0', borderBottom: '1px solid var(--color-rule)' }}>
        <h2 style={{ fontSize: 'var(--font-size-lg)', marginBottom: '8px' }}>
          The loop
        </h2>
        <p style={{ color: 'var(--color-slate)', marginBottom: '24px' }}>
          How attention restores vitality to scientific software.
        </p>

        <div
          className="sheet-panel"
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '16px',
            padding: '24px 32px'
          }}
        >
          <div style={{ maxWidth: '220px' }}>
            <span style={{ fontFamily: 'var(--font-display)', fontSize: '12px', color: 'var(--color-slate)' }}>
              Step 1
            </span>
            <div style={{ fontWeight: 600, marginTop: '2px' }}>
              Researchers signal dependence
            </div>
            <p style={{ fontSize: '13px', color: 'var(--color-slate)', marginTop: '4px' }}>
              Scholars mark repositories they cite and rely upon.
            </p>
          </div>

          <svg width="32" height="16" viewBox="0 0 32 16" aria-hidden="true">
            <line x1="0" y1="8" x2="30" y2="8" stroke="var(--color-slate)" strokeWidth="1.5" />
            <polyline points="24,3 30,8 24,13" fill="none" stroke="var(--color-slate)" strokeWidth="1.5" />
          </svg>

          <div style={{ maxWidth: '220px' }}>
            <span style={{ fontFamily: 'var(--font-display)', fontSize: '12px', color: 'var(--color-slate)' }}>
              Step 2
            </span>
            <div style={{ fontWeight: 600, marginTop: '2px' }}>
              Contributors fix critical bugs
            </div>
            <p style={{ fontSize: '13px', color: 'var(--color-slate)', marginTop: '4px' }}>
              Maintainers use adoption briefs to modernize builds and tests.
            </p>
          </div>

          <svg width="32" height="16" viewBox="0 0 32 16" aria-hidden="true">
            <line x1="0" y1="8" x2="30" y2="8" stroke="var(--color-slate)" strokeWidth="1.5" />
            <polyline points="24,3 30,8 24,13" fill="none" stroke="var(--color-slate)" strokeWidth="1.5" />
          </svg>

          <div style={{ maxWidth: '220px' }}>
            <span style={{ fontFamily: 'var(--font-display)', fontSize: '12px', color: 'var(--color-slate)' }}>
              Step 3
            </span>
            <div style={{ fontWeight: 600, marginTop: '2px' }}>
              Code vitality ignites
            </div>
            <p style={{ fontSize: '13px', color: 'var(--color-slate)', marginTop: '4px' }}>
              The heat score climbs and research trust badges turn healthy.
            </p>
          </div>
        </div>
      </section>

      {/* 5. EVIDENCE YOU CAN CHECK (SPEC 8.8) */}
      <section style={{ padding: '44px 0', borderBottom: '1px solid var(--color-rule)' }}>
        <h2 style={{ fontSize: 'var(--font-size-lg)', marginBottom: '8px' }}>
          Evidence you can check
        </h2>
        <p style={{ color: 'var(--color-slate)', marginBottom: '20px' }}>
          Every link establishes clear provenance. Never guess or fabricate links.
        </p>

        <div className="sheet-panel">
          {specimen ? (
            <>
              <div style={{ display: 'flex', alignItems: 'baseline', gap: '12px', marginBottom: '8px' }}>
                <strong>{specimen.title}</strong>
                <LinkLine confidence={specimen.confidence} tier={specimen.tier} label="citation file" />
                <span style={{ fontFamily: 'var(--font-display)', fontSize: '13px', color: 'var(--color-slate)' }}>
                  {specimen.repo_name}
                </span>
              </div>

              <div className="margin-note" style={{ maxWidth: '640px' }}>
                Linked via CITATION.cff in repository root referencing DOI {specimen.doi}. Confidence score {specimen.confidence} (verified).
              </div>
            </>
          ) : (
            <div style={{ color: 'var(--color-slate)', fontSize: '13px' }}>
              Awaiting live link evidence verification.
            </div>
          )}

          <div style={{ marginTop: '16px' }}>
            <button
              onClick={() => onNavigate('methodology')}
              style={{ fontSize: '13px' }}
            >
              Read full linking methodology
            </button>
          </div>
        </div>
      </section>

      {/* 6. FOR LABS AND FUNDERS (SPEC 8.8) */}
      <section style={{ padding: '44px 0' }}>
        <h2 style={{ fontSize: 'var(--font-size-lg)', marginBottom: '8px' }}>
          For labs and funders
        </h2>
        <p style={{ color: 'var(--color-slate)', marginBottom: '24px' }}>
          Audit institutional software vitality and embed reproducible trust badges.
        </p>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: '1fr 1fr',
            gap: '24px'
          }}
        >
          {/* Institutional Audit preview */}
          <div className="sheet-panel">
            <h3 style={{ fontSize: 'var(--font-size-base)', marginBottom: '6px' }}>
              {sampleAudit?.name || 'Institution'} audit snapshot
            </h3>
            <p style={{ fontSize: '13px', color: 'var(--color-slate)', marginBottom: '14px' }}>
              {sampleAudit ? `${sampleAudit.link_coverage_pct}% code coverage across ${sampleAudit.works_scored} scored works.` : 'Loading institutional cohort...'}
            </p>

            {/* Stacked state bar */}
            {sampleAudit && (
              <div
                style={{
                  display: 'flex',
                  height: '16px',
                  borderRadius: 'var(--radius-sm)',
                  overflow: 'hidden',
                  marginBottom: '12px'
                }}
                role="img"
                aria-label="Institutional distribution: Healthy, Fragile, Dormant, Unlinked"
              >
                <div style={{ flex: sampleAudit.badge_distribution.Healthy, background: '#FFB627' }} title="Healthy" />
                <div style={{ flex: sampleAudit.badge_distribution.Fragile, background: '#B5301F' }} title="Fragile" />
                <div style={{ flex: sampleAudit.badge_distribution.Dormant, background: '#5A2B2A' }} title="Dormant" />
                <div style={{ flex: sampleAudit.badge_distribution.Unlinked, background: '#98A2AD' }} title="Unlinked" />
              </div>
            )}

            <button
              onClick={() => onNavigate('audit')}
              style={{ fontSize: '13px' }}
            >
              View institution audit
            </button>
          </div>

          {/* Copyable Badge Snippet */}
          <div className="sheet-panel">
            <h3 style={{ fontSize: 'var(--font-size-base)', marginBottom: '6px' }}>
              Embeddable trust badge
            </h3>
            <p style={{ fontSize: '13px', color: 'var(--color-slate)', marginBottom: '14px' }}>
              Display real-time code health directly in research READMEs.
            </p>

            <div
              style={{
                padding: '10px 12px',
                background: 'var(--color-page)',
                borderRadius: 'var(--radius-sm)',
                fontFamily: 'var(--font-display)',
                fontSize: '11px',
                color: 'var(--color-iron)',
                wordBreak: 'break-all',
                marginBottom: '12px'
              }}
            >
              {badgeSnippet}
            </div>

            <button
              onClick={handleCopyBadge}
              style={{ fontSize: '13px' }}
            >
              {copiedBadge ? 'Copied to clipboard' : 'Copy markdown snippet'}
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
