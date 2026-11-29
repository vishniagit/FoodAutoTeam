import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { VitePWA } from 'vite-plugin-pwa';
import { photoCraft } from './photocraft';

export default defineConfig({
  plugins: [react(), tailwindcss(), photoCraft(), VitePWA({
    registerType: 'prompt',
    includeAssets: ['icon.svg', 'icon-192.png', 'icon-512.png', 'icon-maskable.png'],
    manifest: {
      id: '/', name: 'SlimTeam', short_name: 'SlimTeam', lang: 'ru',
      description: 'Рабочее пространство команды маркетплейсов',
      start_url: '/', scope: '/', display: 'standalone',
      theme_color: '#20242c', background_color: '#f4f5f7',
      icons: [
        { src: '/icon-192.png', sizes: '192x192', type: 'image/png' },
        { src: '/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'any' },
        { src: '/icon-maskable.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
      ],
    },
    workbox: {
      clientsClaim: true,
      importScripts: ['/notification-worker.js'],
      globPatterns: ['**/*.{js,css,html,woff2,png,svg,webp,json}'],
      globIgnores: ['vendor/photocraft/**', 'help/**'],
      runtimeCaching: [{
        urlPattern: ({ url, sameOrigin }) => sameOrigin && /^\/help\/[a-z0-9-]+\.webp$/.test(url.pathname),
        handler: 'CacheFirst',
        options: {
          cacheName: 'help-pictures-v1',
          expiration: { maxEntries: 50, maxAgeSeconds: 30 * 24 * 60 * 60 },
        },
      }],
      maximumFileSizeToCacheInBytes: 4 * 1024 * 1024,
      navigateFallback: '/index.html',
      navigateFallbackDenylist: [/^\/api\//, /^\/public\//, /^\/media\//, /^\/go\//, /^\/vendor\/photocraft\//],
      // No API responses, credentials, or customer data in service-worker caches.
    },
    devOptions: { enabled: false },
  })],
  cacheDir: process.env.P4_CACHE_DIR || 'node_modules/.vite',
  server: { proxy: { '/public/v1': { target: process.env.P4_API_ORIGIN || 'http://127.0.0.1:13110' }, '/go': { target: process.env.P4_API_ORIGIN || 'http://127.0.0.1:13110' }, '/api': { target: process.env.P4_API_ORIGIN || 'http://127.0.0.1:13110', changeOrigin: false,
    ...(process.env.P4_API_ORIGIN ? { rewrite: (url: string) => url.replace(/^\/api/, '') } : {}) } } },
  preview: { proxy: { '/public': { target: process.env.P2_API_ORIGIN || 'http://127.0.0.1:13110' }, '/go': { target: process.env.P4_API_ORIGIN || process.env.P2_API_ORIGIN || 'http://127.0.0.1:13110' }, '/api': { target: process.env.P4_API_ORIGIN || process.env.P2_API_ORIGIN || 'http://127.0.0.1:13110', changeOrigin: false,
    ...(process.env.P4_API_ORIGIN ? { rewrite: (url: string) => url.replace(/^\/api/, '') } : {}) } } },
  build: { outDir: process.env.P2_DIST_DIR || 'dist', chunkSizeWarningLimit: 1200, manifest: true },
});
