import {ESLint} from 'eslint';
import {fileURLToPath} from 'node:url';

const project=fileURLToPath(new URL('../../apps/web/',import.meta.url));
const config=fileURLToPath(new URL('./eslint.config.mjs',import.meta.url));
const eslint=new ESLint({cwd:project,overrideConfigFile:config});
const results=await eslint.lintFiles(['.']);
const formatter=await eslint.loadFormatter('stylish');
process.stdout.write(formatter.format(results));
const errors=results.reduce((sum,row)=>sum+row.errorCount,0);
const warnings=results.reduce((sum,row)=>sum+row.warningCount,0);
const rules={};
for(const row of results)for(const message of row.messages){const name=message.ruleId||'parser';rules[name]=(rules[name]||0)+1;}
console.log(JSON.stringify({files:results.length,errors,warnings,rules}));
console.log('Gate scope: entire web project; errors and warnings fail verification.');
process.exitCode=results.some(row=>row.errorCount>0||row.warningCount>0)?1:0;
