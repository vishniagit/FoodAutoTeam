import {defineConfig} from '@playwright/test';
import base from './product-economics.config.mjs';
export default defineConfig({...base,testMatch:'unit-cost-workbook.spec.mjs',timeout:120000,
 metadata:{unitCostReview:true},
 outputDir:'../../artifacts/unit-cost-review/20261030/browser-results',
 use:{...base.use,baseURL:'http://127.0.0.1:3117'}});
