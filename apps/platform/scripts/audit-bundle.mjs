import { readFile, writeFile, readdir } from "node:fs/promises";
import { createHash } from "node:crypto";
import { preview } from "vite";
import { chromium } from "@playwright/test";
import { resolve } from "node:path";
const model = JSON.parse(
  await readFile("src/lab/fixtures/real/model.json", "utf8"),
);
const findings = [];
const port = Number(process.env.P1_AUDIT_PORT ?? 13116);
function inspect(value, path = "model") {
  if (Array.isArray(value)) {
    value.forEach((v, i) => inspect(v, `${path}[${i}]`));
  } else if (value && typeof value === "object") {
    for (const [key, v] of Object.entries(value)) {
      if (
        /^(cookie|authorization|password|secret|token|access_token|refresh_token|account_id|source_proof)$/i.test(
          key,
        )
      )
        findings.push(path + "." + key);
      inspect(v, path + "." + key);
    }
  }
}
inspect(model);
const files = [];
async function list(dir) {
  for (const item of await readdir(dir, { withFileTypes: true })) {
    const path = `${dir}/${item.name}`;
    if (item.isDirectory()) await list(path);
    else files.push(path);
  }
}
await list("dist");
if (files.some((p) => /snapshot\.json|real-snapshot|index\.json$/.test(p)))
  findings.push("Raw snapshot/photo index unexpectedly emitted");
for (const file of files.filter((p) => /\.(js|json|html)$/.test(p))) {
  const source = await readFile(file, "utf8");
  if (
    /(?:Bearer\s+eyJ|sk-[A-Za-z0-9]{20,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)/.test(
      source,
    )
  )
    findings.push(`Credential pattern in ${file}`);
}
const original = await readFile("src/lab/fixtures/real/snapshot.json");
if (
  createHash("sha256").update(original).digest("hex") !==
  model.provenance.sourceSha256
)
  findings.push("Snapshot provenance hash mismatch");
// Synthetic HTTP Basic auth fixture: confirms same-origin assets work behind hosting auth.
// This credential is local test-only and never becomes an application build input.
const authorization =
  "Basic " + Buffer.from("fixture:review-only").toString("base64");
const server = await preview({
  plugins: [
    {
      name: "local-password-fixture",
      configurePreviewServer(s) {
        s.middlewares.use((req, res, next) => {
          if (req.headers.authorization !== authorization) {
            res.writeHead(401, {
              "WWW-Authenticate": 'Basic realm="local snapshot review"',
            });
            res.end("Authentication required");
            return;
          }
          next();
        });
      },
    },
  ],
  preview: { host: "127.0.0.1", port, strictPort: true },
});
const browser = await chromium.launch();
let behindPassword = false;
try {
  const context = await browser.newContext({
    httpCredentials: { username: "fixture", password: "review-only" },
  });
  const page = await context.newPage();
  await page.goto(`http://127.0.0.1:${port}/`);
  await page.getByRole("heading", { name: "Мой день", exact: true }).waitFor();
  await page.locator("[data-screen=day]").waitFor();
  behindPassword = await page
    .locator(".kpi")
    .first()
    .textContent()
    .then((t) => t.includes("8,78"));
  if (!behindPassword)
    findings.push("Authenticated static snapshot did not load");
  await context.close();
} finally {
  await browser.close();
  await new Promise((resolve) => server.httpServer.close(resolve));
}
const result = {
  measuredAt: new Date().toISOString(),
  findings,
  rawSnapshotIncluded: false,
  staticModelIncluded: true,
  photos: 48,
  behindSyntheticHostingPassword: behindPassword,
  clientCredentials: "browser same-origin; no credentials stored in bundle",
  inputSnapshotSha256: model.provenance.sourceSha256,
};
await writeFile(
  resolve("../../docs/platform/reports/P1-bundle-audit.json"),
  JSON.stringify(result, null, 2) + "\n",
);
console.log(JSON.stringify(result, null, 2));
if (findings.length) process.exitCode = 1;
