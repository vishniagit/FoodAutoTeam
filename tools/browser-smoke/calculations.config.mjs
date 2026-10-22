import {defineConfig} from '@playwright/test';
export default defineConfig({testDir:'./tests',testMatch:'calculations.spec.mjs',fullyParallel:false,workers:1,timeout:45000,retries:0,
 outputDir:'../../artifacts/calculation-browser',reporter:[['list'],['json',{outputFile:'../../artifacts/ui-shots/calculations-preview-20261022/report.json'}]],
 use:{baseURL:process.env.CALCULATION_BASE_URL||'http://127.0.0.1:3103',trace:'retain-on-failure',screenshot:'only-on-failure'},
 projects:[{name:'desktop',use:{browserName:'chromium',viewport:{width:1280,height:900}}},...[320,360,390,430].map(width=>({name:'mobile-'+width,use:{browserName:'chromium',viewport:{width,height:844},isMobile:true,hasTouch:true,locale:'ru-RU'}}))]});
