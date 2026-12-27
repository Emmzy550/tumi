// Records the sign-in showcase (video + frame sequence) in light and dark at
// 1366x768, and checks layout, pausing, reduced motion and accessibility.
//   TUMI_URL=http://127.0.0.1:8765 node scripts/showcase-capture.mjs

import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { chromium } from "playwright-core";

const require = createRequire(import.meta.url);
const BASE = process.env.TUMI_URL ?? "http://127.0.0.1:8765";
const OUT = path.resolve("../docs/screenshots/sign-in-showcase");
const AXE = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch({ channel: "chrome", headless: true });
const results = [];
const check = (name, ok, detail = "") => { results.push(ok); console.log(`${ok ? "PASS" : "FAIL"}  ${name}  ${detail}`); };
const VIEW = { width: 1366, height: 768 };

async function open(theme, opts = {}) {
  const ctx = await browser.newContext({ viewport: opts.viewport ?? VIEW, colorScheme: theme, reducedMotion: opts.reduced ? "reduce" : "no-preference",
    ...(opts.video ? { recordVideo: { dir: OUT, size: VIEW } } : {}) });
  const page = await ctx.newPage();
  await page.goto(BASE + "/");
  await page.getByRole("heading", { name: "Sign in" }).waitFor();
  await page.evaluate(() => document.fonts.ready);
  if (opts.reduced) return { ctx, page, t0: Date.now() };
  // Start the clock at the beginning of a fresh cycle: after a fade-out, when no bubble shows.
  await page.waitForSelector(".t-sample__body.is-fading", { timeout: 20000 });
  await page.waitForFunction(() => document.querySelector(".t-sample")?.getAttribute("data-shown") === "0"
    && !document.querySelector(".t-sample__body.is-fading"), null, { timeout: 5000, polling: 20 });
  return { ctx, page, t0: Date.now() };
}
const shownCount = (page) => page.locator(".t-sample__item.is-in").count();
const waitUntil = async (t0, ms) => { const left = t0 + ms - Date.now(); if (left > 0) await new Promise((r) => setTimeout(r, left)); };

function inside(a, b, pad = 0) { return a.top >= b.top + pad - 0.5 && a.bottom <= b.bottom - pad + 0.5 && a.left >= b.left - 0.5 && a.right <= b.right + 0.5; }
async function rects(page) {
  return page.evaluate(() => {
    const r = (s) => { const e = document.querySelector(s); if (!e) return null; const b = e.getBoundingClientRect(); return { top: b.top, bottom: b.bottom, left: b.left, right: b.right }; };
    return { vp: { top: 0, bottom: innerHeight, left: 0, right: innerWidth }, panel: r(".t-showcase"), svg: r(".t-showcase__svg"), card: r(".t-sample"),
      text: r(".t-showcase__text"), greeting: r(".t-greeting"), footer: r(".t-login__footer"), form: r(".t-login__main form") };
  });
}

