// Sign-in page screenshots and checks at 1366x768, light and dark.
//   PHASE=before|after TUMI_URL=... TUMI_PASSWORD=... node scripts/signin-shots.mjs

import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { chromium } from "playwright-core";

const require = createRequire(import.meta.url);
const BASE = process.env.TUMI_URL ?? "http://127.0.0.1:8765";
const PHASE = process.env.PHASE ?? "after";
const EMAIL = process.env.TUMI_EMAIL ?? "admin@lusakasolar.test";
const PASSWORD = process.env.TUMI_PASSWORD;
const OUT = path.resolve("../docs/screenshots/sign-in-polish");
const AXE = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
fs.mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch({ channel: "chrome", headless: true });
const results = [];
const check = (name, ok, detail = "") => { results.push(ok); console.log(`${ok ? "PASS" : "FAIL"}  ${name}  ${detail}`); };

// Fill the way Chrome autofill does: values appear without input/change events.
const autofill = (page) => page.evaluate(({ email, password }) => {
  document.querySelector('input[type="email"]').value = email;
  document.querySelector('input[autocomplete="current-password"]').value = password;
}, { email: EMAIL, password: PASSWORD });

for (const theme of ["light", "dark"]) {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 }, colorScheme: theme, reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await page.goto(BASE + "/");
  await page.getByRole("heading", { name: "Sign in" }).waitFor();
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: path.join(OUT, `${PHASE}-empty-${theme}.png`) });

  await autofill(page);
  await page.screenshot({ path: path.join(OUT, `${PHASE}-autofilled-${theme}.png`) });
  const button = page.getByRole("button", { name: "Sign in" });
  check(`[${PHASE}] Sign in button enabled after autofill (${theme})`, await button.isEnabled());

  if (PHASE === "after") {
    const colours = await page.evaluate(() => {
      const form = getComputedStyle(document.querySelector(".t-login__form"));
      const art = getComputedStyle(document.querySelector(".t-login-art"));
      const btn = getComputedStyle(document.querySelector('button[type="submit"]'));
      const css = getComputedStyle(document.documentElement);
      return { form: form.backgroundColor, art: art.backgroundColor, btnBg: btn.backgroundColor, btnFg: btn.color,
               scheme: css.colorScheme, primary: css.getPropertyValue("--primary").trim() };
    });
    check(`left panel differs from right panel (${theme})`, colours.form !== colours.art, `${colours.form} vs ${colours.art}`);
    check(`page declares its colour scheme to Chrome (${theme})`, colours.scheme === theme, colours.scheme);

    // empty submit -> message
    await page.evaluate(() => { document.querySelector('input[type="email"]').value = ""; document.querySelector('input[autocomplete="current-password"]').value = ""; });
    await button.click();
    const msg = page.getByText(/Enter your email and password/);
    check(`empty submit shows the message (${theme})`, await msg.isVisible());
    await page.screenshot({ path: path.join(OUT, `${PHASE}-empty-submit-${theme}.png`) });

    // show / hide password
    await autofill(page);
    const toggle = page.getByRole("button", { name: "Show password" });
    await toggle.click();
    const shown = await page.locator('input[autocomplete="current-password"]').getAttribute("type");
    check(`eye button shows the password (${theme})`, shown === "text");
    const kept = await page.locator('input[autocomplete="current-password"]').inputValue();
    check(`autofilled values survive the eye toggle (${theme})`, kept === PASSWORD);
    check(`eye button relabels to "Hide password" (${theme})`, await page.getByRole("button", { name: "Hide password" }).isVisible());
    await page.screenshot({ path: path.join(OUT, `${PHASE}-password-shown-${theme}.png`) });
    await page.getByRole("button", { name: "Hide password" }).click();
    await page.addScriptTag({ content: AXE });
    const ax = await page.evaluate(async () => (await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } })).violations.map((v) => v.id));
    check(`accessibility: no WCAG A/AA violations (${theme})`, ax.length === 0, ax.join(", "));
  }
  await ctx.close();
}

if (PHASE === "after") {
  // Return to the page the user wanted, signing in with autofill-style values.
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 } });
  const page = await ctx.newPage();
  await page.goto(BASE + "/handovers");
  await page.getByRole("heading", { name: "Sign in" }).waitFor();
  check("signed-out visit keeps the wanted page in the URL", page.url().endsWith("/login?next=%2Fhandovers"), page.url());
  await autofill(page);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { name: "Handover queue", level: 1 }).waitFor();
  check("after sign-in the user lands on /handovers", new URL(page.url()).pathname === "/handovers", page.url());
  await page.screenshot({ path: path.join(OUT, "after-returned-to-handovers.png") });
  await ctx.close();

  // Only internal paths are allowed.
  for (const evil of ["//evil.example", "https://evil.example/x", "/\\evil.example", "javascript:alert(1)"]) {
    const c = await browser.newContext({ viewport: { width: 1366, height: 768 } });
    const p = await c.newPage();
    await p.goto(`${BASE}/login?next=${encodeURIComponent(evil)}`);
    await p.getByRole("heading", { name: "Sign in" }).waitFor();
    await autofill(p);
    await p.getByRole("button", { name: "Sign in" }).click();
    await p.getByRole("heading", { name: "Today", level: 1 }).waitFor();
    const u = new URL(p.url());
    check(`next=${evil} is ignored`, u.origin === new URL(BASE).origin && u.pathname === "/", p.url());
    await c.close();
  }
}

await browser.close();
console.log(`\n${results.filter(Boolean).length}/${results.length} checks passed`);
