// Drives a running Tumi server (Mock mode) through every screen, saves light
// and dark screenshots, and runs axe-core accessibility checks on each page.
//
//   TUMI_URL=http://127.0.0.1:8765 TUMI_EMAIL=admin@lusakasolar.test TUMI_PASSWORD=... node scripts/screens.mjs
//
// Uses the Microsoft Edge (or Chrome, with BROWSER=chrome) already installed.

import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { chromium } from "playwright-core";

const require = createRequire(import.meta.url);
const BASE = process.env.TUMI_URL ?? "http://127.0.0.1:8765";
const OUT = path.resolve(process.env.OUT ?? "../docs/screenshots");
const EMAIL = process.env.TUMI_EMAIL ?? "admin@lusakasolar.test";
const VIEWER = process.env.TUMI_VIEWER ?? "viewer@lusakasolar.test";
const PASSWORD = process.env.TUMI_PASSWORD;
if (!PASSWORD) throw new Error("Set TUMI_PASSWORD");
const AXE = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
fs.mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch({ channel: process.env.BROWSER === "chrome" ? "chrome" : "msedge", headless: true });
const axeReport = [];

async function newPage(theme = "light", viewport = { width: 1440, height: 900 }) {
  const context = await browser.newContext({ viewport, colorScheme: theme, reducedMotion: "reduce", deviceScaleFactor: 1 });
  const page = await context.newPage();
  page.setDefaultTimeout(20000);
  return { context, page };
}

async function login(page, email = EMAIL) {
  await page.goto(BASE);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { name: "Today", level: 1 }).waitFor();
}

async function settle(page) {
  await page.waitForLoadState("networkidle").catch(() => {});
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(350);
}

async function shoot(page, name, { full = true, axe = true } = {}) {
  await settle(page);
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: full });
  if (axe) {
    await page.addScriptTag({ content: AXE });
    const res = await page.evaluate(async () =>
      // eslint-disable-next-line no-undef
      await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } }));
    axeReport.push({
      screen: name,
      violations: res.violations.map((v) => ({ id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length, targets: v.nodes.slice(0, 3).map((n) => n.target.join(" ")) })),
    });
  }
  console.log("saved", name);
}

async function go(page, route, heading) {
  await page.goto(BASE + route);
  if (heading) await page.getByRole("heading", { name: heading, level: 1 }).first().waitFor();
}

// --- API helpers (share the page's session cookie) ----------------------------
const post = async (page, url, data) => {
  const r = await page.request.post(BASE + "/api" + url, { data });
  if (!r.ok()) throw new Error(`${url} ${r.status()} ${await r.text()}`);
  return r.json();
};
async function simCall(page, phone, lines) {
  const { call } = await post(page, "/simulator/calls", { caller_phone: phone });
  for (const text of lines) await post(page, `/simulator/calls/${call.id}/turns`, { text });
  return call.id;
}

// 1. Sign-in screen
{
  for (const theme of ["light", "dark"]) {
    const { context, page } = await newPage(theme);
    await page.goto(BASE);
    await page.getByRole("heading", { name: "Sign in" }).waitFor();
    await shoot(page, `00-sign-in-${theme}`);
    await context.close();
  }
}

