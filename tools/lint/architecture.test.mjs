import {test} from 'node:test';
import assert from 'node:assert/strict';
import {Linter} from 'eslint';
import {createBoundaryRule} from './architecture.mjs';

const root='/project/apps/web';
const rule=createBoundaryRule({allowedEdges:['features/finance/Existing.js -> features/products/ProductScope'],legacyFiles:['components/Existing.js']},root);
const scenarios={
 valid:[
  {filename:root+'/features/sales/Page.js',code:"import {x} from './api.js';"},
  {filename:root+'/ui/Button.js',code:"import {format} from '../lib/format.js';"},
  {filename:root+'/features/finance/Existing.js',code:"import {ProductScope} from '../products/ProductScope';"},
  {filename:root+'/features/finance/Page.js',code:"import {useSession} from '../workspace/AppShell';"},
  {filename:root+'/components/Existing.js',code:'export const existing=true;'},
 ],
 invalid:[
  {filename:root+'/features/finance/New.js',code:"import {ProductScope} from '../products/ProductScope';",errors:[{messageId:'crossBoundary'}]},
  {filename:root+'/lib/data.js',code:"export {Page} from '../features/products/Page';",errors:[{messageId:'crossBoundary'}]},
  {filename:root+'/ui/Picker.js',code:"const legacy=import('../components/Picker');",errors:[{messageId:'crossBoundary'}]},
  {filename:root+'/components/New.js',code:'export const business=true;',errors:[{messageId:'newLegacy'}]},
  {filename:root+'/features/finance/New.js',code:"import {AppShell} from '../workspace/AppShell';",errors:[{messageId:'crossBoundary'}]},
 ],
};
for(const [kind,fixtures] of Object.entries(scenarios))for(const fixture of fixtures){
 test(kind+': '+fixture.code,()=>{
  const linter=new Linter({cwd:root});
  const messages=linter.verify(fixture.code,{languageOptions:{ecmaVersion:2022,sourceType:'module'},plugins:{architecture:{rules:{boundaries:rule}}},rules:{'architecture/boundaries':'error'}},{filename:fixture.filename});
  assert.deepEqual(messages.map(message=>message.messageId),(fixture.errors??[]).map(error=>error.messageId),JSON.stringify(messages));
 });
}
