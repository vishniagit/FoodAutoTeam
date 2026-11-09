import {defineConfig} from '@playwright/test';
export default defineConfig({testDir:'./tests',testMatch:'home-audit.spec.mjs',workers:1,fullyParallel:false,retries:0,timeout:45000,
 use:{baseURL:process.env.HOME_AUDIT_BASE_URL||'http://127.0.0.1:3008',trace:'retain-on-failure',screenshot:'only-on-failure'},
 projects:[{name:'desktop',use:{viewport:{width:1280,height:900}}},{name:'mobile',use:{viewport:{width:390,height:844},isMobile:true,hasTouch:true,locale:'ru-RU'}}]});
