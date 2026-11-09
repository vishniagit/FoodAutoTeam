import {defineConfig} from '@playwright/test';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const libraries=path.join(root,'.tools/browser-libs/root');
const launchOptions={executablePath:path.join(root,'.tools/browsers/chromium-1243/chrome-linux64/chrome'),env:{...process.env,LD_LIBRARY_PATH:libraries+'/usr/lib/x86_64-linux-gnu:'+libraries+'/lib/x86_64-linux-gnu',FONTCONFIG_FILE:path.join(root,'.tools/browser-libs/fonts.conf')}};
export default defineConfig({testDir:'./tests',testMatch:'supply-sales.spec.mjs',workers:1,timeout:90000,retries:0,
 outputDir:'../../artifacts/supply-sales-browser',reporter:[['list'],['json',{outputFile:'../../artifacts/supply-sales-browser/results.json'}]],
 use:{baseURL:'http://127.0.0.1:3114',actionTimeout:20000,navigationTimeout:45000,trace:'retain-on-failure',screenshot:'only-on-failure',launchOptions},
 projects:[{name:'desktop',use:{browserName:'chromium',viewport:{width:1440,height:1000}}},{name:'tablet',use:{browserName:'chromium',viewport:{width:820,height:1000}}},...[320,390].map(width=>({name:'mobile-'+width,use:{browserName:'chromium',viewport:{width,height:844},isMobile:true,hasTouch:true,locale:'ru-RU'}}))]});
