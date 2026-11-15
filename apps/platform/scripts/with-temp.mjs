import { mkdtemp, rm } from "node:fs/promises";
import { spawn } from "node:child_process";
import { resolve } from "node:path";
const directory = await mkdtemp("/tmp/codex-P2-");
const [command, ...args] = process.argv.slice(2);
const file =
  command === "playwright"
    ? resolve("node_modules/@playwright/test/cli.js")
    : resolve(command);
try {
  process.exitCode = await new Promise((done, reject) => {
    const child = spawn(process.execPath, [file, ...args], {
      stdio: "inherit",
      env: {
        ...process.env,
        TMPDIR: directory,
        TMP: directory,
        TEMP: directory,
      },
    });
    child.on("error", reject);
    child.on("close", (code) => done(code ?? 1));
  });
} finally {
  await rm(directory, { recursive: true, force: false });
}
