// Offline visual smoke checks; screenshots remain in the restricted local output.
const {chromium}=require('playwright');
const {pathToFileURL}=require('node:url');
const path=require('node:path');
const fs=require('node:fs');
(async()=>{
 const root=path.resolve(__dirname,'..','local_work','checkpoint');
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const results=[];
 try{
  for(const width of [1440,390]){
   const context=await browser.newContext({offline:true,viewport:{width,height:960}});
   const page=await context.newPage();
   const external=[];page.on('request',r=>{if(!r.url().startsWith('file:'))external.push(r.url());});
   await page.goto(pathToFileURL(path.join(root,'trajectories','S11','index.html')).href);
   await page.locator('nav a[href="#V13"]').click();
   await page.locator('#V13 details').first().evaluate(el=>{el.open=true;});
   const data=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth,
    visits:document.querySelectorAll('section[id^="V"]').length,notes:document.querySelectorAll('pre').length,
    target:location.hash,body:document.body.innerText.includes('结构化临床事件抽样')}));
   if(data.overflow||data.visits!==15||data.notes!==74||data.target!=='#V13'||!data.body||external.length)
    throw Error('Trajectory layout invariant: '+JSON.stringify(data));
   await page.screenshot({path:path.join(root,'trajectory-'+width+'.png')});
   results.push({surface:'trajectory',width,...data,external_requests:external.length});
   if(fs.existsSync(path.join(root,'index.html'))){
    await page.goto(pathToFileURL(path.join(root,'index.html')).href);
    const report=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth,
      nodes:document.querySelectorAll('article').length,links:[...document.querySelectorAll('a')].map(x=>x.getAttribute('href'))}));
    if(report.overflow||report.nodes<3||report.nodes>5)throw Error('Report layout invariant: '+JSON.stringify(report));
    for(const link of report.links){
     const [file,fragment]=link.split('#');const target=path.resolve(root,file);
     if(!fs.existsSync(target))throw Error('Missing report link');
     if(fragment&&!fs.readFileSync(target,'utf8').includes('id="'+fragment+'"'))throw Error('Missing report target');
    }
    await page.screenshot({path:path.join(root,'report-'+width+'.png')});
    results.push({surface:'report',width,...report});
   }
   await context.close();
  }
 }finally{await browser.close();}
 const out=path.join(root,'layout-check.json');fs.writeFileSync(out,JSON.stringify({status:'passed',results},null,2)+'\n');fs.chmodSync(out,0o600);
 console.log('PASS offline layout/navigation at 1440px and 390px; screenshots saved locally.');
})().catch(e=>{console.error(e.message);process.exitCode=1;});
