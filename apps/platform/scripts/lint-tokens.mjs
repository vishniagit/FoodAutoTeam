import { readdir, readFile } from "node:fs/promises";
import { typographyFailures } from "./typography-rules.mjs";
const failures = [];
async function walk(directory) {
  for (const file of await readdir(directory, { withFileTypes: true })) {
    const path = `${directory}/${file.name}`;
    if (file.isDirectory()) {
      if (!["api", "i18n"].includes(file.name)) await walk(path);
      continue;
    }
    if (
      !/\.(tsx?|css)$/.test(path) ||
      path.includes(".test.") ||
      path.endsWith("tokens.css")
    )
      continue;
    const source = await readFile(path, "utf8");
    if (path.endsWith(".css"))
      failures.push(
        ...typographyFailures(source).map((message) => `${path}: ${message}`),
      );
    if (/#[\da-f]{3,8}\b/i.test(source))
      failures.push(`${path}: color literal outside tokens`);
    if (
      /\b(?:p[xytrbl]?|m[xytrbl]?|gap|w|h|min-w|max-w|rounded)-\[/.test(source)
    )
      failures.push(`${path}: arbitrary Tailwind geometry`);
    if (path.endsWith(".css"))
      for (const match of source.matchAll(
        /(?:^|[;{])\s*(padding(?:-[a-z]+)?|margin(?:-[a-z]+)?|gap|row-gap|column-gap)\s*:\s*([^;}]+)/g,
      )) {
        if (
          /-?[\d.]+px/.test(match[2]) &&
          [...match[2].matchAll(/(-?[\d.]+)px/g)].some(
            (m) => Number(m[1]) % 4 !== 0,
          )
        )
          failures.push(
            `${path}: spacing outside 4px grid: ${match[0].trim()}`,
          );
      }
  }
}
await walk("src");
if (failures.length) {
  console.error(failures.join("\n"));
  process.exitCode = 1;
} else
  console.log(
    "PASS: semantic typography, no hex outside tokens, no arbitrary Tailwind geometry, CSS spacing follows 4px grid",
  );
