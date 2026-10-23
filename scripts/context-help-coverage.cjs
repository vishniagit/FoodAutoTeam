// Deterministic UI inventory: registry IDs, actual fields/tiles and the 20 audited boundaries.
// Does not start Next, contact APIs or mutate business data.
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
const {PRODUCT_TABS}=load(path.join(web,'lib/productTabs.ts'));
const {contextHelpEntries}=load(path.join(web,'lib/contextHelpContent.ts'));
const {contextHelpAuditCases}=load(path.join(web,'lib/contextHelpCoverage.ts'));
const bindings=load(path.join(web,'lib/contextHelpFields.ts'));
const flatten=value=>typeof value==='string'?[value]:Object.values(value).flatMap(flatten);
const sources=[],files=new Map();
function inspect(file){
 const source=fs.readFileSync(file,'utf8'),sf=ts.createSourceFile(file,source,ts.ScriptTarget.Latest,true,file.endsWith('.tsx')?ts.ScriptKind.TSX:ts.ScriptKind.TS),ids=new Set(),elements={},usedBindings=[];
 function visit(node){
  if(ts.isStringLiteral(node)&&node.text in contextHelpEntries)ids.add(node.text);
  if(ts.isJsxOpeningElement(node)||ts.isJsxSelfClosingElement(node)){const tag=node.tagName.getText(sf);if(/Help|Kpi|Metric|Chart/.test(tag))elements[tag]=(elements[tag]??0)+1;}
  ts.forEachChild(node,visit);
 }
 visit(sf);
 for(const [name,definition]of Object.entries(bindings))if(new RegExp('\\b'+name+'\\b').test(source)){usedBindings.push(name);for(const id of flatten(definition))ids.add(id)}
 // Result helpers carry explicit source-keyed metric bindings through a function.
 if(source.includes('scenarioResultHelp'))for(const id of flatten(bindings.scenarioMetricIds))ids.add(id);
 const record={file:path.relative(root,file),ids:[...ids].sort(),elements,bindings:usedBindings};files.set(path.relative(web,file),record);
 if(ids.size||Object.keys(elements).length)sources.push(record);
}
function visit(folder){for(const entry of fs.readdirSync(folder,{withFileTypes:true})){const file=path.join(folder,entry.name);if(entry.isDirectory())visit(file);else if(/\.tsx?$/.test(file))inspect(file)}}
for(const dir of ['features','components','ui'])visit(path.join(web,dir));
for(const name of ['contextHelpFields.ts','contextHelp.ts','contextHelpContent.ts','contextHelpAudit.ts','productTabs.ts'])inspect(path.join(web,'lib',name));
const audited=contextHelpAuditCases.map(item=>{
 const ids=new Set(item.files.flatMap(file=>files.get(file)?.ids??[]));
 for(const id of item.ids){if(!(id in contextHelpEntries))throw Error('Unknown audited ID: '+id);if(!ids.has(id))throw Error('Missing audited UI binding '+item.audit+': '+id)}
 return {...item,status:'bindings-verified'};
});
const inventory={pages:pageRegistry.map(page=>({href:page.href,permission:page.permission,anyPermissions:page.anyPermissions,knowledge:page.knowledge,entry:'PageHeader; individual UI bindings are inventoried separately'})),tools:retainedTools.map(tool=>({href:'/tools/'+tool.id,permission:tool.permission,retained:tool.retained,entry:'PageHeader; source components are inventoried separately'})),productTabs:PRODUCT_TABS.map(([key,label])=>({key:key||'overview',label})),definitions:Object.keys(contextHelpEntries).length,audited,sources};
const output=JSON.stringify(inventory,null,2)+'\n',destination=path.join(root,'docs/context-help-coverage.json');
if(process.argv.includes('--check')){if(fs.readFileSync(destination,'utf8')!==output)throw Error('Help inventory is stale. Run scripts/context-help-coverage.cjs.')}else fs.writeFileSync(destination,output);
console.log(JSON.stringify({pages:inventory.pages.length,tools:inventory.tools.length,productTabs:inventory.productTabs.length,definitions:inventory.definitions,audited:audited.length,sourceFiles:sources.length}));
