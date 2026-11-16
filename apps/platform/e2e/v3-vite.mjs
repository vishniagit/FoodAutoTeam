import { createServer } from "vite";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { resolve } from "node:path";

const directory = process.env.TMPDIR;
if (!directory?.startsWith("/tmp/codex-V3-")) throw new Error("V3 requires its own TMPDIR");
const server = await createServer({
  root: fileURLToPath(new URL("../", import.meta.url)),
  cacheDir: resolve(directory, "vite-cache"),
  server: { host: "127.0.0.1", port: 13186, strictPort: true },
});
await server.listen();
const timer = setInterval(async () => {
  if (!existsSync(resolve(directory, "stop-vite"))) return;
  clearInterval(timer);
  await server.close();
  process.exit(0);
}, 200);
