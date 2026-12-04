import sampleData from './sampleData.json';

/**
 * Fixture data loader for testing and offline development only.
 * Production builds and standard runtime must NEVER fall back to fixtures.
 */
export const isFixturesEnabled = () => {
  return import.meta.env.VITE_USE_FIXTURES === '1';
};

export function getFixtureData() {
  if (!isFixturesEnabled()) {
    throw new Error('Fixtures are disabled. All data must come from the live backend API.');
  }
  return sampleData;
}
