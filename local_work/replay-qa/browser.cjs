const assert=require("node:assert/strict");
const path=require("node:path");
const {pathToFileURL}=require("node:url");
const {chromium}=require("playwright");
(async()=>{
  const root=path.resolve(__dirname,"../..");
  const browser=await chromium.launch({headless:true,channel:"chrome",executablePath:process.env.CHROME_EXECUTABLE_PATH});
  try {
    const page=await browser.newPage({viewport:{width:1280,height:900}});
    const errors=[],network=[];
    page.on("pageerror",e=>errors.push(e.message));page.on("request",r=>{if(/^https?:/.test(r.url()))network.push(r.url());});
    await page.goto(pathToFileURL(path.join(root,"replay/index.html")).href);
    await page.waitForSelector(".step");
    const timeline=page.locator(".step");
    assert.equal(await timeline.count(),10);
    for(const c of ["sim-01","sim-02"]){
      await page.selectOption("#case",c);
      for(const condition of ["full_history","current_only","matched_irrelevant"]){
        await page.selectOption("#condition",condition);assert.equal(await page.locator("#counter").innerText(),"1 / 10");
        await timeline.nth(4).click();
        const all=await page.locator("#result").innerText();
        if(condition==="current_only")assert.match(all,/没有可返回/);
        if(condition==="matched_irrelevant")assert.match(all,/验光|听力/);
        await timeline.nth(5).click();
        assert.equal(await page.locator("#result .record").count(),condition==="full_history"?1:0);
        if(c==="sim-02"&&condition==="full_history"){
          await page.waitForTimeout(500);await page.screenshot({path:path.join(__dirname,"desktop.png"),fullPage:true});
        }
        await timeline.nth(7).click();assert.equal(await page.locator("#status").innerText(),"已拒绝");
        await timeline.nth(9).click();const choice=await page.locator("#result").innerText();
        assert.ok(choice.includes(c==="sim-01"?"先查 D-dimer":condition==="full_history"?"直接做 CTPA":"弃答"));
      }
    }
    await page.click("#restart");await page.waitForFunction(()=>document.querySelector("#counter").textContent==="2 / 10");
    await page.click("#play");assert.equal(await page.locator("#play").innerText(),"播放");
    await page.click("#next");await page.click("#prev");assert.equal(await page.locator("#counter").innerText(),"2 / 10");
    await page.locator("#scrubber").fill("8");assert.equal(await page.locator("#status").innerText(),"已拒绝");
    await page.setViewportSize({width:390,height:844});await page.selectOption("#condition","full_history");await timeline.nth(5).click();
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth),false);
    await page.waitForTimeout(500);await page.screenshot({path:path.join(__dirname,"mobile.png"),fullPage:true});
    assert.deepEqual(errors,[]);assert.deepEqual(network,[]);
    console.log("Six scenarios, six final choices, live controls, denied events, desktop/mobile, zero page errors and zero external requests.");
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
