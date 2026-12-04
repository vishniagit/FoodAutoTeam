import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import { dirname, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import ts from "typescript";
import { expect, it } from "vitest";
import { forbiddenCopy, terms } from "./terms";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const baseline = resolve(root, "i18n/terms-baseline.json");
const copyFile = /(?:copy|guide-content|guide-chapters)\.tsx?$/i;

function scanCopy() {
  const counts: Record<string, number> = {};
  const matches: string[] = [];
  for (const entry of readdirSync(root, { recursive: true, withFileTypes: true })
    .filter((file) => file.isFile()).sort((a, b) => a.name.localeCompare(b.name))) {
    const file = resolve(entry.parentPath, entry.name);
    const path = relative(root, file).replaceAll("\\", "/");
    if (!/\.tsx?$/.test(path) || /\.(test|spec|d)\.tsx?$/.test(path)) continue;
    if (!path.startsWith("i18n/") && !copyFile.test(path)) continue;
    const source = ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true);
    function scan(node: ts.Node) {
      if ((ts.isStringLiteralLike(node) || ts.isTemplateLiteralToken(node) || ts.isJsxText(node)) &&
          !ts.isImportDeclaration(node.parent) && !ts.isExportDeclaration(node.parent) &&
          !(ts.isPropertyAssignment(node.parent) && node.parent.name === node)) {
        for (const [term, pattern] of Object.entries(forbiddenCopy)) {
          for (const hit of node.text.matchAll(pattern)) {
            const key = `${path} · ${term}`;
            counts[key] = (counts[key] ?? 0) + 1;
            const line = source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1;
            matches.push(`${path}:${line} · ${hit[0]}`);
          }
        }
      }
      ts.forEachChild(node, scan);
    }
    scan(source);
  }
  return { counts: Object.fromEntries(Object.entries(counts).sort(([a], [b]) => a.localeCompare(b))), matches: matches.sort() };
}

it("defines usable labels and formulas", () => {
  expect(Object.values(terms).every(({ label, help }) => label.length > 0 && help.length > 0)).toBe(true);
  for (const term of [terms.drr, terms.margin, terms.stockDays]) expect(term.help).toContain("÷");
  for (const term of [terms.grossProfit, terms.contributionProfit]) expect(term.help).toContain("−");
});

it("reports technical terms and prevents increases above the recorded baseline", () => {
  const { counts, matches } = scanCopy();
  if (process.env.UXC_COPY_REPORT === "1") console.info(matches.join("\n"));
  console.info(`Технические термины в i18n и copy: ${matches.length}. Для списка задайте UXC_COPY_REPORT=1.`);
  if (process.env.UXC_UPDATE_COPY_BASELINE === "1") {
    writeFileSync(baseline, JSON.stringify(counts, null, 2) + "\n");
    return;
  }
  const allowed: Record<string, number> = JSON.parse(readFileSync(baseline, "utf8"));
  expect(Object.entries(counts).filter(([id, count]) => count > (allowed[id] ?? 0))).toEqual([]);
});
