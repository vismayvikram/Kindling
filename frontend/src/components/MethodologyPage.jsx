import React, { useState, useEffect } from 'react';
import HeatStrip from './HeatStrip';
import GapGlyph from './GapGlyph';
import StateGlyph from './StateGlyph';
import { getMethodologyWorkedExample } from '../api/client';

export default function MethodologyPage({ onBack, onNavigatePaper }) {
  const [example, setExample] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let isMounted = true;

    async function loadExample() {
      setLoading(true);
      setError(null);

      try {
        const data = await getMethodologyWorkedExample();
        if (isMounted) setExample(data);
      } catch (err) {
        if (isMounted) setError(err.message || 'Failed to load live worked example');
      } finally {
        if (isMounted) setLoading(false);
      }
    }

    loadExample();

    return () => {
      isMounted = false;
    };
  }, []);

  return (
    <div className="methodology-page" style={{ maxWidth: '840px', margin: '0 auto' }}>
      <div style={{ marginBottom: '20px' }}>
        <button onClick={onBack} style={{ fontSize: '13px', padding: '6px 12px' }}>
          Back
        </button>
      </div>

      <article className="sheet-panel" style={{ padding: '36px' }}>
        <h1
          style={{
            fontFamily: 'var(--font-reading)',
            fontSize: 'var(--font-size-2xl)',
            marginBottom: '12px',
            color: 'var(--color-iron)'
          }}
        >
          Kindling measurement methodology
        </h1>

        <p
          style={{
            fontFamily: 'var(--font-reading)',
            fontSize: '17px',
            color: 'var(--color-slate)',
            marginBottom: '32px',
            lineHeight: 1.6
          }}
        >
          Kindling is a deterministic scoring framework that maps software vitality onto scholarly impact. All formulas are transparent and contain no nondeterministic heuristics or LLMs.
        </p>

        {/* 1. CODE VITALITY FORMULA */}
        <section style={{ marginBottom: '36px' }}>
          <h2 style={{ fontSize: 'var(--font-size-lg)', marginBottom: '12px' }}>
            1. Code vitality score
          </h2>

          <div
            style={{
              padding: '16px 20px',
              background: 'var(--color-page)',
              borderLeft: '4px solid var(--color-iron)',
              borderRadius: 'var(--radius-sm)',
              fontFamily: 'var(--font-display)',
              fontSize: '15px',
              marginBottom: '16px'
            }}
          >
            V = 0.35 &times; R + 0.25 &times; S + 0.15 &times; B + 0.25 &times; H
          </div>

          <p style={{ marginBottom: '14px' }}>
            Vitality is bounded within [0, 100], composed of four orthogonal maintenance dimensions:
          </p>

          <ul style={{ paddingLeft: '20px', color: 'var(--color-iron)', lineHeight: 1.7, marginBottom: '16px' }}>
            <li>
              <strong>Recency (R, 35% weight):</strong> Evaluates months since the most recent commit on the default branch using exponential decay. Archived repositories immediately drop to R = 0.
            </li>
            <li>
              <strong>Responsiveness (S, 25% weight):</strong> Measures the 24-month issue resolution close rate, adjusted by median response times. Repositories with insufficient issue volume default to a neutral prior.
            </li>
            <li>
              <strong>Contributor spread (B, 15% weight):</strong> Quantifies committer distribution over commits in the last 36 months, reporting both top-contributor concentration and the repository bus factor.
            </li>
            <li>
              <strong>Hygiene (H, 25% weight):</strong> Five explicit 20-point factors: open-source license presence (+20), runnable installation documentation (+20), CI workflow directory (+20), CITATION.cff (+20), and dependency lockfile or pinned dependencies (+20).
            </li>
          </ul>
        </section>

        {/* 2. STATE CLASSIFICATION */}
        <section style={{ marginBottom: '36px' }}>
          <h2 style={{ fontSize: 'var(--font-size-lg)', marginBottom: '12px' }}>
            2. State badge taxonomy
          </h2>

          <p style={{ marginBottom: '16px' }}>
            Repositories are categorized into deterministic discrete states:
          </p>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px', marginBottom: '20px' }}>
            <div style={{ padding: '12px 16px', border: '1px solid var(--color-rule)', borderRadius: 'var(--radius-sm)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '4px' }}>
                <StateGlyph state="Healthy" size={18} />
                <strong>Healthy</strong>
              </div>
              <span style={{ fontSize: '13px', color: 'var(--color-slate)' }}>
                Vitality &ge; 70, active commit within 12 months, and unarchived.
              </span>
            </div>

            <div style={{ padding: '12px 16px', border: '1px solid var(--color-rule)', borderRadius: 'var(--radius-sm)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '4px' }}>
                <StateGlyph state="Fragile" size={18} />
                <strong>Fragile</strong>
              </div>
              <span style={{ fontSize: '13px', color: 'var(--color-slate)' }}>
                Vitality &lt; 70, but commits present within the last 24 months.
              </span>
            </div>

            <div style={{ padding: '12px 16px', border: '1px solid var(--color-rule)', borderRadius: 'var(--radius-sm)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '4px' }}>
                <StateGlyph state="Dormant" size={18} />
                <strong>Dormant</strong>
              </div>
              <span style={{ fontSize: '13px', color: 'var(--color-slate)' }}>
                No commits for over 24 months, or repository is marked archived.
              </span>
            </div>

            <div style={{ padding: '12px 16px', border: '1px solid var(--color-rule)', borderRadius: 'var(--radius-sm)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '4px' }}>
                <StateGlyph state="Unlinked" size={18} />
                <strong>Unlinked</strong>
              </div>
              <span style={{ fontSize: '13px', color: 'var(--color-slate)' }}>
                No public repository identified. Not on the heat ramp.
              </span>
            </div>
          </div>
        </section>

        {/* 3. IMPACT AND NEGLECT GAP */}
        <section style={{ marginBottom: '36px' }}>
          <h2 style={{ fontSize: 'var(--font-size-lg)', marginBottom: '12px' }}>
            3. Paper impact and the Neglect Gap
          </h2>

          <div
            style={{
              padding: '16px 20px',
              background: 'var(--color-page)',
              borderLeft: '4px solid var(--color-iron)',
              borderRadius: 'var(--radius-sm)',
              fontFamily: 'var(--font-display)',
              fontSize: '15px',
              marginBottom: '16px'
            }}
          >
            Neglect Gap = max(0, Impact &minus; Vitality)
          </div>

          <p style={{ lineHeight: 1.6, marginBottom: '14px' }}>
            Impact (I) is derived from OpenAlex citation percentiles normalized by publication field and year. When a paper achieves high scientific adoption while its implementation decays to ash, the resulting Neglect Gap identifies a prime candidate for community adoption.
          </p>
        </section>

        {/* 4. WORKED REAL EXAMPLE FETCHED FROM LIVE API (STEP 3.9) */}
        <section style={{ marginBottom: '36px' }}>
          <h2 style={{ fontSize: 'var(--font-size-lg)', marginBottom: '12px' }}>
            4. Worked real example: {example?.paper_title || 'Record calculation'}
          </h2>

          {loading ? (
            <p style={{ color: 'var(--color-slate)' }}>Loading real worked example record from database...</p>
          ) : error || !example ? (
            <p style={{ color: 'var(--color-slate)' }}>{error || 'Worked example unavailable.'}</p>
          ) : (
            <div
              style={{
                padding: '20px',
                border: '1px solid var(--color-rule)',
                borderRadius: 'var(--radius-md)',
                background: 'var(--color-sheet)',
                marginBottom: '16px'
              }}
            >
              <div style={{ marginBottom: '12px' }}>
                <strong>{example.paper_title}</strong> (DOI: {example.doi})
              </div>

              <div style={{ display: 'flex', gap: '24px', alignItems: 'center', marginBottom: '16px' }}>
                <GapGlyph
                  impact={example.impact}
                  vitality={example.vitality}
                  gap={example.neglect_gap}
                  size="large"
                />
                <div style={{ flex: 1 }}>
                  <HeatStrip
                    scores={{
                      R: example.sub_scores.R.value,
                      S: example.sub_scores.S.value,
                      B: example.sub_scores.B.value,
                      H: example.sub_scores.H.value,
                      vitality: example.vitality
                    }}
                    height={18}
                  />
                </div>
              </div>

              {/* Arithmetic table */}
              <table style={{ width: '100%', fontSize: '13px', borderCollapse: 'collapse', textAlign: 'left' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--color-rule)', color: 'var(--color-slate)' }}>
                    <th style={{ padding: '6px 0' }}>Component</th>
                    <th>Weight</th>
                    <th>Score</th>
                    <th>Contribution</th>
                    <th>Evidence</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(example.sub_scores).map(([k, sub]) => (
                    <tr key={k} style={{ borderBottom: '1px solid var(--color-rule)' }}>
                      <td style={{ padding: '8px 0', fontWeight: 600 }}>{sub.name}</td>
                      <td>{sub.weight}</td>
                      <td>{sub.value}/100</td>
                      <td>{sub.weighted}</td>
                      <td style={{ color: 'var(--color-slate)', fontSize: '12px' }}>{sub.reason}</td>
                    </tr>
                  ))}
                  <tr>
                    <td style={{ padding: '8px 0', fontWeight: 700 }}>Total Vitality</td>
                    <td>1.00</td>
                    <td>{example.vitality}/100</td>
                    <td style={{ fontWeight: 700 }}>{example.vitality}</td>
                    <td style={{ fontStyle: 'italic' }}>Badge: {example.badge}</td>
                  </tr>
                </tbody>
              </table>

              <div style={{ marginTop: '16px' }}>
                <button
                  onClick={() => onNavigatePaper(example.doi)}
                  className="primary-btn"
                  style={{ fontSize: '12px' }}
                >
                  Inspect paper record
                </button>
              </div>
            </div>
          )}
        </section>

        {/* 5. WHAT THIS CAN'T TELL YOU (SPEC 8.11) */}
        <section>
          <h2 style={{ fontSize: 'var(--font-size-lg)', marginBottom: '12px' }}>
            5. What this can't tell you
          </h2>

          <div
            style={{
              padding: '16px 20px',
              borderLeft: '4px solid var(--color-rule)',
              color: 'var(--color-slate)',
              fontSize: '14px',
              lineHeight: 1.7
            }}
          >
            <p style={{ marginBottom: '10px' }}>
              Kindling measures operational activity and software hygiene, not conceptual truth or mathematical soundness. A dormant repository may contain flawless, mathematically complete algorithms that require zero updates.
            </p>
            <p style={{ marginBottom: '10px' }}>
              Furthermore, private enterprise codebases or forks cannot be discovered via public APIs. A low vitality reading indicates that the public repository is unmaintained, not that the method has ceased to be useful.
            </p>
            <p style={{ margin: 0 }}>
              Always inspect the original paper and repository issue tracker before making adoption or deprecation decisions.
            </p>
          </div>
        </section>
      </article>
    </div>
  );
}
