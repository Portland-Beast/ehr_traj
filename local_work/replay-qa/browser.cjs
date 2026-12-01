/* Run locally with Playwright and Chrome. Patient-level text and images never leave the browser QA process. */
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");

const project = path.resolve(__dirname, "../..");
const localURL = folder => pathToFileURL(path.join(folder, "replay/records.html")).href;
let check = "initialization";

class CheckFailed extends Error {}
function requireCheck(passed, message) {
  if (!passed) throw new CheckFailed(message);
}
function sameList(a, b) {
  return a.length === b.length && a.every((item, i) => item === b[i]);
}
async function preparePage(browser, allowedRoot) {
  const context = await browser.newContext({offline: true, reducedMotion: "reduce", viewport: {width: 1440, height: 980}});
  const page = await context.newPage();
  let external = 0, scriptErrors = 0, legacy = 0;
  const allowed = pathToFileURL(allowedRoot + path.sep).href;
  page.on("request", request => {
    const url = request.url();
    if (url.startsWith("file:") && !url.startsWith(allowed)) external++;
    if (!/^(file:|data:|about:|blob:)/.test(url)) external++;
    if (/\/demo-events\.js(?:$|\?)/.test(url)) legacy++;
  });
  page.on("pageerror", () => scriptErrors++);
  return {page, context, verify() {
    requireCheck(external === 0 && scriptErrors === 0 && legacy === 0, "unexpected external request, script error or synthetic fallback");
  }};
}
async function ids(page) {
  return page.locator("#case option").evaluateAll(options => options.map(o => o.value));
}
async function checkStep(page, index) {
  // Match data to visible field values inside the tab. The Node process receives only flags and counts.
  const result = await page.evaluate(index => {
    const byId = id => document.getElementById(id);
    const card = window.EHR_REAL_REPLAYS.cases.find(item => item.id === byId("case").value);
    const e = card.events[index];
    const label = element => (element?.textContent ?? "").trim();
    const displayed = [...byId("result").querySelectorAll(".record")].map(label);
    const sourceMatches = displayed.length === e.sources.length && e.sources.every(s =>
      displayed.some(r => r.includes(s.id) && r.includes(s.text)));
    const selection = [...document.querySelectorAll("#timeline .step")].findIndex(b => b.getAttribute("aria-current") === "step");
    const excerpt = byId("excerpt");
    const quote = label(byId("excerpt-text"));
    const quotedID = label(byId("excerpt-ref"));
    const visible = excerpt && !excerpt.hidden && !!excerpt.getClientRects().length;
    const excerptMatches = visible ? e.sources.some(s => quotedID.includes(s.id) && quote === s.text) : quote === "" && quotedID === "";
    const panel = byId("scene");
    const location = document.querySelector('.station-strip [aria-current="location"]');
    const current = label(byId("clock"));
    const dateStamp = /\b(?:19|20|21|22)\d\d[-/]\d{2}[-/]\d{2}\b/;
    const shown = [current, label(byId("finding")), label(byId("result")), quote].join(" ");
    if (e.medium && e.recordStage) {
      // Compare the unlabelled canvases in memory. Never export their pixels or signatures.
      const forms = window.__qaForms ??= new Map();
      const signature = id => {
        const c = byId(id);
        const pixels = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
        let hash = 2166136261;
        for (const byte of pixels) hash = Math.imul(hash ^ byte, 16777619);
        return hash;
      };
      forms.set(e.medium + "/" + e.recordStage, [signature("room"), signature("closeup")]);
    }
    const visualDrawn = ["room", "closeup"].every(id => {
      const c = byId(id), src = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
      let colors = new Set();
      for (let n = 0; n < src.length; n += 64) {
        if (src[n+3]) colors.add((src[n] << 16) + (src[n+1] << 8) + src[n+2]);
      }
      return colors.size >= 5;
    });
    return {
      selected: selection === index && label(byId("counter")) === (index + 1) + " / " + card.events.length,
      copy: label(byId("action")) === e.title && label(byId("finding")) === e.finding && label(byId("intent")) === e.intent,
      sourceMatches, excerptMatches, visualDrawn,
      temporal: current === (e.time || (e.kind === "review" ? "回顾性复核" : "记录时间未知"))
        && !/UTC/.test(current) && !dateStamp.test(shown) && label(byId("event-time-kind")) === e.timeLabel,
      provenance: label(byId("status")) === (e.kind === "review" ? "回顾性复核" : "源表记录"),
      station: panel.dataset.activity === e.activity && location?.dataset.station === e.station && label(byId("place")).length > 0,
      kind: e.kind, sources: e.sources.length,
    };
  }, index);
  for (const key of ["selected","copy","sourceMatches","excerptMatches","temporal","station","provenance","visualDrawn"]) {
    requireCheck(result[key], "event binding failed: " + key);
  }
  return result;
}

