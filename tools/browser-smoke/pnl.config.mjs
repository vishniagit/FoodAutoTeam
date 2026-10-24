import {defineConfig} from '@playwright/test';
import path from 'node:path';
import {existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const libraries=path.join(root,'.tools/browser-libs/root/usr/lib/x86_64-linux-gnu');
const systemLibraries=path.join(root,'.tools/browser-libs/root/lib/x86_64-linux-gnu');
const browser=path.join(root,'.tools/browsers/chromium-1243/chrome-linux64/chrome');
const fonts=path.join(root,'.tools/browser-libs/fonts.conf');
const launchOptions=existsSync(libraries)?{...(existsSync(browser)?{executablePath:browser}:{}),env:{...process.env,LD_LIBRARY_PATH:[libraries,systemLibraries,process.env.LD_LIBRARY_PATH].filter(Boolean).join(path.delimiter),FONTCONFIG_FILE:fonts}}:undefined;
export default defineConfig({testDir:'./tests',testMatch:'pnl.spec.mjs',workers:1,fullyParallel:false,timeout:45000,retries:0,
 outputDir:'../../artifacts/pnl-browser',reporter:'list',
 use:{baseURL:process.env.PNL_BASE_URL||'http://127.0.0.1:3114',trace:'retain-on-failure',screenshot:'only-on-failure',launchOptions},
 projects:[{name:'desktop',use:{viewport:{width:1440,height:900}}},{name:'tablet',use:{viewport:{width:820,height:1000}}},{name:'mobile',use:{viewport:{width:390,height:844},isMobile:true,hasTouch:true}}]});
