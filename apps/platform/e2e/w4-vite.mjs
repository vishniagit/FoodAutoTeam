import { preview } from "vite";
import { existsSync } from "node:fs";

const work = process.env.W4_WORK_DIR;
if (!work?.startsWith("/tmp/codex-W4-")) throw new Error("W4_WORK_DIR is required");
const server = await preview({
  root: new URL("../", import.meta.url).pathname,
  configFile: new URL("../vite.config.ts", import.meta.url).pathname,
  preview: { host: "127.0.0.1", port: 13162, strictPort: true },
});
const timer = setInterval(() => {
  if (existsSync(work + "/stop-preview")) {
    clearInterval(timer);
    server.httpServer.close();
  }
}, 200);
