import {defineConfig,globalIgnores} from 'eslint/config';
import nextVitals from 'eslint-config-next/core-web-vitals';
import nextTypeScript from 'eslint-config-next/typescript';
import {fileURLToPath} from 'node:url';

export default defineConfig([
 ...nextVitals,
 ...nextTypeScript,
 {settings:{next:{rootDir:fileURLToPath(new URL('../../apps/web/',import.meta.url))}}},
 globalIgnores(['.next/**','.next-dev/**','out/**','build/**','next-env.d.ts','node_modules/**','public/vendor/photocraft/photocraft-web-*.js']),
]);
