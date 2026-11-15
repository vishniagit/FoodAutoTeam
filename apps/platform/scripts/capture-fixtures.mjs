import { mkdir, writeFile } from "node:fs/promises";
// This intentionally accepts only the two isolated stand ports from the brief.
// API responses are saved outside git for review/redaction before inclusion in P1.
const base = new URL(process.env.PLATFORM_STAND_URL ?? "http://127.0.0.1:8790");
if (
  base.protocol !== "http:" ||
  !["127.0.0.1", "localhost"].includes(base.hostname) ||
  !["8790", "13110"].includes(base.port) ||
  base.pathname !== "/" ||
  base.username ||
  base.password ||
  base.search ||
  base.hash
)
  throw new Error(
    "Only an isolated loopback stand on :8790 or :13110 is allowed",
  );
const endpoints = ["/catalog", "/tasks", "/pnl/2026-10"];
const output = new URL(
  "../../../artifacts/platform/P1-fixture-capture/",
  import.meta.url,
);
await mkdir(output, { recursive: true });
const results = [];
for (const endpoint of endpoints) {
  try {
    const response = await fetch(new URL(endpoint, base), {
      method: "GET",
      redirect: "error",
      signal: AbortSignal.timeout(3000),
      headers: {
        Accept: "application/json",
        ...(process.env.PLATFORM_STAND_COOKIE
          ? { Cookie: process.env.PLATFORM_STAND_COOKIE }
          : {}),
      },
    });
    if (!response.ok) {
      results.push({ endpoint, status: response.status, captured: false });
      continue;
    }
    const body = await response.json();
    const file = `${endpoint.slice(1).replaceAll("/", "-")}.json`;
    await writeFile(new URL(file, output), JSON.stringify(body, null, 2), {
      mode: 0o600,
    });
    results.push({ endpoint, status: response.status, captured: true, file });
  } catch {
    results.push({
      endpoint,
      captured: false,
      reason: "Стенд недоступен; запрос не повторялся",
    });
  }
}
await writeFile(
  new URL("provenance.json", output),
  JSON.stringify(
    {
      capturedAt: new Date().toISOString(),
      base: base.origin,
      requestsPerEndpoint: 1,
      results,
    },
    null,
    2,
  ),
);
console.log(JSON.stringify(results, null, 2));
if (results.some((r) => !r.captured)) process.exitCode = 1;
