// Review pass for the sign-in page, sidebar and Data and training at laptop and
// desktop sizes, in light and dark, with layout measurements and axe checks.
//
//   TUMI_URL=http://127.0.0.1:8765 TUMI_EMAIL=admin@lusakasolar.test TUMI_PASSWORD=... node scripts/review.mjs

import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { chromium } from "playwright-core";

const require = createRequire(import.meta.url);
const BASE = process.env.TUMI_URL ?? "http://127.0.0.1:8765";
const OUT = path.resolve(process.env.OUT ?? "../docs/screenshots/review");
const EMAIL = process.env.TUMI_EMAIL ?? "admin@lusakasolar.test";
const PASSWORD = process.env.TUMI_PASSWORD;
if (!PASSWORD) throw new Error("Set TUMI_PASSWORD");
const AXE = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
fs.mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch({ channel: process.env.BROWSER === "edge" ? "msedge" : "chrome", headless: true });
const SIZES = [{ width: 1366, height: 768 }, { width: 1920, height: 1080 }];
const report = { checks: [], axe: [] };
const check = (name, ok, detail) => { report.checks.push({ name, ok, detail }); console.log(`${ok ? "PASS" : "FAIL"}  ${name}  ${detail ?? ""}`); };

async function axe(page, screen) {
  await page.addScriptTag({ content: AXE });
  const res = await page.evaluate(async () => await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } }));
  report.axe.push({ screen, violations: res.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, targets: v.nodes.slice(0, 3).map((n) => n.target.join(" ")) })) });
}

async function settle(page) {
  await page.waitForLoadState("networkidle").catch(() => {});
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);
}

async function context(theme, viewport) {
  const ctx = await browser.newContext({ viewport, colorScheme: theme, reducedMotion: "reduce" });
  return { ctx, page: await ctx.newPage() };
}

async function signIn(page) {
  await page.goto(BASE);
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { name: "Today", level: 1 }).waitFor();
}

async function sidebarMetrics(page) {
  return page.evaluate(() => {
    const s = document.querySelector(".t-app > .t-sidebar");
    const cs = getComputedStyle(s);
    return { scrollHeight: s.scrollHeight, clientHeight: s.clientHeight, scrollbarWidth: s.offsetWidth - s.clientWidth - parseFloat(cs.borderRightWidth),
      overflowY: cs.overflowY, strip: document.querySelector(".t-strip--mock")?.getBoundingClientRect().height };
  });
}

for (const theme of ["light", "dark"]) {
  for (const vp of SIZES) {
    const tag = `${vp.width}x${vp.height}-${theme}`;
    const { ctx, page } = await context(theme, vp);

    // Sign-in
    await page.goto(BASE);
    await page.getByRole("heading", { name: "Sign in" }).waitFor();
    await settle(page);
    const art = await page.evaluate(() => {
      const panel = document.querySelector(".t-login-art").getBoundingClientRect();
      const svg = document.querySelector(".t-login-art__svg").getBoundingClientRect();
      const text = document.querySelector(".t-login-art__text").getBoundingClientRect();
      return { panel: [panel.top, panel.bottom], svg: [svg.top, svg.bottom], textBottom: text.bottom, vh: innerHeight };
    });
    check(`sign-in illustration inside its panel (${tag})`, art.svg[0] >= art.panel[0] + 16 && art.svg[1] <= art.panel[1] - 16,
      `svg ${art.svg.map(Math.round)} panel ${art.panel.map(Math.round)}`);
    check(`sign-in headline fully visible (${tag})`, art.textBottom <= art.vh, `text bottom ${Math.round(art.textBottom)} / ${art.vh}`);
    await page.screenshot({ path: path.join(OUT, `sign-in-${tag}.png`) });
    await axe(page, `sign-in-${tag}`);

    // Sidebar (on Today)
    await signIn(page);
    await settle(page);
    const m = await sidebarMetrics(page);
    check(`sidebar fits without scrolling (${tag})`, m.scrollHeight <= m.clientHeight, `content ${m.scrollHeight}px in ${m.clientHeight}px`);
    check(`no visible sidebar scrollbar (${tag})`, m.scrollbarWidth === 0, `scrollbar ${m.scrollbarWidth}px`);
    check(`Mock strip is one slim line (${tag})`, Math.round(m.strip) <= 37, `${Math.round(m.strip)}px`);
    await page.screenshot({ path: path.join(OUT, `sidebar-today-${tag}.png`) });
    await axe(page, `today-${tag}`);

    // Data and training
    await page.goto(BASE + "/training");
    await page.getByRole("heading", { name: "Data and training", level: 1 }).waitFor();
    await settle(page);
    const tiles = await page.locator(".t-stat__value").count();
    const empty = await page.getByText("No recordings yet").count();
    const recs = await page.evaluate(async () => (await (await fetch("/api/training/summary")).json()).recordings);
    if (recs === 0) check(`Data and training: one empty state, no stat cards (${tag})`, tiles === 0 && empty === 1, `${tiles} stat cards, ${empty} empty state`);
    else check(`Data and training: stat cards shown once recordings exist (${tag})`, tiles === 4 && empty === 0, `${recs} recordings, ${tiles} stat cards`);
    await page.screenshot({ path: path.join(OUT, `data-training-${recs ? "with-uploads" : "empty"}-${tag}.png`), fullPage: true });
    await axe(page, `training-${tag}`);
    await ctx.close();
  }
}

