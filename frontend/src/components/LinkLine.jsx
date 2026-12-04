import React from 'react';

/**
 * LinkLine
 * SPEC 8.7:
 * A short line joining the paper to its repository name, with its style encoding match confidence:
 * - solid for high (confidence >= 0.85)
 * - dashed for medium (confidence 0.65 - 0.84)
 * - dotted for low (confidence < 0.65)
 *
 * A one-word or short label sits at its midpoint ("citation file", "abstract link", "name match", "doi match").
 */
export default function LinkLine({
  confidence = 1.0,
  tier = 'citation_file',
  label = null,
  className = ''
}) {
  const conf = Number(confidence) || 0;
  
  // Line dash styles
  let strokeDasharray = 'none';
  let confText = 'high confidence';
  if (conf >= 0.85) {
    strokeDasharray = 'none';
    confText = 'high confidence';
  } else if (conf >= 0.65) {
    strokeDasharray = '4 3';
    confText = 'medium confidence';
  } else {
    strokeDasharray = '1.5 2.5';
    confText = 'low confidence';
  }

  // Format tier label into clean sentence case without spaces/symbols
  let displayLabel = label;
  if (!displayLabel) {
    const rawTier = (tier || '').toLowerCase().replace(/_/g, ' ');
    if (rawTier.includes('citation')) displayLabel = 'citation file';
    else if (rawTier.includes('abstract')) displayLabel = 'abstract link';
    else if (rawTier.includes('doi')) displayLabel = 'doi match';
    else if (rawTier.includes('fuzzy')) displayLabel = 'name match';
    else displayLabel = rawTier || 'matched link';
  }

  return (
    <span
      className={`link-line-container ${className}`}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '6px',
        margin: '0 4px',
        verticalAlign: 'middle',
        color: 'var(--color-slate, #5B6573)'
      }}
      title={`Link confidence: ${Math.round(conf * 100)}% (${confText}) via ${displayLabel}`}
    >
      <svg
        width="28"
        height="12"
        viewBox="0 0 28 12"
        style={{ flexShrink: 0, overflow: 'visible' }}
        aria-hidden="true"
      >
        <line
          x1="0"
          y1="6"
          x2="28"
          y2="6"
          stroke="var(--color-slate, #5B6573)"
          strokeWidth="1.2"
          strokeDasharray={strokeDasharray}
        />
      </svg>
      <span
        style={{
          fontFamily: 'var(--font-display, Anybody)',
          fontSize: '11px',
          color: 'var(--color-slate, #5B6573)',
          lineHeight: 1,
          whiteSpace: 'nowrap'
        }}
      >
        {displayLabel}
      </span>
      <svg
        width="16"
        height="12"
        viewBox="0 0 16 12"
        style={{ flexShrink: 0, overflow: 'visible' }}
        aria-hidden="true"
      >
        <line
          x1="0"
          y1="6"
          x2="16"
          y2="6"
          stroke="var(--color-slate, #5B6573)"
          strokeWidth="1.2"
          strokeDasharray={strokeDasharray}
        />
      </svg>
    </span>
  );
}

