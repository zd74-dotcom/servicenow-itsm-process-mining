/* Run from the repository root with playwright-core and a local Chromium/Chrome. */
const {chromium} = require("playwright-core");
const assert = require("node:assert/strict");
const {pathToFileURL} = require("node:url");
const path = require("node:path");
const fs = require("node:fs");
const print = console.log;

async function checkResearch(page, width) {
  const report = JSON.parse(fs.readFileSync("research/results.json","utf8"));
  await page.locator('a[href="research.html"]').first().click();
  await page.waitForURL(/\/research\.html$/);
  assert.deepEqual(JSON.parse(await page.locator("#data").textContent()),report);
  assert.equal(await page.locator("#intro").textContent(),report.headline);
  assert.equal(await page.locator("#decision").textContent(),report.decision);
  assert((await page.locator("#snapshot").getAttribute("href")).endsWith(report.evidence.snapshot));
  async function verifyLayout() {
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth-window.innerWidth);
    assert(overflow<=1,"Research overflow at " +width+ "px");
    assert(!/NaN|Infinity|undefined|@@DATA@@/.test(await page.locator("body").innerText()));
  }
  await verifyLayout();
  if (process.env.STUDY_CAPTURE && [1440,390].includes(width)) {
    await page.screenshot({path:process.env.STUDY_CAPTURE+width+".png",fullPage:true});
  }
  const answer = page.locator("#answer");
  assert.equal(await page.locator(".bar").count(),3);
  for (const clock of ["display","created"]) {
    await page.selectOption("#clock",clock);
    const windows = report.windows[clock];
    for (const cap of [10,20,25,50,100]) {
      await page.selectOption("#cap",String(cap));
      const row = windows.all.find((item,i) => Math.max(...["all","earlier","later"]
        .map(k=>windows[k][i].rate))<=cap);
      assert.equal(await answer.innerText(),row ? row.minutes+" minutes" : "None fit");
      const check=report.influence[clock][String(cap)];
      const note=await page.locator("#stability").innerText();
      assert(note.includes(check.trials ? check.same_choice+" of "+check.trials : "Too few"));
      await verifyLayout();
    }
  }
  await verifyLayout();
  await page.locator('nav a[href="index.html"]').click();
  await page.waitForURL(/\/index\.html$/);
}

async function checkControls(page) {
  const data = JSON.parse(fs.readFileSync("reports/executive_summary.json","utf8"));
  assert.equal(await page.locator(".journey li").count(),data.triage.timeline.length);
  for (const key of ["escalated","at_intake","crossings"]) {
    await page.selectOption("#timing",key);
    const observed = (await page.locator(".replay b").allTextContents()).map(Number);
    assert.deepEqual(observed,data.triage.urgent.cases.map(row=>row[key]));
  }
  await page.click("#tab-btn-swimlane");
  assert.equal(await page.locator("#workflow-change rect").count(),13);
  const box = await page.locator("#workflow-change svg").boundingBox();
  assert.ok(box && box.width >= 850 && box.height > 300);
  await page.locator(".sw-node").first().focus();
  await page.keyboard.press("Enter");
  assert.ok(await page.locator("#tooltip").isVisible());
  await page.keyboard.press("Escape");
  assert.ok(!await page.locator("#tooltip").isVisible());
  await page.click("#tab-btn-nva");
  const traces = await page.$eval("#chart-pce-prio", p=>p.data.map(d=>d.y));
  assert.equal(traces.length,7);
  for (let j=0;j<traces[0].length;j++)
    assert.ok(Math.abs(traces.reduce((sum,d)=>sum+d[j],0)-100)<0.05);
  await page.click("#tab-btn-sim");
  const scenarios = data.redesign_highlights.all_scenarios;
  assert.equal(await page.locator(".preset-btn").count(),scenarios.length);
  for (const sc of scenarios) {
    const button = page.locator('[data-key="'+sc.key+'"]');
    await button.click();
    assert.equal(await button.getAttribute("aria-pressed"),"true");
    assert.equal(await page.textContent("#sim-pct-red"),sc.pct_mean_reduction.toFixed(2)+"%");
    assert.equal(parseFloat((await page.textContent("#sim-hrs-saved")).replaceAll(",","")),sc.total_hrs_saved);
  }
  await page.locator("#sl-user").press("End");
  assert.equal(await page.textContent("#lbl-user"),"75%");
  assert.equal(await page.locator('.preset-btn[aria-pressed="true"]').count(),0);
  assert.ok(parseFloat(await page.textContent("#sim-pct-red"))>data.redesign_highlights.optimistic.pct_mean_reduction);
  await page.click("#tab-btn-kpis");
  await page.selectOption("#prio-filter",{index:1});
  assert.equal(await page.locator("#tbl-priority tbody tr").count(),1);
  await page.selectOption("#prio-filter","ALL");
  assert.equal(await page.locator("#tbl-priority tbody tr").count(),data.priority_kpis.length);
  assert.equal(await page.locator(".error-note").count(),0);
  assert.ok(!/NaN|undefined|Infinity/.test(await page.locator(".container").textContent()));
}

(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_PATH || "/usr/bin/google-chrome", headless:true,
    args:["--disable-background-networking","--disable-sync","--no-first-run"]
  });
  try {
    const failures = [];
    for (const width of [1440, 768, 390, 320]) {
      const page = await browser.newPage({viewport:{width, height:940}, offline:true});
      page.setDefaultTimeout(6000);
      page.on("pageerror", e => failures.push(String(e)));
      page.on("requestfailed", r => failures.push("Missing " + r.url().split("/").pop()));
      page.on("console", m => { if(m.type() === "error") failures.push(m.text().slice(0,240)); });
      await page.goto(pathToFileURL(path.resolve("dashboard/index.html")).href);
      await page.waitForTimeout(350);
      if(process.env.CAPTURE && width === 1440) {
        fs.mkdirSync("reports/figures", {recursive:true});
        await page.screenshot({path:"reports/figures/dashboard.png",animations:"disabled"});
      }
      if(process.env.MOBILE && width === 390) await page.screenshot({path:process.env.MOBILE});
      const tabs = page.locator(".tab-btn");
      const count = await tabs.count();
      assert.equal(count, 5);
      for (let i=0; i<count; i++) {
        await tabs.nth(i).click();
        await page.waitForTimeout(130);
        const stats = await page.evaluate(() => {
          const panel = document.querySelector(".tab-panel.active");
          const plots = Array.from(panel.querySelectorAll(".js-plotly-plot"));
          return {panel:panel.id, plots:plots.length, empty:plots.filter(p=>!p.data?.length || !p.querySelector("svg") || p.offsetWidth===0).length,
            overflow:Math.max(document.documentElement.scrollWidth,document.body.scrollWidth)-window.innerWidth};
        });
        if (stats.plots < [0,1,4,2,3][i] || stats.empty || stats.overflow > 1) failures.push([width,stats]);
      }
      await tabs.first().focus();
      await page.keyboard.press("ArrowRight");
      assert.equal(await tabs.nth(1).getAttribute("aria-selected"),"true");
      await page.keyboard.press("Home");
      assert.equal(await tabs.first().getAttribute("aria-selected"),"true");
      await checkControls(page);
      await checkResearch(page, width);
      print(width, "px", count, "views checked");
      await page.close();
    }
    assert.deepEqual(failures,[]);
  } finally {
    await browser.close();
  }
})().catch(e => {console.error(e); process.exitCode=1;});