// Shorter window: a 768 px laptop screen minus browser tabs, address bar and taskbar.
{
  const { ctx, page } = await context("light", { width: 1366, height: 600 });
  await signIn(page);
  await settle(page);
  const m = await sidebarMetrics(page);
  check("sidebar fits in a 1366x600 browser window", m.scrollHeight <= m.clientHeight, `content ${m.scrollHeight}px in ${m.clientHeight}px`);
  await page.setViewportSize({ width: 1366, height: 420 });
  await page.waitForTimeout(200);
  const short = await sidebarMetrics(page);
  check("on a very short window the sidebar scrolls with a hidden scrollbar", short.scrollHeight > short.clientHeight && short.overflowY === "auto" && short.scrollbarWidth === 0,
    `content ${short.scrollHeight}px in ${short.clientHeight}px, scrollbar ${short.scrollbarWidth}px`);
  // keyboard: tabbing to the last link scrolls it into view
  const settings = page.locator(".t-app > .t-sidebar a", { hasText: "Settings" });
  await settings.focus();
  const visible = await settings.evaluate((el) => { const r = el.getBoundingClientRect(); return r.bottom <= innerHeight && r.top >= 0; });
  check("keyboard focus scrolls the sidebar to the focused link", visible, "");
  await ctx.close();
}

// Sign-in at phone width
for (const theme of ["light", "dark"]) {
  const { ctx, page } = await context(theme, { width: 390, height: 844 });
  await page.goto(BASE);
  await page.getByRole("heading", { name: "Sign in" }).waitFor();
  await settle(page);
  const artShown = await page.locator(".t-login-art").isVisible();
  const formWidth = await page.locator(".t-login__form form").evaluate((f) => f.getBoundingClientRect().width);
  check(`phone width: illustration hidden, form full width (${theme})`, !artShown && formWidth >= 340, `form ${Math.round(formWidth)}px`);
  await page.getByRole("button", { name: "Forgot password?" }).click();
  await page.screenshot({ path: path.join(OUT, `sign-in-390-${theme}.png`) });
  await axe(page, `sign-in-390-${theme}`);
  await ctx.close();
}

// Copper caller bubbles, and Data and training once recordings exist (upload a batch first)
{
  const { ctx, page } = await context("light", { width: 1366, height: 768 });
  await signIn(page);
  const api = async (url, data) => {
    const r = await page.request.post(BASE + "/api" + url, { data });
    if (!r.ok()) throw new Error(`${url} ${r.status()} ${await r.text()}`);
    return r.json();
  };
  const { call } = await api("/simulator/calls", { caller_phone: "+260966000517" });
  for (const text of ["Nambala yanga ndi 100517", "Ndalipira kale pa Airtel koma magetsi yazima"]) await api(`/simulator/calls/${call.id}/turns`, { text });
  const wav = Buffer.alloc(44 + 16000);
  wav.write("RIFF", 0); wav.writeUInt32LE(36 + 16000, 4); wav.write("WAVEfmt ", 8); wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22); wav.writeUInt32LE(8000, 24); wav.writeUInt32LE(16000, 28);
  wav.writeUInt16LE(2, 32); wav.writeUInt16LE(16, 34); wav.write("data", 36); wav.writeUInt32LE(16000, 40);
  const up = await page.request.post(BASE + "/api/training/uploads", { multipart: {
    consent_form: "CF-2026-014", language: "ny",
    files: { name: "field-session-01.wav", mimeType: "audio/wav", buffer: wav },
  } });
  check("upload with a consent form number is stored and listed", up.ok(), `${up.status()}`);
  for (const theme of ["light", "dark"]) {
    await page.emulateMedia({ colorScheme: theme });
    await page.goto(`${BASE}/calls/${call.id}`);
    await page.getByRole("heading", { name: call.id }).waitFor();
    await settle(page);
    await page.locator("#transcript-h").scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(OUT, `copper-transcript-1366x768-${theme}.png`) });
    await axe(page, `call-detail-${theme}`);
    await page.goto(BASE + "/training");
    await page.getByRole("heading", { name: "Data and training", level: 1 }).waitFor();
    await settle(page);
    const tiles = await page.locator(".t-stat__value").count();
    check(`Data and training: stat cards shown once a recording exists (${theme})`, tiles === 4, `${tiles} stat cards`);
    await page.screenshot({ path: path.join(OUT, `data-training-with-uploads-1366x768-${theme}.png`), fullPage: true });
    await axe(page, `training-uploads-${theme}`);
  }
  await ctx.close();
}

await browser.close();
fs.writeFileSync(path.join(OUT, "review-report.json"), JSON.stringify(report, null, 2));
const failed = report.checks.filter((c) => !c.ok).length;
const violations = report.axe.reduce((n, s) => n + s.violations.length, 0);
console.log(`\n${report.checks.length - failed}/${report.checks.length} checks passed; axe: ${report.axe.length} screens, ${violations} violations`);
for (const s of report.axe) for (const v of s.violations) console.log(`  ${s.screen}: [${v.impact}] ${v.id} (${v.nodes}) ${v.targets.join(" | ")}`);
