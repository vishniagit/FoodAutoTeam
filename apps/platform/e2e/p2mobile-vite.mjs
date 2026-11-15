import { existsSync, rmSync } from "node:fs";
import { createServer, preview } from "vite";
const stop = "/tmp/codex-P2mobile-work/stop-vite";
rmSync(stop, { force: true });
const root = process.env.P2MOBILE_BEFORE_ROOT || process.cwd();
const server = process.env.P2MOBILE_PREVIEW === "true"
  ? await preview({ root, preview: { host: "127.0.0.1", port: 13112, strictPort: true } })
  : await createServer({ root, server: { host: "127.0.0.1", port: 13112, strictPort: true, fs: { allow: [root, process.cwd(), "/home/vishnia/.local/share/pnpm"] } } });
if ("listen" in server) await server.listen();
server.printUrls();
const timer = setInterval(async () => {
  if (existsSync(stop)) {
    clearInterval(timer);
    if ("close" in server) await server.close();
    else await new Promise((resolve) => server.httpServer.close(resolve));
  }
}, 200);
