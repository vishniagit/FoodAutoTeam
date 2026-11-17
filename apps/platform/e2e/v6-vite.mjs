import { createServer } from "vite";
import { existsSync } from "node:fs";
const work = process.env.TMPDIR;
if (
  !work?.startsWith("/tmp/codex-V6-") ||
  process.env.P4_API_ORIGIN !== "http://127.0.0.1:13171"
)
  throw Error("V6 requires its private temporary directory and fixture API");
const server = await createServer({
  root: new URL("../", import.meta.url).pathname,
  configFile: new URL("../vite.config.ts", import.meta.url).pathname,
  configLoader: "runner",
  server: { host: "127.0.0.1", port: 13170, strictPort: true },
});
await server.listen();
server.printUrls();
const timer = setInterval(async () => {
  if (existsSync(work + "/stop-vite")) {
    clearInterval(timer);
    await server.close();
  }
}, 200);