// 2. Empty states before any call exists
{
  const { context, page } = await newPage("light");
  await login(page);
  for (const [route, heading, name] of [
    ["/", "Today", "01-today-empty"], ["/live", "Live calls", "02-live-empty"], ["/calls", "Call history", "03-calls-empty"],
    ["/handovers", "Handover queue", "05-handovers-empty"], ["/promises", "Promises", "06-promises-empty"],
    ["/tickets", "Tickets", "07-tickets-empty"], ["/training", "Data and training", "10-training-empty"],
  ]) {
    await go(page, route, heading);
    await shoot(page, `${name}-light`);
  }
  // loading state: hold the Today request for a moment
  await page.route("**/api/today", async (r) => { await new Promise((res) => setTimeout(res, 2500)); await r.continue(); });
  await page.goto(BASE + "/");
  await page.waitForTimeout(600);
  await page.screenshot({ path: path.join(OUT, "state-loading-light.png") });
  await page.unroute("**/api/today");
  // error state: the call history request fails
  await page.route("**/api/calls?**", (r) => r.abort());
  await go(page, "/calls", "Call history");
  await page.getByRole("alert").first().waitFor();
  await shoot(page, "state-error-light", { axe: false });
  await page.unroute("**/api/calls?**");

  // 3. Fill with real activity through the simulator (Mock data)
  const promiseCall = await simCall(page, "+260966000517", ["Nambala yanga ndi 100517", "Ndilibe ndalama, nizalipila", "K100", "pa Lachitatu", "Eya", "Ayi, zikomo"]);
  await simCall(page, "+260966000517", ["100517. Ndalipira kale pa Airtel koma magetsi yazima", "fault", "Battery siikugwira ntchito usiku, magetsi azima", "Eya", "Ayi zikomo"]);
  await simCall(page, "+260971000234", ["Hello, my account number is 100234", "I need my unlock code", "No thanks, bye"]);
  await simCall(page, "+260977000842", ["100842", "I will pay 60 tomorrow", "yes", "bye"]);
  await post(page, "/simulator/payments", { account_no: "100842", amount: 60, provider: "Airtel Money" });
  await simCall(page, "+260955001106", ["Mu zuhile, 101106", "mmm", "hmm ehh"]);
  const liveCall = await simCall(page, "+260966000517", ["Muli bwanji, nambala yanga ndi 100517", "Kodi balance yanga ndi zingati?"]);
  await page.request.put(BASE + "/api/rules", { data: { promise_window_days: 10, min_part_payment: 50, max_promises_per_call: 1, max_unlocks_per_call: 1, max_payment_checks_per_call: 1, low_confidence_threshold: 0.6 } });
  await post(page, "/conversation/lines/greeting/ny/status", { status: "reviewed" });
  await post(page, "/conversation/lines/anything_else/ny/status", { status: "reviewed" });

  // 4. Every screen, light and dark
  const screens = [
    ["/", "Today", "01-today"], [`/live/${liveCall}`, "Live calls", "02-live-calls"], ["/calls", "Call history", "03-call-history"],
    [`/calls/${promiseCall}`, promiseCall, "04-call-detail"], ["/handovers", "Handover queue", "05-handover-queue"],
    ["/promises", "Promises", "06-promises"], ["/tickets", "Tickets", "07-tickets"], ["/conversation", "Conversation", "08-conversation"],
    ["/rules", "Rules", "09-rules"], ["/training", "Data and training", "10-data-training"], ["/settings?tab=integrations", "Settings", "11-settings-integrations"],
    ["/settings?tab=team", "Settings", "11-settings-team"], ["/settings?tab=data", "Settings", "11-settings-data"], ["/simulator", "Simulator", "12-simulator"],
  ];
  for (const theme of ["light", "dark"]) {
    await page.emulateMedia({ colorScheme: theme });
    for (const [route, heading, name] of screens) {
      await go(page, route, heading);
      if (name === "12-simulator") {
        await page.getByRole("button", { name: "Start call" }).click();
        await page.getByLabel("What the caller says").fill("Nambala yanga ndi 100517");
        await page.getByRole("button", { name: "Say", exact: true }).click();
        await page.getByText("Chanda").first().waitFor();
      }
      await shoot(page, `${name}-${theme}`);
    }
    await go(page, "/conversation", "Conversation");
    await page.getByRole("tab", { name: "Call flow" }).click();
    await page.locator("svg.t-flow").waitFor();
    await shoot(page, `08-conversation-flow-${theme}`);
  }

  // disconnected: the live socket is refused, as when the server is unreachable
  await page.emulateMedia({ colorScheme: "light" });
  await page.routeWebSocket(/\/api\/ws/, (ws) => ws.close());
  await go(page, "/", "Today");
  await page.getByText("Live updates paused").waitFor({ timeout: 30000 });
  await page.screenshot({ path: path.join(OUT, "state-disconnected-light.png") });
  await context.close();
}

// 5. Phone width: drawer navigation and tables
{
  const { context, page } = await newPage("light", { width: 390, height: 844 });
  await login(page);
  await shoot(page, "mobile-today-light", { full: false });
  await page.getByRole("button", { name: "Open navigation" }).click();
  await page.getByRole("dialog", { name: "Navigation" }).waitFor();
  await shoot(page, "mobile-drawer-light", { full: false });
  await page.keyboard.press("Escape");
  await go(page, "/calls", "Call history");
  await shoot(page, "mobile-call-history-light", { full: false });
  await page.emulateMedia({ colorScheme: "dark" });
  await go(page, "/handovers", "Handover queue");
  await shoot(page, "mobile-handovers-dark", { full: false });
  await context.close();
}

// 6. Viewer role: read-only and permission denied
{
  const { context, page } = await newPage("light");
  await login(page, VIEWER);
  await go(page, "/simulator", "Simulator");
  await shoot(page, "state-permission-denied-light");
  await go(page, "/rules", "Rules");
  await shoot(page, "state-read-only-rules-light");
  await context.close();
}

await browser.close();
fs.writeFileSync(path.join(OUT, "axe-report.json"), JSON.stringify(axeReport, null, 2));
const total = axeReport.reduce((n, s) => n + s.violations.length, 0);
console.log(`\naxe: ${axeReport.length} screens checked, ${total} rule violations`);
for (const s of axeReport) for (const v of s.violations) console.log(`  ${s.screen}: [${v.impact}] ${v.id} (${v.nodes}) ${v.help} :: ${v.targets.join(" | ")}`);
