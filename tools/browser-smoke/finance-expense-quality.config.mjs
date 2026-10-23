import {defineConfig} from '@playwright/test';
import base from './context-help.config.mjs';

export default defineConfig({...base,testMatch:'finance-expense-quality.spec.mjs',
 outputDir:'../../artifacts/finance-expense-quality-browser',
 reporter:[['list'],['json',{outputFile:'../../artifacts/finance-expense-quality-browser/report.json'}]],
});
