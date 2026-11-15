import { existsSync, rmSync } from "node:fs";
import { preview } from "vite";
const stop = "/tmp/codex-P18-work/stop-vite";
rmSync(stop, { force: true });
const server = await preview({ preview: { host: "127.0.0.1", port: 13120, strictPort: true } });
server.printUrls();
const timer = setInterval(async () => {
  if (existsSync(stop)) {
    clearInterval(timer);
    await new Promise((resolve) => server.httpServer.close(resolve));
  }
}, 200);
