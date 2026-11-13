import base from './finance-management.config.mjs';
export default {...base,testMatch:'pnl-sheet.spec.mjs',outputDir:'../../artifacts/pnl-sheet/browser',
 reporter:[['list'],['json',{outputFile:'../../artifacts/pnl-sheet/browser/results.json'}]]};