// 1. Frame sequence + video, light and dark
const FRAMES = [
  [300, "01-start"], [1000, "02-agent-greets"], [2500, "03-caller-replies"], [4000, "04-agent-reads-back"],
  [5500, "05-promise-recorded"], [8700, "06-fading-out"], [9800, "07-starting-again"],
];
for (const theme of ["light", "dark"]) {
  const { ctx, page, t0 } = await open(theme, { video: true });
  const counts = [];
  for (const [ms, name] of FRAMES) {
    await waitUntil(t0, ms);
    counts.push(await shownCount(page));
    await page.screenshot({ path: path.join(OUT, `${theme}-${name}.png`) });
    if (name === "05-promise-recorded") {
      const r = await rects(page);
      check(`everything fully visible at 1366x768 (${theme})`,
        inside(r.svg, r.panel, 16) && inside(r.card, r.panel, 16) && inside(r.text, r.panel, 16) && inside(r.panel, r.vp) && inside(r.footer, r.vp) && inside(r.form, r.vp),
        `svg ${Math.round(r.svg.top)}-${Math.round(r.svg.bottom)}, card ${Math.round(r.card.top)}-${Math.round(r.card.bottom)}, text bottom ${Math.round(r.text.bottom)}, footer bottom ${Math.round(r.footer.bottom)}`);
      const items = await page.locator(".t-sample__item.is-in").evaluateAll((els) => els.map((e) => getComputedStyle(e).opacity));
      check(`all three bubbles and the chip are showing (${theme})`, items.length === 4, `opacities ${items.join(",")}`);
      await page.addScriptTag({ content: AXE });
      const ax = await page.evaluate(async () => (await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } })).violations.map((v) => v.id));
      check(`accessibility: no WCAG A/AA violations (${theme})`, ax.length === 0, ax.join(", "));
    }
  }
  console.log(`      frames (${theme}): bubbles shown per frame ${counts.join(",")}`);
  const bars = await page.locator(".t-speak").evaluateAll((els) => els.map((e) => getComputedStyle(e).transform));
  await page.waitForTimeout(400);
  const bars2 = await page.locator(".t-speak").evaluateAll((els) => els.map((e) => getComputedStyle(e).transform));
  check(`waveform bars are moving, each differently (${theme})`, bars.some((b, i) => b !== bars2[i]) && new Set(bars2).size > 4);
  const footer = await page.locator(".t-login__footer").innerText();
  check(`footer shows Mock badge, version and help (${theme})`, /MOCK/i.test(footer) && /Tumi v\d/.test(footer) && footer.includes("Need help? Ask your company's Admin."), footer.replace(/\s+/g, " "));
  const video = page.video();
  await ctx.close();
  if (video) fs.renameSync(await video.path(), path.join(OUT, `sign-in-showcase-${theme}.webm`));
}

// 1b. Exact timing, measured inside the page (no screenshot lag): one full cycle plus the greetings.
{
  const { ctx, page } = await open("light");
  const log = await page.evaluate(() => new Promise((resolve) => {
    const start = performance.now();
    const events = [];
    const card = document.querySelector(".t-sample");
    const body = document.querySelector(".t-sample__body");
    const greet = () => document.querySelector(".t-greeting [lang]")?.getAttribute("lang");
    let lastGreet = greet();
    events.push({ t: 0, kind: "shown", v: card.getAttribute("data-shown") }, { t: 0, kind: "greeting", v: lastGreet });
    const obs = new MutationObserver(() => {
      const t = Math.round(performance.now() - start);
      const shown = card.getAttribute("data-shown");
      const fading = body.classList.contains("is-fading");
      const last = events.filter((e) => e.kind !== "greeting").at(-1);
      if (fading && !(last.kind === "fade")) events.push({ t, kind: "fade" });
      else if (!fading && shown !== (last.kind === "shown" ? last.v : null)) events.push({ t, kind: "shown", v: shown });
      const g = greet();
      if (g && g !== lastGreet) { events.push({ t, kind: "greeting", v: g }); lastGreet = g; }
    });
    obs.observe(document.querySelector(".t-showcase"), { subtree: true, attributes: true, childList: true, characterData: true });
    setTimeout(() => { obs.disconnect(); resolve(events); }, 14500);
  }));
  const call = log.filter((e) => e.kind !== "greeting");
  const at = (pred) => call.find(pred)?.t;
  const expected = [["1", 700], ["2", 2200], ["3", 3700], ["4", 5200]];
  const timing = expected.map(([v, ms]) => ({ v, ms, got: at((e) => e.kind === "shown" && e.v === v) }));
  const fadeAt = at((e) => e.kind === "fade");
  const restartAt = call.find((e) => e.kind === "shown" && e.v === "0" && e.t > 0)?.t;
  const near = (got, want) => got !== undefined && Math.abs(got - want) <= 300;
  check("bubbles every 1.5 s, then chip, 3 s hold, fade, repeat",
    timing.every((x) => near(x.got, x.ms)) && near(fadeAt, 8200) && near(restartAt, 8800),
    `${timing.map((x) => `${x.v}@${x.got}ms`).join(" ")} fade@${fadeAt}ms restart@${restartAt}ms`);
  const greetings = log.filter((e) => e.kind === "greeting");
  const order = greetings.map((e) => e.v);
  // The first entry is the state when recording began (mid-greeting), so only time real changes.
  const changes = greetings.slice(1);
  const gaps = changes.slice(1).map((e, i) => e.t - changes[i].t);
  const cycle = ["ny", "bem", "toi", "en"];
  const inOrder = order.every((v, i) => i === 0 || cycle[(cycle.indexOf(order[i - 1]) + 1) % 4] === v);
  check("greetings cycle Nyanja → Bemba → Tonga → English every ~3 s with a fade",
    order.length >= 4 && inOrder && gaps.every((g) => Math.abs(g - 3400) <= 300), `${order.join(" → ")} (gaps ${gaps.join(", ")} ms)`);
  await ctx.close();
}

