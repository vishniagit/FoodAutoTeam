import { createServer } from "vite";
import { existsSync } from "node:fs";

if (!process.env.TMPDIR?.startsWith("/tmp/codex-V2-"))
  throw new Error("V2 requires its own TMPDIR");
// Only the existing stand is used. Its trusted Origin is preserved by this local proxy.
const stand = "http://127.0.0.1:13110";
const root =
  process.env.V2_APP_ROOT || new URL("../", import.meta.url).pathname;
const server = await createServer({
  root,
  configFile: root + "/vite.config.ts",
  configLoader: "runner",
  plugins: [
    {
      name: "v2-read-only-preferences",
      configureServer(server) {
        server.middlewares.use((req, res, next) => {
          if (
            req.method !== "GET" &&
            /^\/api\/v3\/(me\/|charts\/preferences\/)/.test(req.url || "")
          ) {
            let body = "";
            req.on("data", (chunk) => {
              body += chunk;
            });
            req.on("end", () => {
              res.setHeader("content-type", "application/json");
              res.end(body || "{}");
            });
          } else next();
        });
      },
    },
  ],
  server: {
    hmr: false,
    host: "127.0.0.1",
    port: 13184,
    strictPort: true,
    proxy: { "/api": { target: stand, headers: { origin: stand } } },
  },
});
await server.listen();
server.printUrls();
const timer = setInterval(async () => {
  if (existsSync(process.env.TMPDIR + "/stop-vite")) {
    clearInterval(timer);
    await server.close();
    process.exit(0);
  }
}, 250);
for (const signal of ["SIGINT", "SIGTERM"])
  process.on(signal, async () => {
    await server.close();
    process.exit(0);
  });
