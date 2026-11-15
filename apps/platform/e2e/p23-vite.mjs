import { fileURLToPath } from "node:url";
process.chdir(fileURLToPath(new URL("..", import.meta.url)));
import { existsSync, rmSync } from "node:fs";
import { createServer, preview } from "vite";
const host = process.env.P23_BIND_HOST ?? "127.0.0.1";
if (!["127.0.0.1", "127.0.0.2"].includes(host))
  throw new Error("Local stand required");
const stop = "/tmp/codex-P23-work/stop-vite";
rmSync(stop, { force: true });
const server =
  process.env.P23_PREVIEW === "true"
    ? await preview({
        build: { outDir: process.env.P2_DIST_DIR },
        preview: { host, port: 13132, strictPort: true },
      })
    : await createServer({ server: { host, port: 13132, strictPort: true } });
if ("listen" in server) await server.listen();
server.printUrls();
const timer = setInterval(async () => {
  if (existsSync(stop)) {
    clearInterval(timer);
    if ("close" in server) await server.close();
    else await new Promise((resolve) => server.httpServer.close(resolve));
  }
}, 200);
