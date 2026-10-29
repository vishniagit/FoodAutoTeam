import {defineConfig} from '@playwright/test';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {existsSync} from 'node:fs';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const preview=process.env.EXPENSE_PREVIEW_ROOT||root;
const browser=path.join(root,'.tools/browsers/chromium-1243/chrome-linux64/chrome');
const libraries=path.join(root,'.tools/browser-libs/root/usr/lib/x86_64-linux-gnu');
const systemLibraries=path.join(root,'.tools/browser-libs/root/lib/x86_64-linux-gnu');
const launchOptions=existsSync(libraries)?{...(existsSync(browser)?{executablePath:browser}:{}),env:{...process.env,LD_LIBRARY_PATH:[libraries,systemLibraries,process.env.LD_LIBRARY_PATH].filter(Boolean).join(path.delimiter),FONTCONFIG_FILE:path.join(root,'.tools/browser-libs/fonts.conf')}}:undefined;
export default defineConfig({testDir:'./tests',testMatch:'expense-plans.spec.mjs',fullyParallel:false,workers:1,timeout:45000,retries:0,
 outputDir:path.join(root,'artifacts/expense-plan-browser'),reporter:[['list'],['json',{outputFile:path.join(root,'artifacts/expense-plan-browser/report.json')}]],
 use:{baseURL:'http://127.0.0.1:3001',trace:'retain-on-failure',screenshot:'only-on-failure',launchOptions},
 projects:[{name:'desktop',use:{browserName:'chromium',viewport:{width:1440,height:1000}}},...[390,320].map(width=>({name:'mobile-'+width,use:{browserName:'chromium',viewport:{width,height:844},isMobile:true,hasTouch:true,locale:'ru-RU'}}))],
 webServer:{command:'"'+process.execPath+'" scripts/ci-browser-smoke.mjs',cwd:preview,url:'http://127.0.0.1:3001',reuseExistingServer:false,timeout:90000,env:{SMOKE_API_PORT:'18865'},gracefulShutdown:{signal:'SIGTERM',timeout:5000}},
});
