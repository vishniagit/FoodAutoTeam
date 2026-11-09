import {defineConfig} from '@playwright/test';
import path from 'node:path';
import {existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const libraries=fileURLToPath(new URL('../../.tools/browser-libs/root/usr/lib/x86_64-linux-gnu',import.meta.url));
const browser=fileURLToPath(new URL('../../.tools/browsers/chromium-1243/chrome-linux64/chrome',import.meta.url));
const systemLibraries=fileURLToPath(new URL('../../.tools/browser-libs/root/lib/x86_64-linux-gnu',import.meta.url));
const fonts=fileURLToPath(new URL('../../.tools/browser-libs/fonts.conf',import.meta.url));
const launchOptions=existsSync(libraries)?{...(existsSync(browser)?{executablePath:browser}:{}),env:{...process.env,LD_LIBRARY_PATH:[libraries,systemLibraries,process.env.LD_LIBRARY_PATH].filter(Boolean).join(path.delimiter),FONTCONFIG_FILE:fonts}}:undefined;
export default defineConfig({testDir:'./tests',testMatch:['context-help.spec.mjs','hover-help-settings.spec.mjs'],fullyParallel:false,workers:1,timeout:60000,retries:0,
 outputDir:'../../artifacts/context-help-browser',reporter:[['list'],['json',{outputFile:'../../artifacts/context-help-browser/report.json'}]],
 use:{launchOptions,baseURL:'http://127.0.0.1:3971',trace:'retain-on-failure',screenshot:'only-on-failure'},
 projects:[...[320,390,768,1280,1440].map(width=>({name:'width-'+width,use:{browserName:'chromium',viewport:{width,height:900},isMobile:width<500,hasTouch:width<500,locale:'ru-RU'}})),{name:'landscape',use:{browserName:'chromium',viewport:{width:740,height:320},hasTouch:true,locale:'ru-RU'}}],
 webServer:{command:'node scripts/context-help-preview.mjs',cwd:'../..',url:'http://127.0.0.1:3971',reuseExistingServer:false,timeout:60000,gracefulShutdown:{signal:'SIGTERM',timeout:5000}}
});
