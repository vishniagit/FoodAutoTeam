import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

// Resolve the exact dependency used by the Next lint toolchain, including pnpm's patch.
const lintRequire = createRequire(new URL('../tools/lint/package.json', import.meta.url));
const configRequire = createRequire(lintRequire.resolve('eslint-config-next'));
const pluginRequire = createRequire(configRequire.resolve('@next/eslint-plugin-next'));
const globRequire = createRequire(pluginRequire.resolve('fast-glob'));
const matchRequire = createRequire(globRequire.resolve('micromatch'));
const braces = matchRequire('braces');

assert.deepEqual(braces.expand('sku-{red,blue}-{01..03}'), [
  'sku-red-01', 'sku-red-02', 'sku-red-03',
  'sku-blue-01', 'sku-blue-02', 'sku-blue-03',
]);
assert.equal(braces.stringify(braces.parse('a{b,c}d')), 'a{b,c}d');
assert.equal(braces.compile('a{b,c}d'), 'a(b|c)d');
assert.deepEqual(braces.expand('"{literal}"'), ['{literal}']);
assert.equal(braces.stringify('\\{escaped\\}'), '{escaped}');
for (const char of ['{', '(']) {
  const close = char === '{' ? '}' : ')';
  for (const suffix of [close.repeat(10000), '']) {
    const input = char.repeat(10000) + 'x' + suffix;
    for (const method of ['parse', 'compile', 'expand', 'stringify']) {
      assert.throws(() => braces[method](input), SyntaxError, `${method}: deep ${char}`);
    }
  }
}
let ast = { type: 'text', value: 'leaf' };
for (let i = 0; i < 10000; i++) ast = { type: 'paren', nodes: [ast] };
const cyclic = { type: 'root', nodes: [] };
cyclic.nodes.push(cyclic);
for (const method of ['compile', 'expand', 'stringify']) {
  assert.throws(() => braces[method](ast), SyntaxError);
  assert.throws(() => braces[method](cyclic), SyntaxError);
}
console.log('braces patch: normal globs, deep balanced/unbalanced input, direct AST and cycles PASS');
