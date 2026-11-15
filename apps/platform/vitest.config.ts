import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
export default defineConfig({ plugins: [react()], cacheDir: process.env.TMPDIR ? `${process.env.TMPDIR}/platform-vitest` : '/tmp/codex-P2-vitest', test: { environment: 'jsdom', include: ['src/**/*.test.{ts,tsx}'], globals: true, maxWorkers: 1 } });
