/// <reference types="vitest/config" />
import { fileURLToPath } from 'node:url';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import { loadWebConfig } from './tooling/webConfig.ts';

const root = (path: string) => fileURLToPath(new URL(path, import.meta.url));
const config = loadWebConfig(root('../config/web.yaml'), root('./config.schema.json'));
const dev = config.dev as { api_target: string };

export default defineConfig({
  plugins: [react()],
  define: {
    __WEB_CONFIG__: JSON.stringify({ ...config, dev: undefined }),
    __APP_VERSION__: JSON.stringify(process.env.npm_package_version ?? '0.0.0'),
  },
  server: {
    port: 5173,
    proxy: {
      '/api': { target: dev.api_target, changeOrigin: true, rewrite: (path) => path.replace(/^\/api/, '') },
    },
  },
  preview: {
    proxy: {
      '/api': { target: dev.api_target, changeOrigin: true, rewrite: (path) => path.replace(/^\/api/, '') },
    },
  },
  build: { sourcemap: true },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}', 'tooling/**/*.test.ts'],
    css: { modules: { classNameStrategy: 'non-scoped' } },
    restoreMocks: true,
  },
});
