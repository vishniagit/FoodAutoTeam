import base from './supply-sales.config.mjs';
export default {...base,testMatch:'telegram-menu.spec.mjs',outputDir:'../../artifacts/telegram-menu-browser',
 reporter:[['list'],['json',{outputFile:'../../artifacts/telegram-menu-browser/results.json'}]]};
