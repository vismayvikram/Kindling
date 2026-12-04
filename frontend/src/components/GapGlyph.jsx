import React from 'react';
import { heatColor } from '../utils/heatColor';

/**
 * GapGlyph
 * SPEC 8.7:
 * Two columns side by side:
 * - Left column: Iron bar whose height is the paper's impact (0 to 100).
 * - Right column: filled from the bottom with heat ramp color up to the code's vitality.
 * - The region between the heat level and impact height is a diagonal hatch (the neglect gap).
 * - Text beneath: "Impact {I}, heat {V}, gap {gap}."
 *
 * Sizes:
 * - small: for ledger / board rows (~36px wide, 32px high)
 * - large: for hero and paper pages (~72px wide, 64px high)
 */
export default function GapGlyph({
  impact = 0,
  vitality = 0,
  gap = null,
  size = 'small', // 'small' | 'large'
  showText = true,
  ignited = false,
  className = ''
}) {
  const I = Math.max(0, Math.min(100, Number(impact) || 0));
  const V = Math.max(0, Math.min(100, Number(vitality) || 0));
  const computedGap = gap != null ? Math.max(0, Number(gap)) : Math.max(0, Math.round(I - V));

  const isLarge = size === 'large';
  const width = isLarge ? 80 : 44;
  const height = isLarge ? 64 : 32;
  const colWidth = isLarge ? 28 : 15;
  const colGap = isLarge ? 8 : 4;

  const leftX = 0;
  const rightX = colWidth + colGap;

  // Pixel heights based on 100 max
  const impactH = (I / 100) * height;
  const vitalityH = (V / 100) * height;

  const impactY = height - impactH;
  const vitalityY = height - vitalityH;

  // Hatch region: between vitality and impact on the right column
  const hasGapHatch = I > V;
  const gapH = Math.max(0, impactH - vitalityH);
  const gapY = impactY;

  const vColor = heatColor(V);
  const hatchId = `gap-hatch-${size}-${Math.round(I)}-${Math.round(V)}`;

  const textLabel = `Impact ${Math.round(I)}, heat ${Math.round(V)}, gap ${Math.round(computedGap)}`;

  return (
    <div
      className={`gap-glyph-wrapper ${className}`}
      style={{
        display: 'inline-flex',
        flexDirection: 'column',
        alignItems: 'flex-start',
        verticalAlign: 'middle'
      }}
      role="img"
      aria-label={textLabel}
    >
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        style={{ overflow: 'visible', display: 'block' }}
      >
        <defs>
          <pattern
            id={hatchId}
            width={isLarge ? 6 : 4}
            height={isLarge ? 6 : 4}
            patternUnits="userSpaceOnUse"
            patternTransform="rotate(45)"
          >
            <line
              x1="0"
              y1="0"
              x2="0"
              y2={isLarge ? 6 : 4}
              stroke="var(--color-rule, #C5CBD2)"
              strokeWidth={isLarge ? 1.5 : 1}
            />
          </pattern>
        </defs>

        {/* Left Column: Impact (Iron) */}
        <rect
          x={leftX}
          y={impactY}
          width={colWidth}
          height={impactH}
          rx="2"
          fill="var(--color-iron, #2A3140)"
          style={
            ignited
              ? {
                  transition: 'height 700ms cubic-bezier(0.2, 0.7, 0.2, 1) 300ms, y 700ms cubic-bezier(0.2, 0.7, 0.2, 1) 300ms'
                }
              : undefined
          }
        />

        {/* Right Column: Gap Hatch (if impact > vitality) */}
        {hasGapHatch && (
          <rect
            x={rightX}
            y={gapY}
            width={colWidth}
            height={gapH}
            rx="2"
            fill={`url(#${hatchId})`}
            stroke="var(--color-rule, #C5CBD2)"
            strokeWidth="0.75"
            strokeDasharray="2 2"
            style={
              ignited
                ? {
                    transition: 'opacity 300ms ease 900ms'
                  }
                : undefined
            }
          />
        )}

        {/* Right Column: Code Vitality (Heat Ramp) */}
        <rect
          x={rightX}
          y={vitalityY}
          width={colWidth}
          height={vitalityH}
          rx="2"
          fill={vColor}
          style={
            ignited
              ? {
                  transition: 'height 900ms cubic-bezier(0.2, 0.7, 0.2, 1) 400ms, y 900ms cubic-bezier(0.2, 0.7, 0.2, 1) 400ms'
                }
              : undefined
          }
        />

        {/* Baseline rule */}
        <line
          x1="0"
          y1={height}
          x2={width}
          y2={height}
          stroke="var(--color-rule, #C5CBD2)"
          strokeWidth="1"
        />
      </svg>

      {showText && (
        <span
          style={{
            fontFamily: 'var(--font-display, Anybody)',
            fontSize: isLarge ? '13px' : '11px',
            color: 'var(--color-slate, #5B6573)',
            marginTop: '4px',
            lineHeight: 1.2,
            whiteSpace: 'nowrap'
          }}
        >
          {textLabel}
        </span>
      )}
    </div>
  );
}

