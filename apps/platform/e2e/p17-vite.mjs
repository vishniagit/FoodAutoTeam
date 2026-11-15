import { createServer, preview } from "vite";
import { existsSync } from "node:fs";
const production = process.env.P17_PREVIEW === "true";
const settings = {
  configLoader: "runner",
  server: {
    host: process.env.P17_BIND_HOST ?? "127.0.0.1",
    port: 13118,
    strictPort: true,
  },
  preview: {
    host: process.env.P17_BIND_HOST ?? "127.0.0.1",
    port: 13118,
    strictPort: true,
  },
};
const server = production
  ? await preview(settings)
  : await createServer(settings);
if (!production) await server.listen();
const timer = setInterval(async () => {
  if (existsSync("/tmp/codex-P17-work/stop-vite")) {
    clearInterval(timer);
    if (production)
      await new Promise((resolve) => server.httpServer.close(resolve));
    else await server.close();
    process.exitCode = 0;
  }
}, 250);