async function auditLocal(browser) {
  const session = await preparePage(browser, project);
  try {
    const {page} = session;
    await page.goto(localURL(project));
    await page.locator("#timeline .step").first().waitFor();
    const inventory = await page.evaluate(() => {
      const p = window.EHR_REAL_REPLAYS;
      return {
        version: p.version, ids: p.cases.map(c => c.id),
        eventCounts: p.cases.map(c => c.events.length),
        pathways: p.cases.map(c => c.pathway), dispositions: p.cases.map(c => c.disposition),
        safe: !window.EHR_DEMOS && !document.querySelector('script[src*="demo-events"]'),
      };
    });
    const all = await ids(page);
    requireCheck(inventory.version === 1 && inventory.safe, "incorrect data release");
    requireCheck(all.length === 18 && new Set(all).size === 18 && sameList(all, inventory.ids), "incorrect real encounter menu");
    const buckets = [...new Set(inventory.pathways)];
    requireCheck(sameList(buckets.map(name => inventory.pathways.filter(p => p === name).length).sort((a,b)=>a-b), [2,8,8]), "screening strata");
    const filters = await page.locator("#pathway option").evaluateAll(options => options.map(o => o.value));
    requireCheck(filters.length === 4, "pathway controls");
    const subsets = [];
    for (const value of filters.slice(1)) {
      await page.selectOption("#pathway", value);
      const options = await ids(page), types = new Set(options.map(id => inventory.pathways[all.indexOf(id)]));
      requireCheck(types.size === 1 && all.includes(await page.locator("#case").inputValue()), "pathway isolation");
      subsets.push(...options);
    }
    requireCheck(sameList([...subsets].sort(), [...all].sort()), "pathway cover");
    await page.selectOption("#pathway", filters[0]);
    let records=0, reviews=0, sources=0;
    for (const [n, id] of all.entries()) {
      check = "event navigation and source fidelity";
      await page.selectOption("#case", id);
      const steps=page.locator("#timeline .step"), count=await steps.count();
      requireCheck(count === inventory.eventCounts[n] && count >= 2, "missing encounter events");
      for(let i=0;i<count;i++) {
        await steps.nth(i).click();
        const event=await checkStep(page,i);
        if(event.kind==="record") records++;
        else if(event.kind==="review") reviews++;
        else throw new Error("unknown event kind");
        sources+=event.sources;
      }
      requireCheck(await page.locator("#next").isDisabled(), "last step must stop forward navigation");
    }
    const distinct = await page.evaluate(() => {
      const shots = ["lab/observation","lab/report","imaging/observation","imaging/report"].map(key => window.__qaForms?.get(key));
      return shots.every(Boolean) && [0,1].every(index => new Set(shots.map(shot => shot[index])).size === shots.length);
    });
    requireCheck(distinct, "the four imaging/lab forms need four distinct room and closeup drawings");
    check = "transport and mobile layout";
    await page.selectOption("#case", all[0]);
    requireCheck(await page.locator("#prev").isDisabled(), "first step back navigation");
    await page.locator("#next").click(); await checkStep(page,1);
    await page.locator("#prev").click(); await checkStep(page,0);
    await page.locator("#scrubber").fill("2"); await checkStep(page,1);
    await page.click("#restart");
    await page.waitForFunction(() => document.getElementById("counter").textContent.startsWith("2 / "));
    await page.click("#play");
    requireCheck(await page.locator("#play").getAttribute("aria-pressed") === "false", "pause");
    for(const w of [320,390,768,1440]) {
      await page.setViewportSize({width:w,height:900});
      for (let i=0; i<inventory.eventCounts[0]; i++) {
        await page.locator("#timeline .step").nth(i).click();
        const bounds=await page.evaluate(() => {
          const bubble=document.querySelector(".speech").getBoundingClientRect();
          const box=document.querySelector(".scene-viewport").getBoundingClientRect();
          return {page: document.documentElement.scrollWidth<=window.innerWidth, left: bubble.left>=box.left-1, right: bubble.right<=box.right+1};
        });
        for (const side of ["page","left","right"]) requireCheck(bounds[side], "layout at " + w + "px: " + side);
      }
    }
    session.verify();
    return {encounters:all.length, records,reviews,sources};
  } finally { await session.context.close(); }
}

