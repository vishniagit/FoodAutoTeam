const {open}=require('./common.cjs');
const {cardOverlap}=require('./card-overlap.cjs');
(async()=>{
 const {browser,page,base,paths}=await open(390,844);let failed=0;
 try{for(const path of paths){
  await page.goto(base+path);await page.waitForTimeout(4500);
  const result=await page.evaluate(cardOverlap);
  failed+=result.issues.length?1:0;
  console.log((result.issues.length?'FAIL ':'ok   ')+path+' cards '+result.checked+(result.issues.length?' '+JSON.stringify(result.issues.slice(0,8)):''));
 }}finally{await browser.close()}
 process.exitCode=failed?1:0;
})().catch(error=>{console.error(error.message);process.exitCode=1});
