import React from 'react';
import BrandMark from './BrandMark';

/**
 * Header
 * SPEC 8.8, 8.11:
 * - Brand mark on left
 * - Lens toggle: a pill-shaped segmented control (the only fully round shape)
 *   with the labels "Use research" and "Fix research code".
 * - Simple clean navigation & theme toggle
 */
export default function Header({
  currentRoute,
  onNavigate,
  lens,
  onSelectLens,
  theme,
  onToggleTheme
}) {
  return (
    <header
      style={{
        borderBottom: '1px solid var(--color-rule)',
        background: 'var(--color-sheet)',
        position: 'sticky',
        top: 0,
        zIndex: 50
      }}
    >
      <div
        style={{
          maxWidth: '1240px',
          margin: '0 auto',
          padding: '12px 32px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '16px'
        }}
      >
        {/* Brand */}
        <button
          onClick={() => onNavigate('landing')}
          style={{
            background: 'none',
            border: 'none',
            padding: 0,
            cursor: 'pointer',
            textAlign: 'left'
          }}
          aria-label="Kindling home"
        >
          <BrandMark size={22} showText={true} />
        </button>

        {/* Center: Lens toggle (the only fully round control) */}
        <div className="lens-toggle" role="group" aria-label="Perspective selection">
          <button
            className={`lens-toggle-btn ${lens === 'researcher' ? 'active' : ''}`}
            onClick={() => {
              onSelectLens('researcher');
              if (currentRoute === 'orphans') onNavigate('search');
            }}
            aria-pressed={lens === 'researcher'}
          >
            Use research
          </button>
          <button
            className={`lens-toggle-btn ${lens === 'contributor' ? 'active' : ''}`}
            onClick={() => {
              onSelectLens('contributor');
              onNavigate('orphans');
            }}
            aria-pressed={lens === 'contributor'}
          >
            Fix research code
          </button>
        </div>

        {/* Right nav & theme */}
        <nav
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '18px',
            fontFamily: 'var(--font-display)',
            fontSize: 'var(--font-size-sm)'
          }}
          aria-label="Main navigation"
        >
          <button
            onClick={() => onNavigate('search')}
            style={{
              background: 'none',
              border: 'none',
              padding: '4px 6px',
              color: currentRoute === 'search' ? 'var(--color-iron)' : 'var(--color-slate)',
              fontWeight: currentRoute === 'search' ? 700 : 500
            }}
          >
            Search
          </button>
          <button
            onClick={() => onNavigate('orphans')}
            style={{
              background: 'none',
              border: 'none',
              padding: '4px 6px',
              color: currentRoute === 'orphans' ? 'var(--color-iron)' : 'var(--color-slate)',
              fontWeight: currentRoute === 'orphans' ? 700 : 500
            }}
          >
            Orphan board
          </button>
          <button
            onClick={() => onNavigate('audit')}
            style={{
              background: 'none',
              border: 'none',
              padding: '4px 6px',
              color: currentRoute === 'audit' ? 'var(--color-iron)' : 'var(--color-slate)',
              fontWeight: currentRoute === 'audit' ? 700 : 500
            }}
          >
            Institution audit
          </button>
          <button
            onClick={() => onNavigate('methodology')}
            style={{
              background: 'none',
              border: 'none',
              padding: '4px 6px',
              color: currentRoute === 'methodology' ? 'var(--color-iron)' : 'var(--color-slate)',
              fontWeight: currentRoute === 'methodology' ? 700 : 500
            }}
          >
            Methodology
          </button>

          {/* Theme switch */}
          <button
            onClick={onToggleTheme}
            style={{
              padding: '4px 10px',
              borderRadius: 'var(--radius-sm)',
              fontSize: '12px'
            }}
            aria-label={`Switch to ${theme === 'dark' ? 'light' : 'night'} theme`}
          >
            {theme === 'dark' ? 'Light theme' : 'Night theme'}
          </button>
        </nav>
      </div>
    </header>
  );
}
