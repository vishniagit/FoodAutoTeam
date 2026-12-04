import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { posix } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
const require = createRequire(new URL('../../apps/platform/package.json', import.meta.url));
const ts = require('typescript');
const sourceRoot = 'apps/platform/src';
const sourceCode = /\.(?:[cm]?[jt]sx?|css)$/;
const read = path => readFileSync(new URL(path, new URL('../../', import.meta.url)), 'utf8');

function matches(pattern) {
  const expression = pattern.split(/(\*\*|\*)/).map(part => {
    if (part === '**') return '.*';
    if (part === '*') return '[^/]*';
    return part.replace(/[|\\{}()[\]^$+?.]/g, '\\$&');
  }).join('');
  return new RegExp('^' + expression + '$');
}

function sourceFiles() {
  const paths = execFileSync('git', ['ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', sourceRoot],
    { cwd: root, encoding: 'utf8' });
  return [...new Set(paths.split('\0').filter(path => path && existsSync(root + path)))].sort();
}

export function importSpecifiers(path, source) {
  if (path.endsWith('.css')) {
    return Array.from(source.matchAll(/^\s*@import\s+(?:url\(\s*)?["']([^"']+)["']/gm), match => match[1]);
  }
  if (!/\.[cm]?[jt]sx?$/.test(path) || path.endsWith('.d.ts')) return [];
  const imports = [];
  function visit(node) {
    if (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) {
      if (node.moduleSpecifier) add(node.moduleSpecifier);
    } else if (ts.isImportTypeNode(node) && ts.isLiteralTypeNode(node.argument)) {
      add(node.argument.literal);
    } else if (ts.isExternalModuleReference(node)) {
      add(node.expression);
    } else if (ts.isCallExpression(node) &&
        (node.expression.kind === ts.SyntaxKind.ImportKeyword || node.expression.getText() === 'require')) {
      if (node.arguments.length) add(node.arguments[0]);
    } else if (ts.isCallExpression(node) && node.expression.getText() === 'import.meta.glob') {
      const pattern = node.arguments[0];
      if (pattern && ts.isArrayLiteralExpression(pattern)) pattern.elements.forEach(add);
      else add(pattern);
    }
    ts.forEachChild(node, visit);
  }
  function add(node) {
    if (node && ts.isStringLiteralLike(node)) imports.push(node.text);
  }
  visit(ts.createSourceFile(path, source, ts.ScriptTarget.Latest, true));
  return imports;
}

export function resolveLocal(from, specifier, known) {
  if (!specifier.startsWith('.')) return undefined;
  const base = posix.join(posix.dirname(from), specifier.split(/[?#]/, 1)[0]);
  const stem = base.replace(/\.[cm]?jsx?$/, '');
  const extensions = ['.ts', '.tsx', '.d.ts', '.js', '.jsx', '.mjs'];
  return [base, ...extensions.map(extension => stem + extension),
    ...extensions.map(extension => posix.join(base, 'index' + extension))].find(path => known.has(path));
}

export function frontendViolations() {
  const { blocks } = JSON.parse(read('tools/blocks/blocks.json'));
  const files = sourceFiles();
  const known = new Set(files);
  const owner = new Map();
  const publicFiles = new Set();
  const patterns = Object.entries(blocks).flatMap(([name, block]) => block.frontend.map(pattern => [name, matches(pattern)]));
  const publicPatterns = Object.entries(blocks).flatMap(([name, block]) => block.public.map(pattern => [name, matches(pattern)]));
  for (const path of files) {
    const found = patterns.filter(([, pattern]) => pattern.test(path));
    if (found.length !== 1) throw new Error(`Expected one block for ${path}, got ${found.map(([name]) => name)}`);
    const [name] = found[0];
    owner.set(path, name);
    if (publicPatterns.some(([block, pattern]) => block === name && pattern.test(path))) publicFiles.add(path);
  }
  const edges = new Set();
  for (const path of files) {
    if (!sourceCode.test(path)) continue;
    for (const specifier of importSpecifiers(path, read(path))) {
      const pattern = specifier.startsWith('.') && specifier.includes('*')
        ? matches(posix.join(posix.dirname(path), specifier))
        : undefined;
      const targets = pattern
        ? files.filter(file => pattern.test(file))
        : [resolveLocal(path, specifier, known)];
      for (const target of targets) {
        if (target && owner.get(path) !== owner.get(target) && !publicFiles.has(target)) {
          edges.add(JSON.stringify([path, target]));
        }
      }
    }
  }
  return [...edges].sort().map(row => JSON.parse(row));
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const current = frontendViolations();
  if (process.argv.includes('--emit')) {
    console.log(JSON.stringify(current));
  } else {
    const saved = JSON.parse(read('tools/blocks/baseline.json')).typescript;
    if (!Array.isArray(saved)) {
      throw new Error('tools/blocks/baseline.json has no "typescript" list; regenerate it with: node tools/blocks/frontend.mjs --emit');
    }
    const baseline = saved.map(row => JSON.stringify(row));
    const expected = new Set(baseline);
    const observed = new Set(current.map(row => JSON.stringify(row)));
    const added = [...observed].filter(row => !expected.has(row));
    const stale = [...expected].filter(row => !observed.has(row));
    if (added.length || stale.length || baseline.length !== expected.size) {
      console.error({ added, removeFromBaseline: stale, duplicateBaselineEntries: baseline.length - expected.size });
      process.exitCode = 1;
    } else {
      console.log(`${observed.size} frontend violations`);
    }
  }
}
