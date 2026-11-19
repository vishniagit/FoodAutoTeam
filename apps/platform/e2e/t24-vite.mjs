// T24: serve this branch's build on PORT with /api proxied to API (default: the shared stand at 13110).
// ORIGIN (optional) — the Origin the API accepts writes from; the proxy sends it instead of the local one.
import { existsSync, rmSync } from "node:fs";
import { preview } from "vite";
const stop = (process.env.T24_WORK || "/tmp/claude-t24-dist") + "/stop-vite";
rmSync(stop, { force: true });
const target = process.env.API || "http://127.0.0.1:13110";
const rewrite = !process.env.API_HAS_PREFIX;
const server = await preview({
  build: { outDir: process.env.P2_DIST_DIR || "dist" },
  preview: {
    host: "127.0.0.1",
    port: Number(process.env.PORT || 13220),
    strictPort: true,
    proxy: {
      "/api": {
        target,
        changeOrigin: false,
        ...(rewrite ? { rewrite: (url) => url.replace(/^\/api/, "") } : {}),
        configure: (proxy) => {
          if (process.env.ORIGIN) proxy.on("proxyReq", (req) => req.setHeader("origin", process.env.ORIGIN));
        },
      },
    },
  },
});
server.printUrls();
const timer = setInterval(async () => {
  if (existsSync(stop)) {
    clearInterval(timer);
    await new Promise((resolve) => server.httpServer.close(resolve));
  }
}, 250);
