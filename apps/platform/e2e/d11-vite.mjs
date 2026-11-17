import { createServer } from "vite";
import { existsSync } from "node:fs";
const work = process.env.TMPDIR;
if (
  !work?.startsWith("/tmp/codex-D11-") ||
  process.env.P4_API_ORIGIN !== "http://127.0.0.1:13187"
)
  throw Error("D11 requires its private temporary directory and fixture API");
const server = await createServer({
  root: new URL("../", import.meta.url).pathname,
  configFile: new URL("../vite.config.ts", import.meta.url).pathname,
  configLoader: "runner",
  cacheDir: `${work}/vite`,
  server: { host: "127.0.0.1", port: 13186, strictPort: true },
});
await server.listen();
server.printUrls();
const timer = setInterval(async () => {
  if (existsSync(work + "/stop-vite")) {
    clearInterval(timer);
    await server.close();
  }
}, 200);
