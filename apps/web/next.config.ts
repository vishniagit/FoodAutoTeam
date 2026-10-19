import type { NextConfig } from 'next';
import path from 'node:path';
const config: NextConfig = {
  output: 'standalone',
  distDir: process.env.NEXT_DIST_DIR || '.next',
  experimental: {proxyTimeout: 240000},
  // The dev-tools badge sits over the header user menu on the LAN dev server.
  devIndicators: false,
  allowedDevOrigins: (process.env.WEB_ORIGIN || 'http://127.0.0.1:3000,http://localhost:3000').split(',').map(origin => new URL(origin.trim()).hostname),
  outputFileTracingRoot: path.resolve(process.cwd(), '../..'),
  async rewrites() { return [{ source: '/api/:path*', destination: `${process.env.API_URL || 'http://127.0.0.1:8765'}/:path*` }]; },
  async headers() { return [{ source: '/:path*', headers: [{ key: 'X-Content-Type-Options', value: 'nosniff' }, { key: 'Referrer-Policy', value: 'same-origin' }, { key: 'X-Frame-Options', value: 'DENY' }] }, { source: '/vendor/photocraft/:path*', headers: [{key:'X-Frame-Options',value:'SAMEORIGIN'}] }, { source: '/sw.js', headers: [{key:'Cache-Control',value:'no-store'}] }]; }
};
export default config;
