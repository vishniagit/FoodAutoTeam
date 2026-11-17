import { existsSync, rmSync } from "node:fs";
import { createServer } from "vite";
const stop = "/tmp/codex-N8-work/stop-vite";
rmSync(stop, { force: true });
const server = await createServer({ server: { host: "127.0.0.2", port: 13180, strictPort: true } });
await server.listen();
server.printUrls();
const timer = setInterval(async () => {
  if (existsSync(stop)) { clearInterval(timer); await server.close(); }
}, 200);
