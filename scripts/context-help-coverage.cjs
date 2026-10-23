// Deterministic coverage inventory. Does not start Next, contact APIs or mutate data.
const fs=require('node:fs'),path=require('node:path');
const ts=require('../tools/lint/node_modules/typescript');
const root=path.resolve(__dirname,'..'),web=path.join(root,'apps/web'),cache=new Map();
function load(file){
 file=path.resolve(file);if(cache.has(file))return cache.get(file);
 const exports={};cache.set(file,exports);
 const js=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
 const localRequire=name=>name.startsWith('.')?load(path.resolve(path.dirname(file),name+'.ts')):require(name);
 new Function('exports','require',js)(exports,localRequire);return exports;
}
const {pageRegistry}=load(path.join(web,'lib/navigation/registry.ts'));
const {retainedTools}=load(path.join(web,'lib/retainedTools.ts'));
const {contextHelpEntries}=load(path.join(web,'lib/contextHelpContent.ts'));
const sources=[];
function visit(folder){for(const entry of fs.readdirSync(folder,{withFileTypes:true})){const file=path.join(folder,entry.name);if(entry.isDirectory())visit(file);else if(/\.tsx?$/.test(file)){const source=fs.readFileSync(file,'utf8');const ids=[...new Set([...source.matchAll(/\bid\s*:\s*'([\w-]+\.[\w.-]+)'/g)].map(m=>m[1]).filter(id=>id in contextHelpEntries))];if(ids.length)sources.push({file:path.relative(root,file),ids});}}}
visit(path.join(web,'features'));visit(path.join(web,'components'));
const inventory={pages:pageRegistry.map(page=>({href:page.href,permission:page.permission,anyPermissions:page.anyPermissions,knowledge:page.knowledge,entry:'PageHeader via WorkspaceNavigationProvider'})),tools:retainedTools.map(tool=>({href:'/tools/'+tool.id,permission:tool.permission,retained:tool.retained,entry:'PageHeader and source blocks'})),productTabs:['overview','sales','economics','content','stock','supply','documents','history'],definitions:Object.keys(contextHelpEntries).length,sources};
fs.writeFileSync(path.join(root,'docs/context-help-coverage.json'),JSON.stringify(inventory,null,2)+'\n');
console.log(JSON.stringify({pages:inventory.pages.length,tools:inventory.tools.length,productTabs:inventory.productTabs.length,definitions:inventory.definitions,sourceFiles:sources.length}));
