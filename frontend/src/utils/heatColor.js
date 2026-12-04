/**
 * Single source of truth for heat ramp colors across Kindling.
 *
 * SPEC 8.4:
 * Flame core: #FFB627 (100)
 * Flame:      #F26A21 (~70)
 * Ember:      #B5301F (~50)
 * Char:       #5A2B2A (~30)
 * Cold ash:   #98A2AD (0)
 *
 * Strictly data only.
 */

// Hex RGB tuples
const STOPS = [
  { val: 0, r: 152, g: 162, b: 173, hex: '#98A2AD' },
  { val: 30, r: 90, g: 43, b: 42, hex: '#5A2B2A' },
  { val: 50, r: 181, g: 48, b: 31, hex: '#B5301F' },
  { val: 70, r: 242, g: 106, b: 33, hex: '#F26A21' },
  { val: 100, r: 255, g: 182, b: 39, hex: '#FFB627' }
];

function lerp(a, b, t) {
  return a + (b - a) * t;
}

export function heatColor(value) {
  if (value === null || value === undefined || isNaN(value)) {
    return '#98A2AD';
  }
  const v = Math.max(0, Math.min(100, Number(value)));

  if (v <= 0) return STOPS[0].hex;
  if (v >= 100) return STOPS[STOPS.length - 1].hex;

  for (let i = 0; i < STOPS.length - 1; i++) {
    const s1 = STOPS[i];
    const s2 = STOPS[i + 1];
    if (v >= s1.val && v <= s2.val) {
      const t = (v - s1.val) / (s2.val - s1.val);
      // Smooth interpolation in RGB
      const r = Math.round(lerp(s1.r, s2.r, t));
      const g = Math.round(lerp(s1.g, s2.g, t));
      const b = Math.round(lerp(s1.b, s2.b, t));
      return `rgb(${r}, ${g}, ${b})`;
    }
  }

  return STOPS[0].hex;
}

export const HEAT_RAMP = {
  flameCore: '#FFB627',
  flame: '#F26A21',
  ember: '#B5301F',
  char: '#5A2B2A',
  coldAsh: '#98A2AD'
};

