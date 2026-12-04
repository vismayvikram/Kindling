import React from 'react';

/**
 * StateGlyph
 * SPEC 8.7:
 * Four custom 24 px glyphs drawn with one consistent 1.5 px stroke:
 * - Healthy: a steady, closed flame.
 * - Fragile: an open flame outline with a visible gap in its base.
 * - Dormant: a solid ash-grey ring with a single crossed hatch.
 * - Unlinked: a dashed empty circle.
 * - Revived: a small flame inside a ring, shown beside Dormant.
 */
export default function StateGlyph({
  state = 'Unlinked',
  size = 24,
  showLabel = false,
  className = ''
}) {
  const normState = (state || 'Unlinked').toLowerCase();
  const strokeWidth = 1.5;

  let glyph = null;
  let strokeColor = 'currentColor';
  let labelText = 'Unlinked';

  if (normState === 'healthy') {
    labelText = 'Healthy';
    strokeColor = '#F26A21';
    glyph = (
      // Closed steady flame
      <path
        d="M 12 3 C 12 3 7 8 7 14 C 7 17.5 9.2 20.5 12 20.5 C 14.8 20.5 17 17.5 17 14 C 17 8 12 3 12 3 Z"
        fill="none"
        stroke={strokeColor}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    );
  } else if (normState === 'fragile') {
    labelText = 'Fragile';
    strokeColor = '#B5301F';
    glyph = (
      // Open flame outline with visible gap at base (ends do not meet at bottom)
      <path
        d="M 12 3 C 12 3 7 8 7 14 C 7 16.5 8.2 18.8 10 19.8 M 14 19.8 C 15.8 18.8 17 16.5 17 14 C 17 8 12 3 12 3"
        fill="none"
        stroke={strokeColor}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    );
  } else if (normState === 'dormant') {
    labelText = 'Dormant';
    strokeColor = '#98A2AD';
    glyph = (
      // Solid ash ring with single crossed diagonal hatch
      <g stroke={strokeColor} strokeWidth={strokeWidth} fill="none">
        <circle cx="12" cy="12" r="8" />
        <line x1="6.3" y1="17.7" x2="17.7" y2="6.3" strokeLinecap="round" />
      </g>
    );
  } else if (normState === 'revived') {
    labelText = 'Revived';
    strokeColor = '#F26A21';
    glyph = (
      // Ring with small flame inside
      <g strokeWidth={strokeWidth} fill="none">
        <circle cx="12" cy="12" r="8.5" stroke="#98A2AD" />
        <path
          d="M 12 7 C 12 7 9.5 9.8 9.5 13 C 9.5 14.8 10.6 16 12 16 C 13.4 16 14.5 14.8 14.5 13 C 14.5 9.8 12 7 12 7 Z"
          stroke={strokeColor}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </g>
    );
  } else {
    // Unlinked or unknown: dashed empty circle
    labelText = 'Unlinked';
    strokeColor = 'var(--color-slate, #5B6573)';
    glyph = (
      <circle
        cx="12"
        cy="12"
        r="8"
        fill="none"
        stroke={strokeColor}
        strokeWidth={strokeWidth}
        strokeDasharray="3 3"
      />
    );
  }

  return (
    <span
      className={`state-glyph-wrapper ${className}`}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '6px',
        verticalAlign: 'middle'
      }}
      title={labelText}
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 24 24"
        role="img"
        aria-label={`State: ${labelText}`}
        style={{ flexShrink: 0, overflow: 'visible' }}
      >
        {glyph}
      </svg>
      {showLabel && (
        <span
          className="state-label"
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '14px',
            color: strokeColor === 'currentColor' ? 'var(--color-iron)' : strokeColor,
            lineHeight: 1
          }}
        >
          {labelText}
        </span>
      )}
    </span>
  );
}

