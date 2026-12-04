import React, { useState, useEffect } from 'react';
import StateGlyph from './StateGlyph';
import HeatStrip from './HeatStrip';
import GapGlyph from './GapGlyph';
import { getRepo, BudgetExhaustedError } from '../api/client';
import { adaptRepoDetails } from '../api/adapters';

export default function RepoPage({ repoFullName, onSelectPaper, onNavigateBrief, onBack }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [budgetExhausted, setBudgetExhausted] = useState(false);

  useEffect(() => {
    let isMounted = true;
    const [owner, name] = (repoFullName || '').split('/');

    async function fetchRepo() {
      if (!owner || !name) {
        setError('Invalid repository full name');
        setLoading(false);
        return;
      }

      setLoading(true);
      setError(null);
      setBudgetExhausted(false);

      try {
        const raw = await getRepo(owner, name);
        if (isMounted) {
          setData(adaptRepoDetails(raw));
        }
      } catch (err) {
        if (isMounted) {
          if (err instanceof BudgetExhaustedError || err.status === 429 || err.status === 403) {
            setBudgetExhausted(true);
          }
          setError(err.message || 'Error loading repository profile');
        }
      } finally {
        if (isMounted) setLoading(false);
      }
    }

    fetchRepo();

    return () => {
      isMounted = false;
    };
  }, [repoFullName]);

  if (loading) {
    return (
      <div className="sheet-panel" style={{ padding: '48px', textAlign: 'left' }}>
        <h2>Loading repository profile...</h2>
        <p style={{ color: 'var(--color-slate)' }}>Evaluating vitality scores for {repoFullName}</p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="sheet-panel" style={{ padding: '40px' }}>
        <h2>{budgetExhausted ? 'API budget exhausted' : 'Repository error'}</h2>
        <p style={{ color: 'var(--color-slate)', marginBottom: '16px' }}>{error || 'Repository not found'}</p>
        <button onClick={onBack}>Back</button>
      </div>
    );
  }

  const repo = data;

  return (
    <div className="repo-page">
      <div style={{ marginBottom: '16px' }}>
        <button onClick={onBack} style={{ fontSize: '13px', padding: '6px 12px' }}>
          Back
        </button>
      </div>

      {/* Main Repo Sheet */}
      <div className="sheet-panel" style={{ marginBottom: '28px' }}>
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'flex-start',
            borderBottom: '1px solid var(--color-rule)',
            paddingBottom: '20px',
            marginBottom: '24px',
            flexWrap: 'wrap',
            gap: '16px'
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
              <StateGlyph state={repo.badge} size={24} />
              <h1 style={{ fontSize: 'var(--font-size-2xl)', margin: 0 }}>
                {repo.repo_name}
              </h1>
            </div>
            <div
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '13px',
                color: 'var(--color-slate)'
              }}
            >
              License: {repo.license || 'Missing'} | Bus factor: {repo.bus_factor} | {repo.depend_count} researchers depend on this
            </div>
          </div>

          <div style={{ display: 'flex', gap: '10px' }}>
            <button
              onClick={() => onNavigateBrief(repo.repo_name)}
              className="primary-btn"
              style={{ fontSize: '13px' }}
            >
              View adoption brief
            </button>
            <a
              href={`https://github.com/${repo.repo_name}`}
              target="_blank"
              rel="noopener noreferrer"
              style={{
                padding: '8px 14px',
                border: '1px solid var(--color-rule)',
                borderRadius: 'var(--radius-md)',
                textDecoration: 'none',
                color: 'var(--color-iron)',
                fontSize: '13px',
                fontFamily: 'var(--font-display)'
              }}
            >
              GitHub repository
            </a>
          </div>
        </div>

        {/* Code Vitality Gauge */}
        <div style={{ marginBottom: '24px' }}>
          <h2 style={{ fontSize: 'var(--font-size-base)', marginBottom: '8px' }}>
            Code health vitality reading ({repo.vitality}/100)
          </h2>
          <HeatStrip
            scores={{
              R: repo.R,
              S: repo.S,
              B: repo.B,
              H: repo.H,
              vitality: repo.vitality
            }}
            rawInputs={repo.raw_inputs}
            height={22}
          />

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
              gap: '16px',
              marginTop: '16px',
              fontFamily: 'var(--font-display)',
              fontSize: '13px'
            }}
          >
            <div className="sheet-panel" style={{ padding: '12px' }}>
              <div style={{ color: 'var(--color-slate)' }}>Recency (35%)</div>
              <strong style={{ fontSize: '18px' }}>{repo.R}/100</strong>
              <div style={{ fontSize: '11px', color: 'var(--color-slate)', marginTop: '4px' }}>
                {repo.explanations?.recency || `Last commit ${Math.round(repo.raw_inputs?.R?.months_since_last_commit ?? 24)}mo ago`}
              </div>
            </div>

            <div className="sheet-panel" style={{ padding: '12px' }}>
              <div style={{ color: 'var(--color-slate)' }}>Responsiveness (25%)</div>
              <strong style={{ fontSize: '18px' }}>{repo.S}/100</strong>
              <div style={{ fontSize: '11px', color: 'var(--color-slate)', marginTop: '4px' }}>
                {repo.explanations?.responsiveness || 'Calculated from 24-month close rate'}
              </div>
            </div>

            <div className="sheet-panel" style={{ padding: '12px' }}>
              <div style={{ color: 'var(--color-slate)' }}>Contributor spread (15%)</div>
              <strong style={{ fontSize: '18px' }}>{repo.B}/100</strong>
              <div style={{ fontSize: '11px', color: 'var(--color-slate)', marginTop: '4px' }}>
                Bus factor {repo.bus_factor}
              </div>
            </div>

            <div className="sheet-panel" style={{ padding: '12px' }}>
              <div style={{ color: 'var(--color-slate)' }}>Hygiene (25%)</div>
              <strong style={{ fontSize: '18px' }}>{repo.H}/100</strong>
              <div style={{ fontSize: '11px', color: 'var(--color-slate)', marginTop: '4px' }}>
                {repo.explanations?.hygiene || (repo.license ? `License: ${repo.license}` : 'No open license')}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Linked Research Works */}
      <div className="sheet-panel">
        <h2 style={{ fontSize: 'var(--font-size-base)', marginBottom: '16px' }}>
          Linked research papers ({repo.linked_works.length})
        </h2>

        {repo.linked_works.length === 0 ? (
          <p style={{ color: 'var(--color-slate)' }}>No direct research papers linked.</p>
        ) : (
          repo.linked_works.map((pw) => (
            <div
              key={pw.doi}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                padding: '14px 0',
                borderBottom: '1px solid var(--color-rule)',
                gap: '16px'
              }}
            >
              <div>
                <strong style={{ fontSize: '15px' }}>{pw.title}</strong>
                <div
                  style={{
                    fontFamily: 'var(--font-display)',
                    fontSize: '12px',
                    color: 'var(--color-slate)',
                    marginTop: '2px'
                  }}
                >
                  DOI: {pw.doi} | Cited {pw.cited_by} times
                </div>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
                <GapGlyph
                  impact={pw.impact}
                  vitality={repo.vitality}
                  gap={pw.gap}
                  size="small"
                  showText={false}
                />
                <button
                  onClick={() => onSelectPaper(pw.doi)}
                  className="primary-btn"
                  style={{ fontSize: '12px', padding: '6px 12px' }}
                >
                  Inspect paper
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
