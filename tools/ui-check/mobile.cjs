const {open}=require('./common.cjs');
const {pageOverflow}=require('./page-overflow.cjs');
const {buttonTextOverflow}=require('./button-text.cjs');
(async()=>{
 const {browser,page,base,paths}=await open(390,844);
 let failed=0;
 try{
  for(const [width,height] of [[390,844],[844,390]]){
   await page.setViewportSize({width,height});
   for(const path of paths){
    await page.goto(base+path);await page.waitForTimeout(1500);
    const overflow=await page.evaluate(pageOverflow),buttons=await page.evaluate(buttonTextOverflow);
    const bad=overflow.S>overflow.W+1||buttons.length;
    failed+=bad?1:0;
    console.log(JSON.stringify({path,width,height,theme:await page.locator('html').getAttribute('data-theme'),pageOverflow:overflow.S>overflow.W+1,buttons}));
   }
  }
 }finally{await browser.close()}
 process.exitCode=failed?1:0;
})();
