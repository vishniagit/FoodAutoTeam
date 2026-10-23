import {defineConfig,globalIgnores} from 'eslint/config';
import nextVitals from 'eslint-config-next/core-web-vitals';
import nextTypeScript from 'eslint-config-next/typescript';
import {fileURLToPath} from 'node:url';
import architecture from './architecture.mjs';

export default defineConfig([
 ...nextVitals,
 ...nextTypeScript,
 {plugins:{architecture},rules:{'architecture/boundaries':'error'}},
 {settings:{next:{rootDir:fileURLToPath(new URL('../../apps/web/',import.meta.url))}}},
 globalIgnores(['.next/**','.next-dev/**','.next-context-help/**','out/**','build/**','next-env.d.ts','node_modules/**','public/vendor/photocraft/photocraft-web-*.js']),
]);
