import { existsSync, rmSync } from "node:fs";
import { preview } from "vite";
import { fileURLToPath } from "node:url";
const stop = "/tmp/codex-F1b-work/stop-vite";
rmSync(stop, { force: true });
const server = await preview({ root: fileURLToPath(new URL("..", import.meta.url)), preview: { host: "127.0.0.1", port: 13160, strictPort: true } });
server.printUrls();
const timer = setInterval(async () => {
  if (existsSync(stop)) {
    clearInterval(timer);
    await new Promise(resolve => server.httpServer.close(resolve));
  }
}, 200);
