// Graceful shutdown works even when the exec wrapper cannot forward signals.
import { existsSync, rmSync } from "node:fs";
import { preview } from "vite";
const stop = "/tmp/codex-F1-work/stop-vite";
rmSync(stop, { force: true });
const server = await preview({ preview: { host: "127.0.0.1", port: 13154, strictPort: true } });
server.printUrls();
const timer = setInterval(async () => {
  if (existsSync(stop)) {
    clearInterval(timer);
    await new Promise(resolve => server.httpServer.close(resolve));
  }
}, 200);
