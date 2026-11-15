import ts from "typescript";
import { readdir, readFile, writeFile } from "node:fs/promises";
const used = new Set();
async function walk(directory) {
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = `${directory}/${entry.name}`;
    if (entry.isDirectory()) await walk(path);
    else if (/\.tsx?$/.test(path) && path !== "src/i18n/ru.ts") {
      const ast = ts.createSourceFile(
        path,
        await readFile(path, "utf8"),
        ts.ScriptTarget.Latest,
        true,
      );
      function visit(node) {
        if (ts.isStringLiteralLike(node)) used.add(node.text);
        if (
          ts.isCallExpression(node) &&
          ts.isIdentifier(node.expression) &&
          ["msg", "fmt"].includes(node.expression.text) &&
          !ts.isStringLiteralLike(node.arguments[0])
        )
          throw Error(
            `Dynamic translation key in ${path}; preserve its possible values before pruning.`,
          );
        ts.forEachChild(node, visit);
      }
      visit(ast);
    }
  }
}
await walk("src");
const path = "src/i18n/ru.ts",
  code = await readFile(path, "utf8");
const ast = ts.createSourceFile(path, code, ts.ScriptTarget.Latest, true);
let object;
function find(node) {
  if (ts.isVariableDeclaration(node) && node.name.getText(ast) === "messages")
    object = node.initializer.expression;
  ts.forEachChild(node, find);
}
find(ast);
if (!object || !ts.isObjectLiteralExpression(object))
  throw Error("Translation dictionary must be a literal");
const removed = object.properties.filter((p) => !used.has(p.name.text));
const report = {
  total: object.properties.length,
  kept: object.properties.length - removed.length,
  removed: removed.map((p) => p.name.text),
  dynamicKeys: false,
};
if (process.argv.includes("--write")) {
  const transformed = ts.transform(ast, [
    (context) => (source) =>
      ts.visitNode(source, function visit(node) {
        if (node === object)
          return ts.factory.updateObjectLiteralExpression(
            node,
            object.properties.filter((p) => used.has(p.name.text)),
          );
        return ts.visitEachChild(node, visit, context);
      }),
  ]);
  await writeFile(
    path,
    ts
      .createPrinter({ newLine: ts.NewLineKind.LineFeed })
      .printFile(transformed.transformed[0]),
  );
  transformed.dispose();
  await writeFile(
    "../../artifacts/platform/P1-iteration3-copy-prune.json",
    JSON.stringify(report, null, 2) + "\n",
  );
}
console.log(JSON.stringify(report));
