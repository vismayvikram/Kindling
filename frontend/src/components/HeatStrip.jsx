import React, { useState } from 'react';
import { heatColor } from '../utils/heatColor';

/**
 * HeatStrip
 * SPEC 8.7:
 * Split into four segments matching scoring weights:
 * - Recency: 35%
 * - Responsiveness: 25%
 * - Contributor spread: 15%
 * - Hygiene: 25%
 *
 * Each segment fills from left to its sub-score (0-100), colored by heatColor(score).
 * Unfilled track has a diagonal hatch pattern colored in Rule (#C5CBD2 / #36435A).
 * Sizes: 8px tall in list rows, 24px on the paper page.
 */
export default function HeatStrip({
  scores = { R: 0, S: 0, B: 0, H: 0, vitality: 0 },
  rawInputs = {},
  height = 8,
  ignited = false,
  interactive = true,
  className = ''
}) {
  const [activeTooltip, setActiveTooltip] = useState(null);

  const R = Math.max(0, Math.min(100, scores.R ?? 0));
  const S = Math.max(0, Math.min(100, scores.S ?? 0));
  const B = Math.max(0, Math.min(100, scores.B ?? 0));
  const H = Math.max(0, Math.min(100, scores.H ?? 0));
  const V = scores.vitality ?? Math.round(0.35 * R + 0.25 * S + 0.15 * B + 0.25 * H);

  // Segment configurations
  const segments = [
    {
      key: 'R',
      label: 'Recency',
      weight: 35,
      score: R,
      color: heatColor(R),
      desc: rawInputs.R?.months_since_last_commit != null
        ? `Last commit ${Math.round(rawInputs.R.months_since_last_commit)} months ago`
        : `Recency score ${R} of 100`
    },
    {
      key: 'S',
      label: 'Responsiveness',
      weight: 25,
      score: S,
      color: heatColor(S),
      desc: rawInputs.S?.close_rate != null
        ? `${Math.round(rawInputs.S.close_rate * 100)}% 24mo close rate, ${Math.round(rawInputs.S.median_days_to_response ?? 0)}d response`
        : `Responsiveness score ${S} of 100`
    },
    {
      key: 'B',
      label: 'Contributor spread',
      weight: 15,
      score: B,
      color: heatColor(B),
      desc: rawInputs.B?.bus_factor != null
        ? `Bus factor ${rawInputs.B.bus_factor}, top contributor share ${Math.round((rawInputs.B.top_contributor_share ?? 1) * 100)}%`
        : `Contributor spread score ${B} of 100`
    },
    {
      key: 'H',
      label: 'Hygiene',
      weight: 25,
      score: H,
      color: heatColor(H),
      desc: rawInputs.H
        ? [
            rawInputs.H.has_license ? 'License present' : 'No license',
            rawInputs.H.has_ci ? 'CI present' : 'No CI',
            rawInputs.H.has_citation_cff ? 'Citation CFF' : 'No CFF'
          ].join(', ')
        : `Hygiene score ${H} of 100`
    }
  ];

  const accessibleLabel = `Code health ${V} of 100. Recency ${R}, responsiveness ${S}, spread ${B}, hygiene ${H}.`;

  const hatchPatternId = `hatch-pattern-${height}`;

  return (
    <div
      className={`heat-strip-container ${className}`}
      style={{
        position: 'relative',
        width: '100%',
        maxWidth: '100%'
      }}
      role="meter"
      aria-label={accessibleLabel}
      aria-valuenow={V}
      aria-valuemin="0"
      aria-valuemax="100"
    >
      <svg
        width="100%"
        height={height}
        style={{
          display: 'block',
          borderRadius: '2px',
          overflow: 'hidden'
        }}
        preserveAspectRatio="none"
        viewBox="0 0 100 24"
      >
        <defs>
          <pattern
            id={hatchPatternId}
            width="4"
            height="4"
            patternUnits="userSpaceOnUse"
            patternTransform="rotate(45)"
          >
            <line
              x1="0"
              y1="0"
              x2="0"
              y2="4"
              stroke="var(--color-rule, #C5CBD2)"
              strokeWidth="1.2"
            />
          </pattern>
        </defs>

        {/* 4 segments positioned along 100% width */}
        {(() => {
          let currentX = 0;
          return segments.map((seg, idx) => {
            const segX = currentX;
            const segW = seg.weight;
            currentX += segW;

            // Fill width relative to this segment
            const fillWidth = (seg.score / 100) * segW;
            const unfilledWidth = segW - fillWidth;

            // Ignition animation delay
            const transitionStyle = ignited
              ? {
                  transition: `width 400ms cubic-bezier(0.2, 0.7, 0.2, 1) ${idx * 120}ms, fill 300ms ease ${idx * 120}ms`
                }
              : undefined;

            return (
              <g
                key={seg.key}
                tabIndex={interactive ? 0 : -1}
                role="img"
                aria-label={`${seg.label}: ${seg.desc}`}
                onMouseEnter={() => interactive && setActiveTooltip(seg)}
                onMouseLeave={() => interactive && setActiveTooltip(null)}
                onFocus={() => interactive && setActiveTooltip(seg)}
                onBlur={() => interactive && setActiveTooltip(null)}
                style={{ cursor: interactive ? 'help' : 'default', outline: 'none' }}
              >
                {/* Unfilled track with hatch */}
                <rect
                  x={segX}
                  y="0"
                  width={segW}
                  height="24"
                  fill={`url(#${hatchPatternId})`}
                />

                {/* Filled portion */}
                <rect
                  x={segX}
                  y="0"
                  width={fillWidth}
                  height="24"
                  fill={seg.color}
                  style={transitionStyle}
                />

                {/* 1px divider between segments */}
                {idx > 0 && (
                  <line
                    x1={segX}
                    y1="0"
                    x2={segX}
                    y2="24"
                    stroke="var(--color-page, #E6E9EC)"
                    strokeWidth="0.8"
                  />
                )}
              </g>
            );
          });
        })()}
      </svg>

      {/* Tooltip on hover / keyboard focus */}
      {interactive && activeTooltip && (
        <div
          role="tooltip"
          style={{
            position: 'absolute',
            bottom: `${height + 6}px`,
            left: '0',
            backgroundColor: 'var(--color-sheet, #F7F8F9)',
            color: 'var(--color-iron, #2A3140)',
            border: '1px solid var(--color-rule, #C5CBD2)',
            borderRadius: '2px',
            padding: '4px 8px',
            fontSize: '12px',
            fontFamily: 'var(--font-display, Anybody)',
            boxShadow: '0 2px 4px rgba(0, 0, 0, 0.08)',
            whiteSpace: 'nowrap',
            zIndex: 10,
            pointerEvents: 'none'
          }}
        >
          <strong>{activeTooltip.label}:</strong> {activeTooltip.desc}
        </div>
      )}
    </div>
  );
}

