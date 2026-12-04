import React from 'react';

/**
 * BrandMark
 * SPEC 8.7:
 * Four short horizontal bars stacked like kindling sticks, each one shade lower on the heat ramp
 * from flame to ash, next to the wordmark "Kindling" in Anybody (narrow width, bold).
 */
export default function BrandMark({ size = 20, showText = true, className = '' }) {
  // 4 stacked bars with slight horizontal offsets like kindling sticks
  // Heat ramp stops: Flame core (#FFB627), Flame (#F26A21), Ember (#B5301F), Cold ash (#98A2AD)
  return (
    <div
      className={`brand-mark ${className}`}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '8px',
        textDecoration: 'none',
        color: 'var(--color-iron, #2A3140)'
      }}
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 24 24"
        style={{ flexShrink: 0, overflow: 'visible' }}
        role="img"
        aria-label="Kindling logo: four sticks on the heat ramp"
      >
        {/* Top stick: Flame core */}
        <rect x="2" y="3" width="16" height="3" rx="1.5" fill="#FFB627" />
        {/* Second stick: Flame */}
        <rect x="5" y="8" width="17" height="3" rx="1.5" fill="#F26A21" />
        {/* Third stick: Ember */}
        <rect x="1" y="13" width="18" height="3" rx="1.5" fill="#B5301F" />
        {/* Bottom stick: Cold ash */}
        <rect x="4" y="18" width="15" height="3" rx="1.5" fill="#98A2AD" />
      </svg>
      {showText && (
        <span
          style={{
            fontFamily: 'var(--font-display, Anybody)',
            fontWeight: 800,
            fontStretch: '75%',
            fontSize: '18px',
            letterSpacing: '-0.02em',
            lineHeight: 1
          }}
        >
          Kindling
        </span>
      )}
    </div>
  );
}

