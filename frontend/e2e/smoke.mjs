// Browser test against a RUNNING stack (frontend + backend + core + database).
//   BASE_URL=http://localhost:3000 ADMIN_EMAIL=... ADMIN_PASSWORD=... npm run e2e
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { chromium } from "playwright";

const BASE = process.env.BASE_URL || "http://localhost:3000";
const ADMIN_EMAIL = process.env.ADMIN_EMAIL || "admin@campusbook.local";
const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD;
const SHOTS = new URL("./screenshots/", import.meta.url).pathname;
assert(ADMIN_PASSWORD, "set ADMIN_PASSWORD");
mkdirSync(SHOTS, { recursive: true });

const run = Date.now().toString(36);
const day = new Date(Date.now() + 86_400_000);
const two = (n) => String(n).padStart(2, "0");
const DATE = `${day.getFullYear()}-${two(day.getMonth() + 1)}-${two(day.getDate())}`;
const step = (text) => console.log(`PASS: ${text}`);
const errors = [];

async function waitForStack() {
  for (let i = 0; i < 90; i++) {
    try {
      const h = await (await fetch(`${BASE}/api/health`)).json();
      if (h.core === "ok" && h.db === "ok") return;
    } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error("stack did not become healthy in 90 s");
}

async function newPage(browser) {
  const page = await (await browser.newContext({ viewport: { width: 1100, height: 800 } })).newPage();
  page.setDefaultTimeout(15000);
  page.on("pageerror", (e) => errors.push(e.message));
  return page;
}

async function register(browser, name) {
  const page = await newPage(browser);
  await page.goto(`${BASE}/login`);
  await page.getByRole("button", { name: "Create an account" }).click();
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("Email").fill(`${name.toLowerCase()}-${run}@example.edu`);
  await page.getByLabel("Password").fill("password123");
  await page.getByRole("button", { name: "Register" }).click();
  await page.getByRole("heading", { name: "Calendar" }).waitFor();
  return page;
}

const cell = (page, code, state) => page.getByRole("button", { name: `${code} 10:00 ${state}`, exact: true });
const status = (page) => page.getByRole("status");

await waitForStack();
const browser = await chromium.launch();
try {
  const anon = await newPage(browser);
  await anon.goto(BASE);
  await anon.waitForURL("**/login");
  step("signed-out visitor is sent to /login");

  await anon.getByLabel("Email").fill(ADMIN_EMAIL);
  await anon.getByLabel("Password").fill("definitely-wrong");
  await anon.getByRole("button", { name: "Log in", exact: true }).click();
  await anon.getByText("wrong email or password").waitFor();
  step("wrong password shows the API error");

  const a = await register(browser, "Alice");
  await a.getByLabel("Date").fill(DATE);
  await cell(a, "LAB1", "Free").click();
  await cell(a, "PROJ1", "Free").click();
  await a.getByRole("button", { name: "Book", exact: true }).click();
  await status(a).filter({ hasText: "Confirmed" }).waitFor();
  await cell(a, "LAB1", "Yours").waitFor();
  await cell(a, "PROJ1", "Yours").waitFor();
  await a.screenshot({ path: `${SHOTS}calendar.png`, fullPage: true });
  step("register and book the bundle LAB1 + PROJ1");

  const b = await register(browser, "Bob");
  await b.getByLabel("Date").fill(DATE);
  await cell(b, "PROJ1", "Taken").click();
  await cell(b, "LAP1", "Free").click();
  await b.getByRole("button", { name: "Join waitlist" }).click();
  await status(b).filter({ hasText: "waitlist" }).waitFor();
  await cell(b, "LAP1", "Free").waitFor();
  step("second user is waitlisted and holds nothing (all or nothing)");

  await cell(b, "LAB1", "Taken").click();
  await b.getByRole("button", { name: "Join waitlist" }).click();
  await status(b).filter({ hasText: "waitlist" }).waitFor();
  await b.getByRole("link", { name: "My bookings" }).click();
  const ticket = b.getByTestId("tickets").getByRole("row").filter({ hasText: "LAB1" });
  await ticket.getByRole("button", { name: "Leave" }).click();
  await ticket.getByText("left", { exact: true }).waitFor();
  step("leave a waitlist");

  await a.getByRole("link", { name: "My bookings" }).click();
  await a.getByRole("button", { name: "Cancel" }).click();
  await a.getByText("No active bookings.").waitFor();
  await b.getByRole("link", { name: "My bookings" }).click();
  await b.getByTestId("tickets").getByText(/granted \(booking #\d+\)/).waitFor();
  await b.getByTestId("bookings").getByText("LAP1 + PROJ1").waitFor();
  await b.screenshot({ path: `${SHOTS}bookings.png`, fullPage: true });
  step("cancel promotes the waiter");

  await b.goto(`${BASE}/admin`);
  await b.getByText("Admins only.").waitFor();
  step("student cannot open the admin page");

  await anon.getByLabel("Password").fill(ADMIN_PASSWORD);
  await anon.getByRole("button", { name: "Log in", exact: true }).click();
  await anon.getByRole("link", { name: "Admin" }).click();
  const code = `R_${run}`;
  await anon.getByLabel("Code").fill(code);
  await anon.getByLabel("Name").fill("Test room");
  await anon.getByRole("button", { name: "Add" }).click();
  await status(anon).filter({ hasText: `Added ${code}` }).waitFor();
  await anon.getByTestId("all-bookings").waitFor();
  await anon.screenshot({ path: `${SHOTS}admin.png`, fullPage: true });
  const row = anon.getByTestId("all-bookings").getByRole("row")
    .filter({ hasText: DATE }).filter({ hasText: "LAP1 + PROJ1" });
  await row.getByRole("button", { name: "Cancel" }).click();
  await status(anon).filter({ hasText: "Cancelled booking" }).waitFor();
  step("admin adds a resource and cancels a booking");

  await a.setViewportSize({ width: 375, height: 700 });
  await a.getByRole("link", { name: "Calendar" }).click();
  await a.getByRole("columnheader", { name: "LAB1" }).waitFor();
  const overflow = await a.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  assert(overflow <= 0, `page scrolls sideways by ${overflow}px on a phone`);
  step("calendar fits a 375 px screen (table scrolls inside itself)");

  assert.deepEqual(errors, [], "uncaught browser errors");
  step("no uncaught browser errors");
} finally {
  await browser.close();
}
