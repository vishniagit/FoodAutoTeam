import {defineConfig} from '@playwright/test';
import original from './supply-sales.config.mjs';
export default defineConfig({...original,testMatch:'b2b-orders.spec.mjs',timeout:120000,
 outputDir:'../../artifacts/crm-b2b-verification/browser',
 reporter:[['list'],['json',{outputFile:'../../artifacts/crm-b2b-verification/browser.json'}]],
 projects:original.projects.filter(project=>['desktop','mobile-390'].includes(project.name))});
