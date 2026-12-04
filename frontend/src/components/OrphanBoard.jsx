import React, { useState, useEffect } from 'react';
import StateGlyph from './StateGlyph';
import HeatStrip from './HeatStrip';
import GapGlyph from './GapGlyph';
import LinkLine from './LinkLine';
import { getOrphans, BudgetExhaustedError } from '../api/client';
import { adaptOrphan } from '../api/adapters';

export default function OrphanBoard({ onNavigateBrief, onNavigatePaper }) {
  // Parse initial filter params from hash URL query
  const getInitialParams = () => {
    const hash = window.location.hash;
    const qIndex = hash.indexOf('?');
    if (qIndex !== -1) {
      const search = new URLSearchParams(hash.slice(qIndex));
      return {
        field: search.get('field') || 'all',
        difficulty: search.get('difficulty') || 'all',
        license: search.get('license_status') || 'all',
        minConf: search.get('min_conf') ? parseFloat(search.get('min_conf')) : 0.65
      };
    }
    return { field: 'all', difficulty: 'all', license: 'all', minConf: 0.65 };
  };

  const initial = getInitialParams();
  const [selectedField, setSelectedField] = useState(initial.field);
  const [selectedDifficulty, setSelectedDifficulty] = useState(initial.difficulty);
  const [selectedLicense, setSelectedLicense] = useState(initial.license);
  const [minConf, setMinConf] = useState(initial.minConf);
  const [expandedRank, setExpandedRank] = useState(null);

  // Live state
  const [orphans, setOrphans] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [budgetExhausted, setBudgetExhausted] = useState(false);

  // Sync state to URL and fetch from backend (STEP 3.4)
  useEffect(() => {
    // Reflect filters in URL
    const params = new URLSearchParams();
    if (selectedField !== 'all') params.set('field', selectedField);
    if (selectedDifficulty !== 'all') params.set('difficulty', selectedDifficulty);
    if (selectedLicense !== 'all') params.set('license_status', selectedLicense);
    if (minConf !== 0.65) params.set('min_conf', String(minConf));

    const paramStr = params.toString();
    const newHash = `#/orphans${paramStr ? `?${paramStr}` : ''}`;
    if (window.location.hash !== newHash) {
      window.history.replaceState(null, '', newHash);
    }

    // Fetch from real server
    let isMounted = true;
    async function fetchServerOrphans() {
      setLoading(true);
      setError(null);
      setBudgetExhausted(false);

      try {
        const data = await getOrphans({
          field: selectedField !== 'all' ? selectedField : null,
          difficulty: selectedDifficulty !== 'all' ? selectedDifficulty : null,
          license_status: selectedLicense !== 'all' ? selectedLicense : null,
          min_conf: minConf,
          limit: 50
        });

        if (isMounted) {
          const adapted = (data.results || []).map((o, idx) => adaptOrphan(o, idx + 1));
          setOrphans(adapted);
        }
      } catch (err) {
        if (isMounted) {
          if (err instanceof BudgetExhaustedError || err.status === 429 || err.status === 403) {
            setBudgetExhausted(true);
          }
          setError(err.message || 'Failed to load orphan board');
        }
      } finally {
        if (isMounted) setLoading(false);
      }
    }

    fetchServerOrphans();

    return () => {
      isMounted = false;
    };
  }, [selectedField, selectedDifficulty, selectedLicense, minConf]);

  const renderDifficultyPips = (diff) => {
    const d = (diff || 'medium').toLowerCase();
    const count = d === 'easy' ? 1 : d === 'medium' ? 2 : 3;
    return (
      <span
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: '4px',
          fontFamily: 'var(--font-display)',
          fontSize: '12px'
        }}
      >
        <span style={{ display: 'inline-flex', gap: '2px' }} aria-hidden="true">
          {[1, 2, 3].map((pip) => (
            <span
              key={pip}
              style={{
                display: 'inline-block',
                width: '6px',
                height: '6px',
                borderRadius: '50%',
                background: pip <= count ? 'var(--color-iron)' : 'var(--color-rule)'
              }}
            />
          ))}
        </span>
        <span style={{ color: 'var(--color-slate)' }}>{d}</span>
      </span>
    );
  };

  const renderLicenseNotice = (lic, licenseFlag) => {
    if (licenseFlag === 'License-blocked' || !lic || lic === 'None' || lic === 'NOASSERTION') {
      return (
        <span style={{ color: 'var(--color-slate)', fontStyle: 'italic', fontSize: '12px' }}>
          license missing, ask the author first
        </span>
      );
    }
    return (
      <span style={{ color: 'var(--color-slate)', fontSize: '12px' }}>
        {lic}
      </span>
    );
  };

  return (
    <div className="orphan-board-page">
      <div style={{ marginBottom: '28px' }}>
        <h1 style={{ fontSize: 'var(--font-size-2xl)', marginBottom: '8px' }}>
          Orphan board
        </h1>
        <p style={{ color: 'var(--color-slate)' }}>
          Contributor lens: research software ranked by Neglect Gap (high paper impact vs low code vitality).
        </p>

        {budgetExhausted && (
          <div
            style={{
              padding: '10px 16px',
              marginTop: '12px',
              background: 'var(--color-sheet)',
              border: '1px solid var(--color-rule)',
              borderRadius: 'var(--radius-sm)',
              fontSize: '13px',
              color: 'var(--color-iron)'
            }}
          >
            Today's search budget is used up. Showing cached orphan records.
          </div>
        )}
      </div>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '220px 1fr',
          gap: '32px',
          alignItems: 'start'
        }}
      >
        {/* NARROW FILTER RAIL (SPEC 8.10, STEP 3.4) */}
        <aside
          className="sheet-panel"
          style={{ padding: '20px', fontSize: '13px', position: 'sticky', top: '80px' }}
        >
          <div style={{ fontWeight: 600, marginBottom: '14px', fontSize: '14px' }}>
            Server filters
          </div>

          {/* Difficulty */}
          <div style={{ marginBottom: '18px' }}>
            <div style={{ color: 'var(--color-slate)', marginBottom: '6px' }}>Difficulty:</div>
            {['all', 'easy', 'medium', 'hard'].map((lvl) => (
              <label key={lvl} style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '4px', cursor: 'pointer' }}>
                <input
                  type="radio"
                  name="difficulty"
                  checked={selectedDifficulty === lvl}
                  onChange={() => setSelectedDifficulty(lvl)}
                />
                <span>{lvl === 'all' ? 'All levels' : lvl}</span>
              </label>
            ))}
          </div>

          {/* License Status */}
          <div style={{ marginBottom: '18px' }}>
            <div style={{ color: 'var(--color-slate)', marginBottom: '6px' }}>License status:</div>
            {[
              { id: 'all', label: 'All licenses' },
              { id: 'licensed', label: 'Open license' },
              { id: 'unlicensed', label: 'License missing' }
            ].map((item) => (
              <label key={item.id} style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '4px', cursor: 'pointer' }}>
                <input
                  type="radio"
                  name="license"
                  checked={selectedLicense === item.id}
                  onChange={() => setSelectedLicense(item.id)}
                />
                <span>{item.label}</span>
              </label>
            ))}
          </div>

          {/* Match Confidence */}
          <div style={{ marginBottom: '18px' }}>
            <div style={{ color: 'var(--color-slate)', marginBottom: '6px' }}>Min confidence: {minConf}</div>
            <input
              type="range"
              min="0.5"
              max="0.9"
              step="0.05"
              value={minConf}
              onChange={(e) => setMinConf(parseFloat(e.target.value))}
              style={{ width: '100%' }}
            />
          </div>

          {/* Reset button */}
          <button
            onClick={() => {
              setSelectedDifficulty('all');
              setSelectedLicense('all');
              setSelectedField('all');
              setMinConf(0.65);
            }}
            style={{ width: '100%', fontSize: '12px' }}
          >
            Reset filters
          </button>
        </aside>

        {/* MAIN WORK BOARD LEDGER (SPEC 8.10) */}
        <main className="sheet-panel" style={{ padding: '0 24px' }}>
          <div
            style={{
              padding: '16px 0',
              borderBottom: '1px solid var(--color-rule)',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'baseline',
              fontSize: '13px',
              color: 'var(--color-slate)'
            }}
          >
            <span>
              {loading ? 'Querying orphan board...' : `Showing ${orphans.length} orphaned repositories sorted by Neglect Gap`}
            </span>
          </div>

          {loading && orphans.length === 0 ? (
            <div style={{ padding: '36px 0', color: 'var(--color-slate)' }}>
              Loading orphan repositories from database...
            </div>
          ) : error && orphans.length === 0 ? (
            <div style={{ padding: '36px 0', color: 'var(--color-slate)' }}>
              {error}
            </div>
          ) : orphans.length === 0 ? (
            <div style={{ padding: '36px 0', color: 'var(--color-slate)' }}>
              No repositories match current filter criteria.
            </div>
          ) : (
            orphans.map((orphan) => {
              const isExpanded = expandedRank === orphan.rank;
              return (
                <div
                  key={orphan.doi || orphan.work_id}
                  className="ledger-row"
                  style={{
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '10px',
                    cursor: 'pointer'
                  }}
                  onClick={() => setExpandedRank(isExpanded ? null : orphan.rank)}
                  tabIndex={0}
                  role="region"
                  aria-expanded={isExpanded}
                >
                  {/* Ledger Row Line */}
                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: '36px 28px 1fr auto auto',
                      alignItems: 'center',
                      gap: '16px',
                      width: '100%'
                    }}
                  >
                    {/* Visible Rank Number */}
                    <div
                      style={{
                        fontFamily: 'var(--font-display)',
                        fontWeight: 700,
                        fontSize: '16px',
                        color: 'var(--color-slate)'
                      }}
                    >
                      #{orphan.rank}
                    </div>

                    {/* State Glyph */}
                    <div>
                      <StateGlyph state={orphan.badge} size={22} />
                    </div>

                    {/* Repo & Paper Info */}
                    <div>
                      <div
                        style={{
                          fontFamily: 'var(--font-display)',
                          fontSize: '16px',
                          fontWeight: 700,
                          color: 'var(--color-iron)',
                          marginBottom: '2px'
                        }}
                      >
                        {orphan.repo_name}
                      </div>

                      <div
                        style={{
                          fontFamily: 'var(--font-reading)',
                          fontSize: '14px',
                          color: 'var(--color-iron)',
                          marginBottom: '4px'
                        }}
                      >
                        {orphan.title}
                      </div>

                      {/* Contributor lens metadata: difficulty pips, license, depend count */}
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: '16px',
                          flexWrap: 'wrap',
                          fontFamily: 'var(--font-display)',
                          fontSize: '12px'
                        }}
                      >
                        {renderDifficultyPips(orphan.difficulty)}
                        {renderLicenseNotice(orphan.license, orphan.license_flag)}
                        <span style={{ color: 'var(--color-slate)' }}>
                          {orphan.researchers_depend} researchers depend on this
                        </span>
                        <LinkLine confidence={orphan.confidence} tier={orphan.tier} />
                      </div>
                    </div>

                    {/* Neglect Gap Glyph */}
                    <div>
                      <GapGlyph
                        impact={orphan.impact}
                        vitality={orphan.vitality}
                        gap={orphan.gap}
                        size="small"
                        showText={true}
                      />
                    </div>

                    {/* Actions */}
                    <div style={{ display: 'flex', gap: '8px' }}>
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          onNavigateBrief(orphan.repo_name);
                        }}
                        className="primary-btn"
                        style={{ fontSize: '12px', padding: '6px 12px' }}
                      >
                        Adoption brief
                      </button>
                    </div>
                  </div>

                  {/* Expanded Row Sheet */}
                  {isExpanded && (
                    <div
                      style={{
                        marginTop: '12px',
                        padding: '16px',
                        background: 'var(--color-page)',
                        borderRadius: 'var(--radius-sm)',
                        border: '1px solid var(--color-rule)',
                        fontSize: '13px'
                      }}
                      onClick={(e) => e.stopPropagation()}
                    >
                      <div style={{ marginBottom: '10px' }}>
                        <strong>Vitality meter (vitality {orphan.vitality}/100, impact {orphan.impact}/100):</strong>
                        <div style={{ marginTop: '6px' }}>
                          <HeatStrip
                            scores={{
                              R: orphan.raw_inputs?.V?.R ?? 0,
                              S: orphan.raw_inputs?.V?.S ?? 24,
                              B: orphan.raw_inputs?.V?.B ?? 0,
                              H: orphan.raw_inputs?.V?.H ?? 40,
                              vitality: orphan.vitality
                            }}
                            rawInputs={orphan.raw_inputs}
                            height={14}
                          />
                        </div>
                      </div>

                      <div style={{ marginBottom: '12px' }}>
                        <div style={{ fontWeight: 600, marginBottom: '6px' }}>Status summary:</div>
                        <p style={{ color: 'var(--color-slate)', margin: 0 }}>
                          High neglect gap ({orphan.gap}) indicates that this code is heavily relied upon by literature citations but lacks maintenance. Open adoption brief to see modernization plan.
                        </p>
                      </div>

                      <div style={{ display: 'flex', gap: '10px' }}>
                        <button
                          onClick={() => onNavigateBrief(orphan.repo_name)}
                          className="primary-btn"
                          style={{ fontSize: '12px' }}
                        >
                          Generate full adoption brief
                        </button>
                        <button
                          onClick={() => onNavigatePaper(orphan.doi)}
                          style={{ fontSize: '12px' }}
                        >
                          View source paper
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </main>
      </div>
    </div>
  );
}
