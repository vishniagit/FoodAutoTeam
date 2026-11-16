import { existsSync, rmSync } from "node:fs";
import { preview } from "vite";
const stop = "/tmp/codex-U1-work/stop-vite";
rmSync(stop, { force: true });
const server = await preview({ preview: { host: "127.0.0.1", port: 13164, strictPort: true } });
server.printUrls();
const timer = setInterval(async () => {
  if (existsSync(stop)) {
    clearInterval(timer);
    await new Promise(resolve => server.httpServer.close(resolve));
    process.exit(0);
  }
}, 200);
