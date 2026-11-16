import { preview } from "vite";
import { existsSync } from "node:fs";

const work = process.env.TMPDIR;
const host = process.env.V1_HOST || "127.0.0.1";
if (
  !work?.startsWith("/tmp/codex-V1-") ||
  !["127.0.0.1", "127.0.0.2"].includes(host)
)
  throw new Error("V1 requires its own TMPDIR and loopback host");
if (
  !process.env.P2_DIST_DIR?.startsWith(work + "/") ||
  process.env.P4_API_ORIGIN !== `http://${host}:13179`
)
  throw new Error("V1 preview requires a private build and its own API");

const server = await preview({
  root: new URL("../", import.meta.url).pathname,
  configFile: new URL("../vite.config.ts", import.meta.url).pathname,
  configLoader: "runner",
  preview: { host, port: 13178, strictPort: true },
});
const timer = setInterval(() => {
  if (existsSync(work + "/stop-preview")) {
    clearInterval(timer);
    server.httpServer.closeAllConnections();
    server.httpServer.close();
  }
}, 200);
