import {defineConfig} from '@playwright/test';
import path from 'node:path';
import {existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const libraries=fileURLToPath(new URL('../../.tools/browser-libs/root/usr/lib/x86_64-linux-gnu',import.meta.url));
const systemLibraries=fileURLToPath(new URL('../../.tools/browser-libs/root/lib/x86_64-linux-gnu',import.meta.url));
const browser=fileURLToPath(new URL('../../.tools/browsers/chromium-1243/chrome-linux64/chrome',import.meta.url));
const fonts=fileURLToPath(new URL('../../.tools/browser-libs/fonts.conf',import.meta.url));
const launchOptions=existsSync(libraries)?{...(existsSync(browser)?{executablePath:browser}:{}),env:{...process.env,
 LD_LIBRARY_PATH:[libraries,systemLibraries,process.env.LD_LIBRARY_PATH].filter(Boolean).join(path.delimiter),FONTCONFIG_FILE:fonts}}:undefined;
const output='../../artifacts/group-chats/'+(process.env.CHAT_BROWSER_SCOPE==='revocation'?'browser-revocation':'browser');
export default defineConfig({
 webServer:{command:'"'+process.execPath+'" scripts/group-chats-preview.mjs',cwd:fileURLToPath(new URL('../..',import.meta.url)),
  url:'http://127.0.0.1:3117/login',timeout:120000,reuseExistingServer:false,
  gracefulShutdown:{signal:'SIGTERM',timeout:10000}},
 testDir:'./tests',testMatch:'group-chats.spec.mjs',workers:1,fullyParallel:false,retries:0,timeout:90000,expect:{timeout:15000},
 outputDir:output,
 reporter:[['list'],['json',{outputFile:output+'/results.json'}]],
 use:{launchOptions,baseURL:'http://127.0.0.1:3117',trace:'retain-on-failure',screenshot:'only-on-failure',locale:'ru-RU'},
 projects:[
  {name:'desktop',use:{browserName:'chromium',viewport:{width:1440,height:1000}}},
  {name:'mobile-320',use:{browserName:'chromium',viewport:{width:320,height:740},isMobile:true,hasTouch:true}},
  {name:'mobile-390',use:{browserName:'chromium',viewport:{width:390,height:844},isMobile:true,hasTouch:true}},
 ],
});
