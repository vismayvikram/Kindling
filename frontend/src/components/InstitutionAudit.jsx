import React, { useState, useEffect } from 'react';
import StateGlyph from './StateGlyph';
import GapGlyph from './GapGlyph';
import { getInstitutionAudit, BudgetExhaustedError } from '../api/client';
import { adaptInstitutionAudit } from '../api/adapters';

const POPULAR_INSTITUTIONS = [
  { id: 'I97018004', name: 'Stanford University' },
  { id: 'I40120149', name: 'University of Oxford' },
  { id: 'I63966007', name: 'MIT' }
];

export default function InstitutionAudit({ onNavigatePaper, onNavigateBrief }) {
  const [selectedId, setSelectedId] = useState('I97018004');
  const [customId, setCustomId] = useState('');
  const [audit, setAudit] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [budgetExhausted, setBudgetExhausted] = useState(false);

  useEffect(() => {
    let isMounted = true;

    async function loadAudit() {
      setLoading(true);
      setError(null);
      setBudgetExhausted(false);

      try {
        const raw = await getInstitutionAudit(selectedId);
        if (isMounted) {
          const adapted = adaptInstitutionAudit(raw);
          const matched = POPULAR_INSTITUTIONS.find((i) => i.id === selectedId);
          if (matched) adapted.name = matched.name;
          setAudit(adapted);
        }
      } catch (err) {
        if (isMounted) {
          if (err instanceof BudgetExhaustedError || err.status === 429 || err.status === 403) {
            setBudgetExhausted(true);
          }
          setError(err.message || 'Failed to retrieve institution audit');
        }
      } finally {
        if (isMounted) setLoading(false);
      }
    }

    loadAudit();

    return () => {
      isMounted = false;
    };
  }, [selectedId]);

  const handleCustomSubmit = (e) => {
    e.preventDefault();
    if (customId.trim()) {
      setSelectedId(customId.trim());
    }
  };

  const dist = audit?.badge_distribution || { Healthy: 0, Fragile: 0, Dormant: 0, Unlinked: 0 };
  const totalScored = audit?.works_scored || 1;

  const pctHealthy = Math.round((dist.Healthy / totalScored) * 100) || 0;
  const pctFragile = Math.round((dist.Fragile / totalScored) * 100) || 0;
  const pctDormant = Math.round((dist.Dormant / totalScored) * 100) || 0;
  const pctUnlinked = Math.round((dist.Unlinked / totalScored) * 100) || 0;

  return (
    <div className="institution-audit-page" style={{ maxWidth: '960px', margin: '0 auto' }}>
      {/* Header and Print action */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'baseline',
          marginBottom: '24px',
          flexWrap: 'wrap',
          gap: '12px'
        }}
      >
        <div>
          <h1 style={{ fontSize: 'var(--font-size-2xl)', marginBottom: '6px' }}>
            Institution software vitality audit
          </h1>
          <p style={{ color: 'var(--color-slate)' }}>
            Evaluation of open research software health across published institutional works.
          </p>
        </div>

        <div className="no-print">
          <button
            onClick={() => window.print()}
            style={{ fontSize: '13px', padding: '8px 16px' }}
          >
            Print audit report
          </button>
        </div>
      </div>

      {budgetExhausted && (
        <div
          style={{
            padding: '12px 16px',
            marginBottom: '20px',
            background: 'var(--color-sheet)',
            border: '1px solid var(--color-rule)',
            borderRadius: 'var(--radius-sm)',
            fontSize: '13px'
          }}
        >
          Today's OpenAlex search budget is used up. Displaying cached institutional findings.
        </div>
      )}

      {/* Institution Picker and Custom OpenAlex ID Input */}
      <div className="no-print" style={{ marginBottom: '24px', display: 'flex', flexWrap: 'wrap', gap: '12px', alignItems: 'center' }}>
        <span style={{ fontSize: '13px', fontFamily: 'var(--font-display)', color: 'var(--color-slate)' }}>
          Select institution:
        </span>
        {POPULAR_INSTITUTIONS.map((inst) => (
          <button
            key={inst.id}
            onClick={() => setSelectedId(inst.id)}
            style={{
              background: selectedId === inst.id ? 'var(--color-iron)' : 'var(--color-sheet)',
              color: selectedId === inst.id ? 'var(--color-page)' : 'var(--color-iron)',
              border: '1px solid var(--color-rule)',
              fontSize: '13px'
            }}
          >
            {inst.name}
          </button>
        ))}

        <form onSubmit={handleCustomSubmit} style={{ display: 'inline-flex', gap: '6px' }}>
          <input
            type="text"
            value={customId}
            onChange={(e) => setCustomId(e.target.value)}
            placeholder="OpenAlex ID (e.g. I97018004)"
            style={{
              padding: '6px 10px',
              fontSize: '12px',
              border: '1px solid var(--color-rule)',
              borderRadius: 'var(--radius-sm)',
              background: 'var(--color-sheet)',
              color: 'var(--color-iron)'
            }}
          />
          <button type="submit" style={{ fontSize: '12px', padding: '6px 10px' }}>
            Audit ID
          </button>
        </form>
      </div>

      {loading && !audit ? (
        <div className="sheet-panel" style={{ padding: '48px', textAlign: 'left' }}>
          <h2>Auditing institutional works...</h2>
          <p style={{ color: 'var(--color-slate)' }}>Querying OpenAlex institution repository coverage and score distribution</p>
        </div>
      ) : error && !audit ? (
        <div className="sheet-panel" style={{ padding: '40px' }}>
          <h2>Audit request failed</h2>
          <p style={{ color: 'var(--color-slate)' }}>{error}</p>
        </div>
      ) : audit ? (
        <>
          {/* Main Audit Summary Sheet */}
          <div className="sheet-panel" style={{ marginBottom: '28px' }}>
            <div style={{ borderBottom: '1px solid var(--color-rule)', paddingBottom: '16px', marginBottom: '20px' }}>
              <h2 style={{ fontSize: 'var(--font-size-lg)', margin: 0 }}>
                {audit.name}
              </h2>
              <div
                style={{
                  fontFamily: 'var(--font-display)',
                  fontSize: '13px',
                  color: 'var(--color-slate)',
                  marginTop: '4px'
                }}
              >
                Sample size: {audit.total_works} works fetched | {audit.works_scored} scored in Kindling database | {audit.link_coverage_pct}% link coverage
              </div>
              {/* Cap Notice (STEP 3.8) */}
              {audit.capped_at && (
                <div
                  style={{
                    fontFamily: 'var(--font-display)',
                    fontSize: '12px',
                    color: 'var(--color-slate)',
                    marginTop: '6px',
                    fontStyle: 'italic'
                  }}
                >
                  Notice: audit is capped at {audit.capped_at} works to protect OpenAlex rate limit budget.
                </div>
              )}
            </div>

            {/* Stacked Column Histogram (SPEC 8.11) */}
            <div style={{ marginBottom: '24px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '8px' }}>
                <span style={{ fontWeight: 600, fontSize: '14px' }}>
                  Software vitality distribution across works
                </span>
                <span style={{ fontSize: '12px', fontFamily: 'var(--font-display)', color: 'var(--color-slate)' }}>
                  100% of scored cohort
                </span>
              </div>

              <div
                style={{
                  display: 'flex',
                  height: '32px',
                  borderRadius: 'var(--radius-sm)',
                  overflow: 'hidden',
                  marginBottom: '12px'
                }}
                role="img"
                aria-label={`Audit distribution: Healthy ${pctHealthy}%, Fragile ${pctFragile}%, Dormant ${pctDormant}%, Unlinked ${pctUnlinked}%`}
              >
                <div
                  style={{ flex: Math.max(0.01, dist.Healthy), background: '#FFB627', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
                  title={`Healthy: ${dist.Healthy} works (${pctHealthy}%)`}
                >
                  {pctHealthy > 8 && <span style={{ fontSize: '11px', fontWeight: 700, color: '#2A3140' }}>{pctHealthy}%</span>}
                </div>
                <div
                  style={{ flex: Math.max(0.01, dist.Fragile), background: '#B5301F', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
                  title={`Fragile: ${dist.Fragile} works (${pctFragile}%)`}
                >
                  {pctFragile > 8 && <span style={{ fontSize: '11px', fontWeight: 700, color: '#ffffff' }}>{pctFragile}%</span>}
                </div>
                <div
                  style={{ flex: Math.max(0.01, dist.Dormant), background: '#5A2B2A', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
                  title={`Dormant: ${dist.Dormant} works (${pctDormant}%)`}
                >
                  {pctDormant > 8 && <span style={{ fontSize: '11px', fontWeight: 700, color: '#ffffff' }}>{pctDormant}%</span>}
                </div>
                <div
                  style={{ flex: Math.max(0.01, dist.Unlinked), background: '#98A2AD', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
                  title={`Unlinked: ${dist.Unlinked} works (${pctUnlinked}%)`}
                >
                  {pctUnlinked > 8 && <span style={{ fontSize: '11px', fontWeight: 700, color: '#2A3140' }}>{pctUnlinked}%</span>}
                </div>
              </div>

              {/* Text Labels for chart accessibility (Quality floor) */}
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(4, 1fr)',
                  gap: '12px',
                  fontSize: '12px',
                  fontFamily: 'var(--font-display)'
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <StateGlyph state="Healthy" size={16} />
                  <span>Healthy: {dist.Healthy} ({pctHealthy}%)</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <StateGlyph state="Fragile" size={16} />
                  <span>Fragile: {dist.Fragile} ({pctFragile}%)</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <StateGlyph state="Dormant" size={16} />
                  <span>Dormant: {dist.Dormant} ({pctDormant}%)</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <StateGlyph state="Unlinked" size={16} />
                  <span>Unlinked: {dist.Unlinked} ({pctUnlinked}%)</span>
                </div>
              </div>
            </div>
          </div>

          {/* At-Risk Ledger Below (SPEC 8.11) */}
          <div className="sheet-panel" style={{ padding: '0 24px' }}>
            <div style={{ padding: '16px 0', borderBottom: '1px solid var(--color-rule)' }}>
              <h2 style={{ fontSize: 'var(--font-size-base)', margin: 0 }}>
                Most at-risk research repositories
              </h2>
              <div style={{ fontSize: '12px', color: 'var(--color-slate)', marginTop: '2px' }}>
                High institutional citation volume paired with neglected or dormant source code.
              </div>
            </div>

            {audit.at_risk.length === 0 ? (
              <div style={{ padding: '24px 0', color: 'var(--color-slate)', fontSize: '13px' }}>
                No at-risk repositories flagged in current scored sample.
              </div>
            ) : (
              audit.at_risk.map((item) => (
                <div
                  key={item.doi}
                  className="ledger-row"
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    padding: '16px 0',
                    gap: '16px'
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '14px' }}>
                    <StateGlyph state={item.badge} size={22} />
                    <div>
                      <strong style={{ fontSize: '15px' }}>{item.title}</strong>
                      <div
                        style={{
                          fontFamily: 'var(--font-display)',
                          fontSize: '12px',
                          color: 'var(--color-slate)',
                          marginTop: '2px'
                        }}
                      >
                        Repo: {item.repo_name}
                      </div>
                    </div>
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
                    <GapGlyph
                      impact={item.impact}
                      vitality={item.vitality}
                      gap={item.gap}
                      size="small"
                      showText={true}
                    />
                    <div className="no-print" style={{ display: 'flex', gap: '6px' }}>
                      <button
                        onClick={() => onNavigatePaper(item.doi)}
                        style={{ fontSize: '12px', padding: '6px 10px' }}
                      >
                        Paper
                      </button>
                      <button
                        onClick={() => onNavigateBrief(item.repo_name)}
                        className="primary-btn"
                        style={{ fontSize: '12px', padding: '6px 10px' }}
                      >
                        Brief
                      </button>
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </>
      ) : null}
    </div>
  );
}
