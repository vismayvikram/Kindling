import React, { useState, useEffect } from 'react';
import StateGlyph from './StateGlyph';
import HeatStrip from './HeatStrip';
import GapGlyph from './GapGlyph';
import LinkLine from './LinkLine';
import { getPaper, getPaperStatus, voteDepend, BudgetExhaustedError } from '../api/client';
import { adaptPaperDetails } from '../api/adapters';

export default function PaperPage({
  doi,
  onNavigateRepo,
  onNavigateBrief,
  onBack,
  onSwitchLensToContributor
}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [budgetExhausted, setBudgetExhausted] = useState(false);

  // Lazy evaluation polling
  const [pollingStatus, setPollingStatus] = useState(null);
  const [currentStep, setCurrentStep] = useState(null);

  // Depend state
  const [dependCount, setDependCount] = useState(0);
  const [hasDepended, setHasDepended] = useState(false);
  const [dependNotice, setDependNotice] = useState(null);
  const [dependLoading, setDependLoading] = useState(false);

  const [mobileSheetOpen, setMobileSheetOpen] = useState(false);

  const fetchPaper = async () => {
    try {
      setLoading(true);
      setError(null);
      setBudgetExhausted(false);

      const res = await getPaper(doi);
      const adapted = adaptPaperDetails(res);
      setData(adapted);
      setDependCount(adapted.depend_count);
      setHasDepended(adapted.voted);

      if (adapted.status === 'processing') {
        setPollingStatus('processing');
        setCurrentStep('finding the repository');
      } else {
        setPollingStatus('ready');
      }
    } catch (err) {
      if (err instanceof BudgetExhaustedError || err.status === 429 || err.status === 403) {
        setBudgetExhausted(true);
      }
      setError(err.message || 'Unable to load paper');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchPaper();
  }, [doi]);

  // Polling loop when status is processing (STEP 3.3)
  useEffect(() => {
    let intervalId = null;

    if (pollingStatus === 'processing') {
      intervalId = setInterval(async () => {
        try {
          const statusRes = await getPaperStatus(doi);
          if (statusRes.status === 'completed') {
            clearInterval(intervalId);
            setPollingStatus('ready');
            fetchPaper();
          } else if (statusRes.status === 'failed') {
            clearInterval(intervalId);
            setError(statusRes.error || 'Evaluation failed.');
            setPollingStatus('failed');
          } else if (statusRes.step) {
            setCurrentStep(statusRes.step);
          }
        } catch (pollErr) {
          console.warn('Polling error:', pollErr);
        }
      }, 1500);
    }

    return () => {
      if (intervalId) clearInterval(intervalId);
    };
  }, [pollingStatus, doi]);

  // Handle "I depend on this" (STEP 3.7)
  const handleDependClick = async () => {
    if (dependLoading || !doi) return;
    setDependLoading(true);

    try {
      const res = await voteDepend(doi);
      setDependCount(res.depend_count);
      setHasDepended(true);
      if (res.already_voted) {
        setDependNotice(`Counted. You have already recorded dependence for this paper (${res.depend_count} total).`);
      } else {
        setDependNotice(`Counted. ${res.depend_count} researchers depend on this.`);
      }
    } catch (err) {
      console.warn('Depend vote failed:', err.message);
    } finally {
      setDependLoading(false);
    }
  };

  if (loading && !data) {
    return (
      <div className="sheet-panel" style={{ padding: '48px', textAlign: 'left' }}>
        <h2>Loading research paper...</h2>
        <p style={{ color: 'var(--color-slate)' }}>Retrieving metadata and code health reading for DOI: {doi}</p>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="sheet-panel" style={{ padding: '40px' }}>
        <h2>{budgetExhausted ? 'API budget exhausted' : 'Unable to load paper'}</h2>
        <p style={{ color: 'var(--color-slate)', marginBottom: '16px' }}>{error}</p>
        <button onClick={onBack}>Back to papers</button>
      </div>
    );
  }

  const paper = data || {};
  const digest = paper.digest;
  const categories = [
    { key: 'reproduction_or_bug', label: 'Reproduction or bug failure', color: '#B5301F' },
    { key: 'install_or_dependency', label: 'Install or dependency', color: '#F26A21' },
    { key: 'feature_request', label: 'Feature request', color: '#FFB627' },
    { key: 'usage_question', label: 'Usage question', color: '#98A2AD' }
  ];
  const totalAnalyzed = digest?.total_issues_analyzed || 0;

  return (
    <div className="paper-page">
      {/* Back button */}
      <div style={{ marginBottom: '16px' }}>
        <button onClick={onBack} style={{ fontSize: '13px', padding: '6px 12px' }}>
          Back to papers
        </button>
      </div>

      {/* Real-time lazy linking banner */}
      {pollingStatus === 'processing' && (
        <div
          style={{
            padding: '16px 20px',
            marginBottom: '24px',
            background: 'var(--color-sheet)',
            border: '1px solid var(--color-rule)',
            borderRadius: 'var(--radius-sm)'
          }}
        >
          <div style={{ fontWeight: 600, fontSize: '14px', marginBottom: '6px' }}>
            Evaluating code health in real time: {currentStep || 'evaluating'}...
          </div>
          <div style={{ fontSize: '13px', color: 'var(--color-slate)', marginBottom: '10px' }}>
            Searching GitHub for authentic repositories, analyzing default branch commits, responsiveness, and dependencies.
          </div>
          <HeatStrip
            scores={{
              R: currentStep === 'reading issues' ? 40 : 15,
              S: currentStep === 'reading issues' ? 30 : 10,
              B: 0,
              H: currentStep === 'scoring' || currentStep === 'reading issues' ? 25 : 0
            }}
            height={8}
            interactive={false}
          />
        </div>
      )}

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'minmax(0, 1fr) 340px',
          gap: '36px',
          alignItems: 'start'
        }}
      >
        {/* LEFT COLUMN: Scholarly Reading Sheet */}
        <div>
          <h1
            style={{
              fontFamily: 'var(--font-reading)',
              fontSize: 'var(--font-size-2xl)',
              fontWeight: 700,
              lineHeight: 1.2,
              marginBottom: '12px',
              color: 'var(--color-iron)'
            }}
          >
            {paper.title}
          </h1>

          <div
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: 'var(--font-size-sm)',
              color: 'var(--color-slate)',
              marginBottom: '16px',
              display: 'flex',
              flexWrap: 'wrap',
              gap: '8px',
              alignItems: 'center'
            }}
          >
            <span>{(paper.authors || []).join(', ')}</span>
            {paper.year && <span>({paper.year})</span>}
            <span>DOI: {paper.doi}</span>
            <span>Cited {paper.cited_by} times</span>
          </div>

          {/* Large Gap Glyph under title (SPEC 8.9) */}
          <div style={{ marginBottom: '28px', paddingBottom: '20px', borderBottom: '1px solid var(--color-rule)' }}>
            <GapGlyph
              impact={paper.impact}
              vitality={paper.vitality}
              gap={paper.gap}
              size="large"
            />
          </div>

          {/* Abstract in 66-character reading measure (SPEC 8.5, 8.9) */}
          <div style={{ marginBottom: '32px' }}>
            <h2 style={{ fontSize: 'var(--font-size-base)', marginBottom: '8px' }}>
              Abstract
            </h2>
            <p
              className="reading-measure"
              style={{
                fontFamily: 'var(--font-reading)',
                fontSize: '17px',
                lineHeight: 1.6,
                color: 'var(--color-iron)'
              }}
            >
              {paper.abstract || 'No abstract text available in source index.'}
            </p>
            {paper.oa_url ? (
              <div style={{ marginTop: '12px' }}>
                <a
                  href={paper.oa_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{ fontSize: '14px', fontFamily: 'var(--font-display)' }}
                >
                  Open PDF via unpaywall
                </a>
              </div>
            ) : (
              <div style={{ marginTop: '12px', fontSize: '13px', color: 'var(--color-slate)' }}>
                No open PDF link identified
              </div>
            )}
          </div>

          {/* Margin Note: Linking Evidence with leader line */}
          <div
            className="sheet-panel"
            style={{
              marginBottom: '32px',
              background: 'var(--color-sheet)',
              borderLeft: '4px solid var(--color-focus)'
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
              <strong style={{ fontSize: '14px' }}>Code linkage evidence</strong>
              {paper.repo_name && (
                <LinkLine confidence={paper.confidence} tier={paper.tier} label={paper.tier_label || 'citation file'} />
              )}
            </div>
            <p style={{ fontSize: '13px', color: 'var(--color-slate)', margin: 0 }}>
              {paper.repo_name
                ? `Matched with ${Math.round(paper.confidence * 100)}% confidence. Link confirmed via repository ${paper.tier_label || 'provenance'} matching paper DOI ${paper.doi}.`
                : 'No repository identified across abstract, citation files, or code registries.'}
            </p>
          </div>

          {/* Known Problems Section (SPEC 8.9) */}
          {paper.repo_name && digest && (
            <div style={{ marginBottom: '32px' }}>
              <div style={{ display: 'flex', alignItems: 'baseline', gap: '12px', marginBottom: '8px' }}>
                <h2 style={{ fontSize: 'var(--font-size-base)' }}>
                  Known problems
                </h2>
                <span
                  style={{
                    fontFamily: 'var(--font-display)',
                    fontSize: '11px',
                    color: 'var(--color-slate)'
                  }}
                >
                  AI-generated from the {totalAnalyzed} most recent issues. Check the linked issues.
                </span>
              </div>

              {/* Segmented issue bar */}
              <div
                style={{
                  display: 'flex',
                  height: '14px',
                  borderRadius: 'var(--radius-sm)',
                  overflow: 'hidden',
                  marginBottom: '16px'
                }}
                role="img"
                aria-label="Issue categories breakdown"
              >
                {categories.map((cat) => {
                  const count = digest[cat.key]?.count || 0;
                  if (count === 0) return null;
                  return (
                    <div
                      key={cat.key}
                      style={{
                        flex: count,
                        background: cat.color
                      }}
                      title={`${cat.label}: ${count}`}
                    />
                  );
                })}
              </div>

              {/* Issue list breakdown */}
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                {categories.map((cat) => {
                  const itemData = digest[cat.key];
                  if (!itemData || itemData.count === 0) return null;
                  return (
                    <div key={cat.key} style={{ fontSize: '13px' }}>
                      <strong>
                        {itemData.count} {cat.label.toLowerCase()}
                      </strong>
                      <ul style={{ paddingLeft: '18px', marginTop: '4px', color: 'var(--color-slate)' }}>
                        {(itemData.issues || []).map((iss) => (
                          <li key={iss.number} style={{ marginBottom: '2px' }}>
                            <a
                              href={`https://github.com/${paper.repo_name}/issues/${iss.number}`}
                              target="_blank"
                              rel="noopener noreferrer"
                            >
                              Issue #{iss.number}
                            </a>
                            : {iss.summary}
                          </li>
                        ))}
                      </ul>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* RIGHT COLUMN: Sticky Code Column (SPEC 8.9) */}
        <aside
          className="desktop-only"
          style={{
            position: 'sticky',
            top: '80px',
            background: 'var(--color-sheet)',
            border: '1px solid var(--color-rule)',
            borderRadius: 'var(--radius-md)',
            padding: '24px'
          }}
        >
          <div
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '12px',
              color: 'var(--color-slate)',
              marginBottom: '12px'
            }}
          >
            Code health assessment
          </div>

          {paper.repo_name ? (
            <div>
              {/* State and Repo */}
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
                <StateGlyph state={paper.badge} size={24} />
                <strong style={{ fontSize: '18px' }}>{paper.badge}</strong>
              </div>

              <div style={{ marginBottom: '16px' }}>
                <button
                  onClick={() => onNavigateRepo(paper.repo_name)}
                  style={{
                    background: 'none',
                    border: 'none',
                    padding: 0,
                    fontSize: '15px',
                    fontWeight: 600,
                    color: 'var(--color-iron)',
                    textDecoration: 'underline',
                    textAlign: 'left'
                  }}
                >
                  {paper.repo_name}
                </button>
                <div style={{ marginTop: '4px' }}>
                  <LinkLine confidence={paper.confidence} tier={paper.tier} label={paper.tier_label || 'citation file'} />
                </div>
              </div>

              {/* Large HeatStrip (24px) */}
              <div style={{ marginBottom: '18px' }}>
                <HeatStrip
                  scores={{
                    R: paper.R,
                    S: paper.S,
                    B: paper.B,
                    H: paper.H,
                    vitality: paper.vitality
                  }}
                  rawInputs={paper.raw_inputs}
                  height={24}
                />
              </div>

              {/* Vitality Sub-scores breakdown */}
              <div
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '8px',
                  fontFamily: 'var(--font-display)',
                  fontSize: '13px',
                  paddingBottom: '16px',
                  borderBottom: '1px solid var(--color-rule)'
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span>Recency (35%)</span>
                  <strong>{paper.R}/100</strong>
                </div>
                <div style={{ fontSize: '11px', color: 'var(--color-slate)', marginTop: '-4px' }}>
                  {paper.explanations?.recency || `Last commit ${Math.round(paper.raw_inputs?.R?.months_since_last_commit ?? 24)} months ago`}
                </div>

                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span>Responsiveness (25%)</span>
                  <strong>{paper.S}/100</strong>
                </div>
                <div style={{ fontSize: '11px', color: 'var(--color-slate)', marginTop: '-4px' }}>
                  {paper.explanations?.responsiveness || 'Responsiveness calculated from issue tracking'}
                </div>

                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span>Contributor spread (15%)</span>
                  <strong>{paper.B}/100</strong>
                </div>
                <div style={{ fontSize: '11px', color: 'var(--color-slate)', marginTop: '-4px' }}>
                  Bus factor {paper.bus_factor}
                </div>

                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span>Hygiene (25%)</span>
                  <strong>{paper.H}/100</strong>
                </div>
                <div style={{ fontSize: '11px', color: 'var(--color-slate)', marginTop: '-4px' }}>
                  {paper.explanations?.hygiene || (paper.license ? `License: ${paper.license}` : 'No open license')}
                </div>
              </div>

              {/* Interactive Actions (SPEC 8.9, 8.12, STEP 3.5 & 3.7) */}
              <div style={{ marginTop: '16px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
                <button
                  onClick={handleDependClick}
                  disabled={dependLoading}
                  className={hasDepended ? '' : 'primary-btn'}
                  style={{ width: '100%', padding: '10px' }}
                >
                  {hasDepended ? 'You depend on this' : 'I depend on this'}
                </button>

                {dependNotice && (
                  <div
                    style={{
                      fontSize: '12px',
                      color: 'var(--color-slate)',
                      fontFamily: 'var(--font-display)',
                      textAlign: 'center'
                    }}
                  >
                    {dependNotice}
                  </div>
                )}

                {/* STEP 3.5: "Help fix this" goes to the repo page */}
                <button
                  onClick={() => {
                    onSwitchLensToContributor();
                    onNavigateRepo(paper.repo_name);
                  }}
                  style={{ width: '100%', padding: '10px' }}
                >
                  Help fix this (repo profile)
                </button>
              </div>
            </div>
          ) : (
            <div>
              <p style={{ fontSize: '14px', color: 'var(--color-slate)', marginBottom: '12px' }}>
                No code found for this paper. We looked in the abstract, citation files and repository search.
              </p>
              <button style={{ fontSize: '12px' }}>
                Show what we checked
              </button>
            </div>
          )}
        </aside>
      </div>

      {/* MOBILE PINNED BOTTOM BAR (SPEC 8.14) */}
      <div
        className="mobile-bottom-bar"
        style={{
          display: 'none',
          position: 'fixed',
          bottom: 0,
          left: 0,
          right: 0,
          background: 'var(--color-sheet)',
          borderTop: '1px solid var(--color-rule)',
          padding: '12px 16px',
          zIndex: 100
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <StateGlyph state={paper.badge} size={20} />
            <span style={{ fontSize: '14px', fontWeight: 600 }}>{paper.badge}</span>
          </div>
          <button
            onClick={() => setMobileSheetOpen(!mobileSheetOpen)}
            className="primary-btn"
            style={{ fontSize: '13px' }}
          >
            {mobileSheetOpen ? 'Hide code health' : 'View code health'}
          </button>
        </div>

        {mobileSheetOpen && (
          <div style={{ marginTop: '12px', paddingTop: '12px', borderTop: '1px solid var(--color-rule)' }}>
            <div style={{ fontSize: '13px', marginBottom: '8px' }}>Repo: {paper.repo_name || 'Unlinked'}</div>
            {paper.repo_name && (
              <HeatStrip
                scores={{
                  R: paper.R,
                  S: paper.S,
                  B: paper.B,
                  H: paper.H,
                  vitality: paper.vitality
                }}
                rawInputs={paper.raw_inputs}
                height={16}
              />
            )}
          </div>
        )}
      </div>

      <style>{`
        @media (max-width: 768px) {
          .mobile-bottom-bar {
            display: block !important;
          }
        }
      `}</style>
    </div>
  );
}