// 2. Hidden tab pauses everything
{
  const { ctx, page, t0 } = await open("light");
  await waitUntil(t0, 1000);
  await page.evaluate(() => {
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "hidden" });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  const before = await shownCount(page);
  const greetBefore = await page.locator(".t-greeting [lang]").getAttribute("lang");
  await page.waitForTimeout(4500);
  const after = await shownCount(page);
  const greetAfter = await page.locator(".t-greeting [lang]").getAttribute("lang");
  const states = await page.locator(".t-speak").evaluateAll((els) => els.map((e) => e.getAnimations()[0]?.playState));
  check("hidden tab: conversation, greetings and waveform pause", before === after && greetBefore === greetAfter && states.every((s) => s === "paused"),
    `bubbles ${before}->${after}, greeting ${greetBefore}->${greetAfter}, bars ${[...new Set(states)].join("/")}`);
  await page.evaluate(() => {
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await page.waitForTimeout(1700);
  check("visible again: it carries on", (await shownCount(page)) > after, `${after} -> ${await shownCount(page)}`);
  await ctx.close();
}

// 3. Reduced motion: still, with the whole conversation showing
for (const theme of ["light", "dark"]) {
  const { ctx, page } = await open(theme, { reduced: true });
  await page.waitForTimeout(400);
  const n = await shownCount(page);
  const running = await page.locator(".t-speak, .t-drift-a, .t-drift-b").evaluateAll((els) => els.flatMap((e) => e.getAnimations()).length);
  await page.waitForTimeout(3500);
  const g = await page.locator(".t-greeting [lang]").getAttribute("lang");
  check(`reduced motion: still picture, full conversation (${theme})`, n === 4 && running === 0 && g === "ny" && (await shownCount(page)) === 4, `${n} items, ${running} animations`);
  await page.screenshot({ path: path.join(OUT, `${theme}-reduced-motion.png`) });
  await ctx.close();
}

// 4. A real laptop browser window (768 px screen minus tabs and taskbar), and narrow widths
{
  const { ctx, page, t0 } = await open("light", { viewport: { width: 1366, height: 600 } });
  await waitUntil(t0, 5500);
  const r = await rects(page);
  const scrolls = await page.evaluate(() => document.documentElement.scrollHeight > innerHeight);
  check("1366x600 browser window: nothing cropped, no scrolling", inside(r.svg, r.panel, 16) && inside(r.card, r.panel, 16) && inside(r.text, r.panel, 16)
    && r.text.bottom <= 600 && r.footer.bottom <= 600 && !scrolls,
    `card ${Math.round(r.card.top)}-${Math.round(r.card.bottom)}, text bottom ${Math.round(r.text.bottom)}, footer bottom ${Math.round(r.footer.bottom)}, page scrolls: ${scrolls}`);
  await page.screenshot({ path: path.join(OUT, "light-1366x600-window.png") });
  await page.setViewportSize({ width: 899, height: 800 });
  await page.waitForTimeout(200);
  check("below 900 px the panel is hidden", !(await page.locator(".t-showcase").isVisible()));
  await ctx.close();
}

await browser.close();
console.log(`\n${results.filter(Boolean).length}/${results.length} checks passed`);