async function missingBundle(browser) {
  check = "clean copy without private data";
  const clean=await fs.mkdtemp(path.join(os.tmpdir(),"ehr-real-replay-qa-"));
  try {
    // Copy only the project viewer. This test never copies any patient records.
    const target=path.join(clean,"replay"); await fs.mkdir(target);
    for(const name of await fs.readdir(path.join(project,"replay"))) {
      if (/\.(?:js|html|css)$/.test(name)) await fs.copyFile(path.join(project,"replay",name),path.join(target,name));
    }
    for (const invalid of [false,true]) {
      if (invalid) {
        const bundle = path.join(clean,"local_work","real-replay");
        await fs.mkdir(bundle,{recursive:true});
        await fs.writeFile(path.join(bundle,"cases.js"),"window.EHR_REAL_REPLAYS={version:77,cases:[]};");
      }
      const session=await preparePage(browser,clean);
      try {
        await session.page.goto(localURL(clean));
        await session.page.locator("#data-help").waitFor({state:"visible"});
        const title=await session.page.locator("#data-title").innerText();
        requireCheck(invalid ? title.includes("格式") : title.includes("尚未加载"), "wrong private bundle failure state");
        requireCheck(await session.page.locator("#timeline .step").count()===0, "unavailable bundle exposed example steps");
        requireCheck(await session.page.evaluate(() => !window.EHR_DEMOS
          && !document.querySelector('script[src*="demo-events"]')
          && document.getElementById("data-state").textContent.includes("build_real")), "local restore instructions");
        session.verify();
      } finally {await session.context.close();}
    }
    // All resources on this stand-in host are fulfilled locally, from the viewer-only copy.
    const hosted=await browser.newContext({offline:true});
    try {
      let dataRequests=0, denied=0;
      await hosted.route("**/*",async route => {
        const url=new URL(route.request().url());
        if (url.pathname.includes("local_work")) dataRequests++;
        if (url.host!=="viewer.invalid" || !/^\/replay\/[\w.-]+\.(?:js|html|css)$/.test(url.pathname)) {
          denied++;
          await route.abort();
        } else {
          await route.fulfill({path:path.join(target,path.basename(url.pathname))});
        }
      });
      const page=await hosted.newPage();
      await page.goto("https://viewer.invalid/replay/records.html");
      await page.getByRole("heading",{name:"请在获授权的本机打开回放"}).waitFor();
      requireCheck(dataRequests===0 && denied===0 && await page.locator("#timeline .step").count()===0,
        "hosted viewer attempted to load local patient data");
    } finally {await hosted.close();}
  } finally {await fs.rm(clean,{recursive:true,force:true});}
}

(async()=>{
  const browser=await chromium.launch({headless:true,channel:"chrome",executablePath:process.env.CHROME_EXECUTABLE_PATH});
  try {
    await missingBundle(browser);
    check="local release and pathway controls";
    const result=await auditLocal(browser);
    console.log("Real replay audit passed (aggregate only):", JSON.stringify(result));
  } finally {await browser.close();}
})().catch(error=>{
  // Playwright errors or data assertions could include a local record in their message.
  console.error("Replay QA failed in",check,"("+error.name+").");
  if(error instanceof CheckFailed) console.error(error.message);
  process.exitCode=1;
});
