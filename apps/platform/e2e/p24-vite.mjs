import { existsSync } from "node:fs";
import { preview } from "vite";
import { fileURLToPath } from "node:url";
const root = fileURLToPath(new URL("../", import.meta.url));
const server = await preview({
  root,
  configFile: `${root}/vite.config.ts`,
  build: { outDir: process.env.P2_DIST_DIR },
  preview: { host: "127.0.0.1", port: 13134, strictPort: true },
});
server.printUrls();
const timer = setInterval(() => {
  if (existsSync(`${process.env.TMPDIR}/stop-vite`)) {
    clearInterval(timer);
    server.httpServer.close();
  }
}, 200);
