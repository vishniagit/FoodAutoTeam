import { createHash } from "node:crypto";
import {
  cpSync,
  existsSync,
  mkdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { homedir } from "node:os";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import type { Plugin } from "vite";
import manifest from "./photocraft.manifest.json";

const root = dirname(fileURLToPath(import.meta.url));
export function verifyPhotoCraft(
  source: string,
  files: Record<string, string> = manifest.files,
): boolean {
  try {
    return Object.entries(files).every(
      ([path, hash]) =>
        createHash("sha256")
          .update(readFileSync(resolve(source, path)))
          .digest("hex") === hash,
    );
  } catch {
    return false;
  }
}

export function photoCraft(): Plugin {
  const local = resolve(root, "../web/public/vendor/photocraft");
  const source = process.env.PHOTOCRAFT_SRC
    ? resolve(process.env.PHOTOCRAFT_SRC)
    : existsSync(local)
      ? local
      : resolve(homedir(), "Foodautoteam/apps/web/public/vendor/photocraft");
  let available = false;
  return {
    name: "slimteam-photocraft",
    buildStart() {
      available = verifyPhotoCraft(source);
      if (!available)
        this.warn(
          "PhotoCraft не установлен на сервере: каталог отсутствует или SHA-256 не совпадает с photocraft.manifest.json. Проверьте PHOTOCRAFT_SRC.",
        );
    },
    writeBundle(options) {
      const target = resolve(
        options.dir ?? resolve(root, "dist"),
        "vendor/photocraft",
      );
      rmSync(target, { recursive: true, force: true });
      mkdirSync(target, { recursive: true });
      if (available)
        for (const path of Object.keys(manifest.files)) {
          mkdirSync(dirname(resolve(target, path)), { recursive: true });
          cpSync(resolve(source, path), resolve(target, path));
        }
      writeFileSync(
        resolve(target, "availability.json"),
        JSON.stringify({ available, version: manifest.version }),
      );
    },
    configureServer(server) {
      server.middlewares.use("/vendor/photocraft", (req, res, next) => {
        const path = (req.url ?? "").split("?")[0].replace(/^\//, "");
        if (path === "availability.json") {
          res.setHeader("Content-Type", "application/json");
          res.setHeader("Cache-Control", "no-store");
          res.end(JSON.stringify({ available, version: manifest.version }));
        } else if (available && Object.hasOwn(manifest.files, path)) {
          const ext = path.split(".").at(-1)!;
          res.setHeader(
            "Content-Type",
            (
              {
                html: "text/html",
                js: "text/javascript",
                wasm: "application/wasm",
                ttf: "font/ttf",
                woff2: "font/woff2",
              } as Record<string, string>
            )[ext] ?? "text/plain",
          );
          res.end(readFileSync(resolve(source, path)));
        } else next();
      });
    },
  };
}
