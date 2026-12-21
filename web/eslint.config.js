// Lint + the layer rule of the UI (architecture.md §3, decided in go 6 — D-go6-9):
// components -> hooks -> api, domain; api and domain know no React; domain does not call the API.
import js from '@eslint/js';
import reactHooks from 'eslint-plugin-react-hooks';
import { defineConfig, globalIgnores } from 'eslint/config';
import tseslint from 'typescript-eslint';

const layer = (files, forbidden, message) => ({
  files,
  rules: {
    'no-restricted-imports': ['error', { patterns: forbidden.map((group) => ({ group: [group], message })) }],
  },
});

export default defineConfig([
  globalIgnores(['dist', 'playwright-report', 'test-results']),
  {
    files: ['**/*.{ts,tsx,js}'],
    extends: [js.configs.recommended, tseslint.configs.recommended],
  },
  { files: ['src/**/*.{ts,tsx}'], extends: [reactHooks.configs.flat.recommended] },
  layer(
    ['src/domain/**'],
    ['**/api/**', '**/hooks/**', '**/components/**', '**/app/**', '**/config', 'react', 'react-dom', '@tanstack/*'],
    'domain: pure functions only',
  ),
  layer(
    ['src/api/**'],
    ['**/hooks/**', '**/components/**', '**/app/**', 'react', 'react-dom', '@tanstack/*'],
    'api: fetch and DTO only',
  ),
  layer(['src/hooks/**'], ['**/components/**', '**/app/**'], 'hooks do not render'),
  layer(['src/components/**'], ['**/api/**', '**/app/**', '@tanstack/*'], 'components get data through hooks'),
  layer(['src/app/**'], ['**/api/**', '@tanstack/*'], 'app composes components and hooks'),
]);
