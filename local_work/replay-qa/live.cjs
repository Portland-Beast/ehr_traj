/* Local real-case browser acceptance. Only aggregate pass/fail is printed. */
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const readline = require("node:readline");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");

const root = path.resolve(__dirname, "../..");
const python = path.join(root, ".venv/bin/python");
const serverCode = [
  "import sys",
  "from replay.live import Handler, ThreadingHTTPServer, Store",
  "with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:",
  " server.store = Store(sys.argv[1])",
  " print(server.server_port,flush=True)",
  " server.serve_forever()"
].join("\n");
const children = new Set();
const privateDirs = [];
let stage = "start", browser;
function child(args) {
  const cp = spawn(python, args, {cwd:root, stdio:["pipe","pipe","ignore"]});
  children.add(cp);
  cp.once("exit", () => children.delete(cp));
  return cp;
}
const timeout = (promise, ms) => {
  let timer;
  return Promise.race([promise, new Promise((_, reject) => { timer = setTimeout(() => reject(Error("timeout")), ms); })])
    .finally(() => clearTimeout(timer));
};
async function client(id, db) {
  const cp = child(["-m","ehr_mcp.live_stdio","--run-id",id,"--db",db]);
  const pending = new Map();
  let number = 0;
  const lines = readline.createInterface({input:cp.stdout});
  lines.on("line", line => {
    const message = JSON.parse(line);
    const receive = pending.get(message.id);
    if (receive) { pending.delete(message.id); receive(message); }
  });
  function send(msg) { cp.stdin.write(JSON.stringify({jsonrpc:"2.0",...msg})+"\n"); }
  async function rpc(method, params) {
    const id = ++number;
    const answer = new Promise(resolve => pending.set(id,resolve));
    send({id, method, params});
    const msg = await timeout(answer,30000);
    if (!msg.result) throw Error("MCP protocol error");
    return msg.result;
  }
  await rpc("initialize", {protocolVersion:"2025-03-26",capabilities:{},clientInfo:{name:"local-browser-qa",version:"1"}});
  send({method:"notifications/initialized"});
  return {
    call: (name, args) => rpc("tools/call", {name, arguments:args}),
    close: () => cp.stdin.end(),
  };
}
const until = (page, predicate, arg) => page.waitForFunction(predicate, arg, {timeout:25000});
const numRows = (page, n) => until(page, n => document.querySelectorAll(".journal-row").length === n, n);
function check(ok) { if (!ok) throw Error("check failed"); }
function picture(page, selector) {
  return page.locator(selector).evaluate(canvas => {
    const pixels = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height).data;
    let hash = 2166136261;
    for (const byte of pixels) hash = Math.imul(hash ^ byte, 16777619);
    return hash;
  });
}
async function verifySearches(page, firstRow, answers) {
  const pairs = new Set();
  for (const [n, answer] of answers.entries()) {
    const start = firstRow + 2 * n;
    const rows = page.locator(".journal-row");
    const pair = await rows.nth(start).locator(".call-pair").innerText();
    check(pair.includes("#" + (start + 1)) && !pairs.has(pair));
    pairs.add(pair);
    check(await rows.nth(start + 1).locator(".call-pair").innerText() === pair);
    await rows.nth(start).click();
    const request = await page.evaluate(() => {
      const at = id => document.getElementById(id).textContent;
      const row = document.querySelector(".journal-row[aria-current]");
      const body = document.getElementById("event-data");
      return document.getElementById("event-phase").dataset.phase === "request"
        && [row, document.getElementById("bubble-title"),document.getElementById("event-title")].every(e => e.textContent.includes("DVT"))
        && [row.querySelector(".call-note").textContent, at("bubble-phase"), at("event-summary")].every(note => note.includes("等待"))
        && !(row.textContent + at("scene-bubble") + at("event-data") + at("event-summary")).match(/本次返回|命中|条可见记录|完整返回/)
        && !body.querySelector(".evidence") && body.querySelectorAll("details").length === 1;
    });
    check(request);
    await rows.nth(start).click();
    const requestJSON = page.locator("#event-data details");
    await requestJSON.locator("summary").click();
    check(JSON.parse(await requestJSON.locator("pre").textContent()).query === "DVT");
    await rows.nth(start + 1).click();
    check(await page.locator("#event-phase").getAttribute("data-phase") === "returned");
    check((await page.locator("#event-summary").textContent()).includes(String(answer.records.length) + " 条"));
    const details = page.locator("#event-data details").filter({hasText:"查看完整返回"});
    await details.locator("summary").click();
    const equal = await details.locator("pre").evaluate((pre,expected) => JSON.stringify(JSON.parse(pre.textContent)) === JSON.stringify(expected), answer);
    check(equal);
  }
}
async function openBrowser() {
  return chromium.launch({executablePath:process.env.CHROME_PATH || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", headless:true});
}
async function verifyControls(page, api, base) {
  const catalogue = await (await api.get(base + "/api/cases")).json();
  const selector = page.locator("#case-select");
  const initial = await selector.inputValue();
  const control = page.locator('#condition-select option[value="matched_irrelevant"]');
  const hint = page.locator("#control-hint");
  check(catalogue.cases.length === await selector.locator("option").count());
  for (const item of catalogue.cases) {
    await selector.selectOption(item.id);
    check(typeof item.control_status === "string" && item.control_status.length > 0);
    const available = item.control_status === "matched";
    const disabled = await control.evaluate(option => option.disabled && option.matches(":disabled"));
    const visible = await hint.isVisible();
    if (disabled !== !available || visible !== !available) {
      stage = `control presentation: available=${available} disabled=${disabled} visible=${visible} hintHidden=${await hint.getAttribute("hidden") !== null}`;
      check(false);
    }
    if (!available) check((await hint.textContent()).includes("暂不可用"));
  }
  const unavailable = catalogue.cases.find(item => item.control_status !== "matched");
  if (unavailable) {
    const reply = await api.post(base + "/api/runs", {
      headers:{Origin:base}, data:{case_id:unavailable.id, condition:"matched_irrelevant"}
    });
    check(reply.status() === 409 && (await reply.json()).control_status === unavailable.control_status);
    check((await (await api.get(base + "/api/runs")).json()).runs.length === 0);
  }
  await selector.selectOption(initial);
}
async function verifyOriginalPages(page, api, base, db) {
  await page.goto(base);
  await page.selectOption("#condition-select", "full_history");
  await page.click("#create-run");
  await page.waitForSelector("#connection[open]");
  const id = new URLSearchParams(new URL(page.url()).hash.slice(1)).get("run");
  const mcp = await client(id, db);
  const boundary = await mcp.call("advance_time", {to_boundary:true});
  check(!boundary.isError);
  const history = await mcp.call("search_history", {query:"*", limit:50});
  check(!history.isError);
  const record = history.structuredContent.records.find(item => item.text_length >= 10);
  check(record && record.visit_id !== "current");
  const chunks = [];
  for (const offset of [0, 5]) {
    const reply = await mcp.call("read_record", {evidence_id:record.evidence_id, offset, limit:5});
    const chunk = reply.structuredContent;
    check(!reply.isError && chunk.offset === offset && chunk.total_chars === record.text_length);
    check(chunk.record.evidence_id === record.evidence_id && chunk.record.visit_id === record.visit_id);
    check(chunk.record.text === Array.from(record.text).slice(offset, offset + 5).join(""));
    chunks.push(chunk);
  }
  check(chunks[0].next_offset === chunks[1].offset);
  mcp.close();
  await numRows(page,10);
  const load = async () => (await (await api.get(base + "/api/runs/" + id + "/events")).json()).events;
  const saved = await load();
  const requests = saved.filter(event => event.type === "call_started" && event.tool === "read_record");
  check(requests.length === 2 && requests[0].call_id !== requests[1].call_id);
  for (const [i, request] of requests.entries()) {
    const row = saved.indexOf(request);
    await page.locator(".journal-row").nth(row).click();
    check(await page.locator("#event-phase").getAttribute("data-phase") === "request");
    check((await page.locator("#event-title").textContent()).includes(record.evidence_id));
    check((await page.locator("#event-summary").textContent()).includes("等待"));
    check(await page.locator("#event-data .evidence").count() === 0);
    const payload = page.locator("#event-data details");
    await payload.locator("summary").click();
    check(JSON.parse(await payload.locator("pre").textContent()).offset === chunks[i].offset);
    check(saved[row+1].type === "call_returned" && saved[row+1].call_id === request.call_id);
    await page.locator(".journal-row").nth(row+1).click();
    check(await page.locator("#event-phase").getAttribute("data-phase") === "returned");
    check((await page.locator("#event-summary").textContent()).includes(`${chunks[i].offset + 1}–${chunks[i].offset + 5}`));
    check(await page.locator("#event-data .evidence p").textContent() === chunks[i].record.text);
  }
  await page.reload();
  await numRows(page,saved.length);
  await page.getByRole("button", {name:"查看已读取的上一页"}).click();
  check(await page.locator("#event-data .evidence p").textContent() === chunks[0].record.text);
  await page.getByRole("button", {name:"查看已读取的下一页"}).click();
  check(await page.locator("#event-data .evidence p").textContent() === chunks[1].record.text);
  check(JSON.stringify(saved) === JSON.stringify(await load()));
}
async function verifySavedQwenRuns() {
  stage = "existing local Qwen replay (read only)";
  const base = "http://127.0.0.1:8765";
  browser = await openBrowser();
  const context = await browser.newContext({reducedMotion:"reduce"});
  let unexpected = 0;
  await context.route("**/*", async route => {
    const req = route.request();
    if (new URL(req.url()).origin !== base || !["GET","HEAD"].includes(req.method())) {
      unexpected++; return route.abort();
    }
    return route.continue();
  });
  const runs = (await (await context.request.get(base + "/api/runs")).json()).runs
    .filter(run => /qwen/i.test(run.client_name) && ["completed","interrupted"].includes(run.status));
  check(runs.some(run => run.status === "completed") && runs.some(run => run.status === "interrupted"));
  const page = await context.newPage();
  page.on("pageerror", () => unexpected++);
  let count = 0;
  for (const run of runs) {
    const endpoint = base + "/api/runs/" + run.id + "/events";
    const records = (await (await context.request.get(endpoint)).json()).events;
    await page.goto(base + "/#run=" + run.id);
    await numRows(page,records.length);
    check(await page.locator("#run-state").getAttribute("data-status") === run.status);
    await page.click("#follow");
    await page.click("#replay-run");
    check(await page.locator(".journal-row[aria-current]").getAttribute("data-index") === "0");
    check(await page.locator("#play").getAttribute("aria-pressed") === "true");
    await page.click("#play");
    check(await page.locator("#play").getAttribute("aria-pressed") === "false");
    const after = (await (await context.request.get(endpoint)).json()).events;
    check(JSON.stringify(records) === JSON.stringify(after));
    count += records.length;
  }
  check(unexpected === 0);
  console.log("PASS existing Qwen browser replay (terminal runs / events):", runs.length, count);
}
async function runQA() {
  const privateDir = await fs.mkdtemp(path.join(os.tmpdir(), "pixel-live-ui-"));
  privateDirs.push(privateDir);
  const db = path.join(privateDir, "test.sqlite3");
  const server = child(["-u","-c",serverCode,db]);
  const portLine = readline.createInterface({input:server.stdout});
  const port = await timeout(new Promise(resolve => portLine.once("line",resolve)),20000);
  check(/^\d+$/.test(port));
  const base = "http://127.0.0.1:" + port;
  browser = await openBrowser();
  const context = await browser.newContext({viewport:{width:1360,height:920},reducedMotion:"reduce"});
  await context.addInitScript(() => {
    const Native = window.EventSource;
    window.EventSource = class extends Native {
      constructor(...args) {
        super(...args);
        // Cut only the browser's subscription. The real MCP client and journal continue.
        window.cutQAStream = () => { this.close(); this.dispatchEvent(new Event("error")); };
      }
    };
  });
  const page = await context.newPage();
  let errors = 0, other = 0, legacy = 0, writes = 0;
  await context.route(/^https?:\/\//, route => {
    if (new URL(route.request().url()).origin === base) return route.continue();
    other++;
    return route.abort();
  });
  page.on("pageerror", () => errors++);
  page.on("request", request => {
    const url = new URL(request.url());
    if (["http:","https:"].includes(url.protocol) && url.origin !== base) other++;
    if (url.origin === base && !["GET","HEAD"].includes(request.method())) writes++;
    if (url.pathname.endsWith("demo-events.js")) legacy++;
  });
  stage = "file launch instructions";
  await page.goto(pathToFileURL(path.join(root,"replay/index.html")).href);
  check(await page.locator("#startup").isVisible());
  check(!(await page.locator("#lobby").isVisible()));
  stage = "real catalogue, empty ward and local Skill";
  await page.goto(base);
  await page.waitForSelector("#lobby");
  check(await page.locator("#case-select option").count() > 0 && !await page.locator("#create-run").isDisabled());
  stage = "per-case control availability in UI and HTTP";
  await verifyControls(page, context.request, base);
  stage = "new local room and Skill download";
  const skill = await context.request.get(base + "/api/skill.zip");
  check(skill.ok() && (await skill.body()).subarray(0, 2).toString() === "PK");
  const roomHash = () => picture(page, "#room");
  const emptyWard = await roomHash();
  await page.selectOption("#condition-select","current_only");
  await page.click("#create-run");
  await page.waitForSelector("#connection[open]");
  check(await roomHash() === emptyWard);
  const runID = new URLSearchParams(new URL(page.url()).hash.slice(1)).get("run");
  const one = await client(runID, db);
  stage = "MCP initialization and request/return animation";
  await numRows(page,1);
  check((await page.locator("#event-title").textContent()).includes("待命") && await roomHash() !== emptyWard);
  check(!await page.locator("#scene-bubble").isVisible() && !await page.locator("#closeup-box").isVisible());
  check(await page.locator("#ward").getAttribute("data-activity") === "");
  check(!await page.locator("#replay-run").isVisible());
  // MCP stays connected without calling a tool while more than one live frame elapses.
  await new Promise(resolve => setTimeout(resolve, 1600));
  const idleLog = (await (await context.request.get(base + "/api/runs/" + runID + "/events")).json()).events;
  check(idleLog.length === 1 && idleLog[0].type === "connected" && await page.locator(".journal-row").count() === 1);
  const first = await one.call("read_current",{limit:1});
  check(!first.isError && Array.isArray(first.structuredContent?.records));
  await numRows(page,3);
  await until(page, () => document.querySelector("#event-phase").dataset.phase === "request");
  check(await page.locator("#closeup-box").isVisible());
  check(!(await page.locator("#event-data").textContent()).includes("完整返回"));
  const requestShot = await picture(page, "#closeup");
  await until(page, () => document.querySelector("#event-phase").dataset.phase === "returned");
  check(requestShot !== await picture(page, "#closeup"));
  check(await page.locator("#closeup-box").isVisible());
  stage = "rapid repeated calls, failed calls and SSE reconnection";
  await page.evaluate(() => window.cutQAStream());
  check(await page.locator("#notice").isVisible());
  await context.setOffline(true);
  const again = await one.call("read_current",{limit:1});
  const fail = await one.call("search_history",{visit_id:"H01",query:"*"});
  check(!again.isError && fail.isError);
  const repeated = [];
  for (let i = 0; i < 3; i++) {
    const reply = await one.call("search_history",{query:"DVT"});
    check(!reply.isError && Array.isArray(reply.structuredContent?.records));
    repeated.push(reply.structuredContent);
  }
  await context.setOffline(false);
  await numRows(page,13);
  await until(page, () => document.querySelector("#notice").hidden);
  await page.locator(".journal-row").nth(6).click();
  check((await page.locator("#event-phase").getAttribute("data-phase")) === "failed");
  check((await page.locator("#event-summary").textContent()).includes("不可见"));
  check((await page.locator("#event-data").textContent()).includes("visit_not_visible"));
  await page.locator(".journal-row").nth(3).click();
  check((await page.locator("#event-phase").getAttribute("data-phase")) === "request");
  const rows = await page.locator(".journal-row strong").allTextContents();
  check(rows[1] === rows[3] && rows[2] === rows[4]);
  stage = "three distinct DVT calls with separate requests and genuine returns";
  await verifySearches(page, 7, repeated);
  await page.locator(".journal-row").nth(3).click();
  stage = "success, durable replay, mobile and transport";
  const tick = await one.call("advance_time",{to_boundary:true});
  const receipt = await one.call("submit_answer",{choice:"abstain",reason:"Local browser acceptance run."});
  check(!tick.isError && receipt.structuredContent?.received === true);
  one.close();
  const completedCount = 18;
  await numRows(page,completedCount);
  check((await page.locator(".journal-row[aria-current]").getAttribute("data-index")) === "3");
  await page.click("#follow");
  check((await page.locator("#event-title").textContent()).includes("完成"));
  await page.locator("#scrubber").evaluate(range => {range.value="6";range.dispatchEvent(new Event("input"));});
  await page.reload();
  await numRows(page,completedCount);
  check((await page.locator(".journal-row[aria-current]").getAttribute("data-index")) === "6");
  await page.setViewportSize({width:375,height:800});
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.click("#next"); await page.click("#prev"); await page.click("#play");
  await until(page, () => document.getElementById("counter").textContent.startsWith("8 /"));
  await page.click("#play");
  check((await page.locator("#play").getAttribute("aria-pressed")) === "false");
  await page.locator(".journal-row").nth(14).click();
  check((await page.locator("#event-summary").textContent()).includes("观察窗末"));
  stage = "one-click replay, pause and resume without running the MCP again";
  const saved = async () => (await (await context.request.get(base + "/api/runs/" + runID + "/events")).json()).events;
  const originalEvents = await saved();
  const originalWrites = writes;
  check(await page.locator("#replay-run").isVisible());
  for (const from of [0, 7, completedCount - 1]) {
    await page.locator(".journal-row").nth(from).click();
    await page.click("#replay-run");
    check(await page.locator(".journal-row[aria-current]").getAttribute("data-index") === "0");
    check(await page.locator("#play").getAttribute("aria-pressed") === "true");
    await page.click("#play");
    check(await page.locator("#play").getAttribute("aria-pressed") === "false");
  }
  await page.clock.install();
  await page.click("#replay-run");
  await page.clock.runFor(2200);
  check(await page.locator(".journal-row[aria-current]").getAttribute("data-index") === "1");
  await page.click("#play");
  await page.clock.runFor(4000);
  check(await page.locator(".journal-row[aria-current]").getAttribute("data-index") === "1");
  await page.click("#play");
  await page.clock.runFor(2200);
  check(await page.locator(".journal-row[aria-current]").getAttribute("data-index") === "2");
  await page.clock.runFor(completedCount * 2200);
  check(await page.locator(".journal-row[aria-current]").getAttribute("data-index") === String(completedCount - 1));
  check(await page.locator("#play").getAttribute("aria-pressed") === "false");
  check(writes === originalWrites && JSON.stringify(await saved()) === JSON.stringify(originalEvents));
  stage = "interruption and switching saved rooms";
  await page.click("#create-run");
  await page.waitForSelector("#connection[open]");
  const interruptedID = new URLSearchParams(new URL(page.url()).hash.slice(1)).get("run");
  const two = await client(interruptedID,db);
  await numRows(page,1); two.close();
  await numRows(page,2); await page.click("#follow");
  check((await page.locator("#event-title").textContent()).includes("断开"));
  check((await page.locator("#run-state").getAttribute("data-status")) === "interrupted");
  check(await page.locator("#replay-run").isVisible());
  await page.selectOption("#run-select",runID); await numRows(page,completedCount);
  check((await page.locator("#run-state").getAttribute("data-status")) === "completed");
  await page.goto(base + "/replay/index.html#run=" + runID);
  await numRows(page,completedCount);
  const fresh = await browser.newContext();
  const reopened = await fresh.newPage();
  await reopened.goto(base + "/#run=" + runID);
  await numRows(reopened,completedCount);
  check((await reopened.locator(".journal-row[aria-current]").getAttribute("data-index")) === "0");
  await fresh.close();
  stage = "secondary static records";
  await page.locator("footer a").click();
  check(new URL(page.url()).pathname.endsWith("/records.html"));
  await page.waitForSelector("#case-context");
  stage = "real historical original, paired requests, character pagination and reopened replay";
  const historyTab = await context.newPage();
  historyTab.on("pageerror", () => errors++);
  await verifyOriginalPages(historyTab, context.request, base, db);
  await historyTab.close();
  assert.equal(errors + other + legacy, 0);
}
const savedOnly = process.argv.includes("--saved-qwen");
(savedOnly ? verifySavedQwenRuns() : runQA()).then(() => {
  if (!savedOnly) console.log("PASS real-source browser workflow, control availability with HTTP enforcement, paged historical originals and archived replay, repeated searches, interruption and mobile layout");
}).catch(error => {
  const frames = (error.stack || "").split("\n").map(line => line.match(/live\.cjs:\d+:\d+/)?.[0]).filter(Boolean);
  console.error("FAIL stage: " + stage + " (" + frames.slice(0, 3).join(", ") + ")"); process.exitCode = 1;
}).finally(async () => {
  if (browser) await browser.close();
  for (const cp of children) cp.kill();
  for (const dir of privateDirs) await fs.rm(dir,{recursive:true,force:true});
});
