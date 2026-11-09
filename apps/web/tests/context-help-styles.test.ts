import {createRequire} from 'node:module';
import {readFileSync,realpathSync} from 'node:fs';
import {dirname,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {expect,it} from 'vitest';

it('compiles help and modal parent selectors with Next CSS Modules pure mode',async()=>{
 // Vite accepts global-only selectors that the production Next loader rejects.
 const web=resolve(dirname(fileURLToPath(import.meta.url)),'..');
 const nextRequire=createRequire(realpathSync(resolve(web,'node_modules/next/package.json')));
 const postcss=nextRequire('postcss');
 const local=nextRequire('next/dist/compiled/postcss-modules-local-by-default');
 const scope=nextRequire('next/dist/compiled/postcss-modules-scope');
 const file=resolve(web,'ui/ContextHelp.module.css');
 const result=await postcss([local({mode:'pure'}),scope()]).process(readFileSync(file,'utf8'),{from:file});
 expect(result.warnings()).toEqual([]);
 expect(result.css.length).toBeGreaterThan(0);
});
