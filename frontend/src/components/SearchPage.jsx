import React, { useState, useEffect } from 'react';
import StateGlyph from './StateGlyph';
import HeatStrip from './HeatStrip';
import GapGlyph from './GapGlyph';
import LinkLine from './LinkLine';
import { searchPapers, getPaper, getPaperStatus, BudgetExhaustedError } from '../api/client';
import { adaptSearchResult, adaptPaperDetails } from '../api/adapters';

export default function SearchPage({ onNavigate, initialQuery = '' }) {
  const [query, setQuery] = useState(initialQuery);
  const [selectedBadge, setSelectedBadge] = useState('all');
  const [field, setField] = useState('all');
  const [expandedDoi, setExpandedDoi] = useState(null);

  // Search state
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [budgetExhausted, setBudgetExhausted] = useState(false);

  // Lazy evaluation jobs: map of doi -> { status, step }
  const [evaluatingJobs, setEvaluatingJobs] = useState({});

  const executeSearch = async (searchQuery, fieldFilter) => {
    setLoading(true);
    setError(null);
    setBudgetExhausted(false);

    try {
      const data = await searchPapers({
        q: searchQuery,
        field: fieldFilter !== 'all' ? fieldFilter : null,
        limit: 25
      });
      const adapted = (data.results || []).map(adaptSearchResult);
      setResults(adapted);
    } catch (err) {
      if (err instanceof BudgetExhaustedError || err.status === 429 || err.status === 403) {
        setBudgetExhausted(true);
      }
      setError(err.message || 'Search execution failed');
      setResults([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    executeSearch(initialQuery, field);
  }, []);

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    executeSearch(query, field);
  };

  // Start on-demand linking and scoring job (SPEC 8.9, 8.12, STEP 3.2)
  const handleCheckCodeHealth = async (e, doi) => {
    e.stopPropagation();
    if (evaluatingJobs[doi]?.status === 'processing') return;

    setEvaluatingJobs((prev) => ({
      ...prev,
      [doi]: { status: 'processing', step: 'finding the repository' }
    }));

    try {
      // Initiates lazy link & score background task
      const initRes = await getPaper(doi);
      if (initRes.status === 'ready') {
        const full = adaptPaperDetails(initRes);
        setResults((prev) => prev.map((p) => (p.doi === doi ? { ...p, ...full } : p)));
        setEvaluatingJobs((prev) => ({ ...prev, [doi]: { status: 'completed' } }));
        return;
      }

      // Enter polling loop for status endpoint
      const pollInterval = setInterval(async () => {
        try {
          const statusRes = await getPaperStatus(doi);
          if (statusRes.status === 'completed') {
            clearInterval(pollInterval);
            const fresh = await getPaper(doi);
            const freshAdapted = adaptPaperDetails(fresh);
            setResults((prev) => prev.map((p) => (p.doi === doi ? { ...p, ...freshAdapted } : p)));
            setEvaluatingJobs((prev) => ({ ...prev, [doi]: { status: 'completed' } }));
          } else if (statusRes.status === 'failed') {
            clearInterval(pollInterval);
            setEvaluatingJobs((prev) => ({
              ...prev,
              [doi]: { status: 'failed', error: statusRes.error || 'Evaluation failed' }
            }));
          } else {
            // Update real step name from backend response (no faked timers)
            setEvaluatingJobs((prev) => ({
              ...prev,
              [doi]: { status: 'processing', step: statusRes.step || 'evaluating repository' }
            }));
          }
        } catch (_) {
          clearInterval(pollInterval);
        }
      }, 1500);
    } catch (err) {
      setEvaluatingJobs((prev) => ({
        ...prev,
        [doi]: { status: 'failed', error: err.message }
      }));
    }
  };

  const handleToggleExpand = (doi) => {
    setExpandedDoi((prev) => (prev === doi ? null : doi));
  };

  // Client-side badge filter on fetched results
  const filteredResults = selectedBadge === 'all'
    ? results
    : results.filter((r) => (r.badge || '').toLowerCase() === selectedBadge.toLowerCase());

  return (
    <div className="search-page">
      {/* Header / Query Area */}
      <div style={{ marginBottom: '32px' }}>
        <h1 style={{ fontSize: 'var(--font-size-2xl)', marginBottom: '12px' }}>
          Research papers and code vitality
        </h1>
        <p style={{ color: 'var(--color-slate)', marginBottom: '20px' }}>
          Researcher lens: search scholarly works to evaluate repository maintenance before adoption.
        </p>

        {/* Budget Exhausted Banner */}
        {budgetExhausted && (
          <div
            style={{
              padding: '12px 16px',
              marginBottom: '16px',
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

        {/* Search Input */}
        <form onSubmit={handleSearchSubmit} style={{ display: 'flex', gap: '12px', maxWidth: '680px', marginBottom: '16px' }}>
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search a topic or paste a DOI"
            style={{
              flex: 1,
              padding: '10px 14px',
              fontSize: 'var(--font-size-base)',
              fontFamily: 'var(--font-reading)',
              border: '1px solid var(--color-rule)',
              borderRadius: 'var(--radius-md)',
              background: 'var(--color-sheet)',
              color: 'var(--color-iron)'
            }}
            aria-label="Search query"
          />
          <button type="submit" className="primary-btn" style={{ padding: '10px 16px' }}>
            Search
          </button>
          {query && (
            <button
              type="button"
              onClick={() => {
                setQuery('');
                executeSearch('', field);
              }}
              style={{ padding: '10px 14px' }}
            >
              Clear
            </button>
          )}
        </form>

        {/* Filter Sentence and Count (SPEC 8.9) */}
        <div
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: 'var(--font-size-sm)',
            color: 'var(--color-slate)',
            display: 'flex',
            alignItems: 'center',
            gap: '12px',
            flexWrap: 'wrap'
          }}
        >
          <span>
            {loading ? 'Searching...' : `Showing ${filteredResults.length} papers ${query ? `matching "${query}"` : 'in index'}.`}
          </span>
          <span style={{ color: 'var(--color-rule)' }}>|</span>
          <span>Filter by state:</span>
          {['all', 'Healthy', 'Fragile', 'Dormant', 'Unchecked'].map((b) => (
            <button
              key={b}
              onClick={() => setSelectedBadge(b)}
              style={{
                background: selectedBadge === b ? 'var(--color-iron)' : 'transparent',
                color: selectedBadge === b ? 'var(--color-page)' : 'var(--color-slate)',
                border: selectedBadge === b ? '1px solid var(--color-iron)' : 'none',
                padding: '2px 8px',
                borderRadius: 'var(--radius-sm)',
                fontSize: '12px'
              }}
            >
              {b}
            </button>
          ))}
        </div>
      </div>

      {/* Ledger of Papers (SPEC 8.7, 8.9) */}
      <div className="sheet-panel" style={{ padding: '0 24px' }}>
        {loading && results.length === 0 ? (
          <div style={{ padding: '36px 0', textAlign: 'left', color: 'var(--color-slate)' }}>
            Retrieving research papers from OpenAlex...
          </div>
        ) : error && results.length === 0 ? (
          <div style={{ padding: '36px 0', textAlign: 'left', color: 'var(--color-slate)' }}>
            {error}
          </div>
        ) : filteredResults.length === 0 ? (
          <div style={{ padding: '36px 0', textAlign: 'left', color: 'var(--color-slate)' }}>
            No research papers found matching your query.
          </div>
        ) : (
          filteredResults.map((paper) => {
            const isExpanded = expandedDoi === paper.doi;
            const job = evaluatingJobs[paper.doi];
            const isChecking = job?.status === 'processing';
            const hasScore = paper.vitality != null;

            return (
              <div
                key={paper.doi || paper.openalex_id}
                className="ledger-row"
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '8px',
                  cursor: 'pointer'
                }}
                onClick={() => handleToggleExpand(paper.doi)}
                tabIndex={0}
                role="region"
                aria-expanded={isExpanded}
              >
                {/* Main Row Line */}
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '32px 1fr auto auto',
                    alignItems: 'center',
                    gap: '18px',
                    width: '100%'
                  }}
                >
                  {/* State Glyph */}
                  <div>
                    <StateGlyph state={hasScore ? paper.badge : 'Unlinked'} size={22} />
                  </div>

                  {/* Title & Metadata */}
                  <div>
                    <div
                      style={{
                        fontFamily: 'var(--font-reading)',
                        fontSize: '17px',
                        fontWeight: 600,
                        color: 'var(--color-iron)',
                        marginBottom: '4px'
                      }}
                    >
                      {paper.title}
                    </div>
                    <div
                      style={{
                        fontFamily: 'var(--font-display)',
                        fontSize: '13px',
                        color: 'var(--color-slate)',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '8px',
                        flexWrap: 'wrap'
                      }}
                    >
                      <span>{(paper.authors || []).slice(0, 3).join(', ')}{paper.authors?.length > 3 ? ' et al.' : ''}</span>
                      {paper.year && <span>({paper.year})</span>}
                      <span>Cited {paper.cited_by} times</span>
                      {paper.repo_name ? (
                        <>
                          <LinkLine confidence={paper.confidence} tier="citation_file" />
                          <span>{paper.repo_name}</span>
                        </>
                      ) : (
                        <span style={{ fontStyle: 'italic' }}>
                          {hasScore ? 'Unlinked' : 'Unchecked'}
                        </span>
                      )}
                    </div>

                    {/* Step name in plain text during background linking job (SPEC 8.12) */}
                    {isChecking && (
                      <div style={{ marginTop: '6px' }}>
                        <div style={{ fontSize: '12px', fontFamily: 'var(--font-display)', color: 'var(--color-slate)', marginBottom: '4px' }}>
                          Status: {job.step}...
                        </div>
                        <HeatStrip
                          scores={{
                            R: job.step === 'reading issues' ? 40 : 15,
                            S: job.step === 'reading issues' ? 30 : 10,
                            B: 0,
                            H: job.step === 'scoring' || job.step === 'reading issues' ? 25 : 0
                          }}
                          height={6}
                          interactive={false}
                        />
                      </div>
                    )}
                  </div>

                  {/* Gap Glyph */}
                  <div>
                    {hasScore && paper.repo_name ? (
                      <GapGlyph
                        impact={paper.gap != null && paper.vitality != null ? paper.gap + paper.vitality : 50}
                        vitality={paper.vitality}
                        gap={paper.gap}
                        size="small"
                        showText={false}
                      />
                    ) : (
                      <span style={{ fontSize: '12px', color: 'var(--color-slate)' }}>
                        {hasScore ? 'No code' : 'Unscored'}
                      </span>
                    )}
                  </div>

                  {/* Actions */}
                  <div style={{ display: 'flex', gap: '8px' }}>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        onNavigate(`paper/${encodeURIComponent(paper.doi)}`);
                      }}
                      className="primary-btn"
                      style={{ fontSize: '12px', padding: '6px 12px' }}
                    >
                      View paper
                    </button>
                    {!hasScore && !isChecking && (
                      <button
                        onClick={(e) => handleCheckCodeHealth(e, paper.doi)}
                        style={{ fontSize: '12px', padding: '6px 10px' }}
                      >
                        Check code health
                      </button>
                    )}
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
                    <div style={{ marginBottom: '8px' }}>
                      <strong>DOI:</strong> <span>{paper.doi}</span>
                    </div>

                    {paper.repo_name ? (
                      <div>
                        <div style={{ marginBottom: '6px', fontWeight: 600 }}>
                          Code vitality score: {paper.vitality}/100 ({paper.badge})
                        </div>
                        <HeatStrip
                          scores={{
                            R: paper.vitality,
                            S: paper.vitality,
                            B: paper.vitality,
                            H: paper.vitality,
                            vitality: paper.vitality
                          }}
                          height={12}
                        />
                      </div>
                    ) : (
                      <div style={{ color: 'var(--color-slate)' }}>
                        {hasScore
                          ? 'No code found for this paper. We looked in the abstract, citation files and repository search.'
                          : 'This paper has not been scored yet. Click "Check code health" to link its repository and compute its vitality reading.'}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
