// A visitor's browser: opens the page, types to the guide and checks what comes back.
import { chromium } from "playwright";

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const problems = [];
page.on("pageerror", (error) => problems.push(error.message));
page.on("console", (message) => message.type() === "error" && problems.push(message.text()));
const step = (name) => console.log(`${(performance.now() / 1000).toFixed(1)}s ${name}`);
const seen = (text) => page.locator("#log li", { hasText: text }).first().waitFor({ timeout: 40_000 });

try {
  await page.goto(process.env.WEB_URL ?? "http://localhost:3000");
  await page.screenshot({ path: "/out/1-start.png" });
  await page.click("#start-text");
  await page.locator("#view").waitFor({ timeout: 30_000 });
  await page.waitForFunction(() => document.querySelector("#view").videoWidth > 0, null, { timeout: 20_000 });
  step(`live view ${await page.$eval("#view", (v) => `${v.videoWidth}x${v.videoHeight}`)}`);
  await seen("I'm an AI guide for EspoCRM");
  step("greeting");
  await page.fill("#text", "Please add Maya from Bristol");
  await page.click("#send");
  await page.waitForTimeout(4500);
  await page.screenshot({ path: "/out/2-typing.png" });
  await seen("Shall I save it?");
  step("read back");
  await page.screenshot({ path: "/out/3-form.png" });
  await page.fill("#text", "Yes, save it");
  await page.click("#send");
  await page.locator("#record").waitFor({ timeout: 40_000 });
  await seen("saved and checked");
  step(`saved ${await page.getAttribute("#record", "href")}`);
  await page.waitForTimeout(800);
  await page.screenshot({ path: "/out/4-saved.png" });
  await page.click("#end");
  await page.locator("#intro").waitFor();
  step("ended");
  if (problems.length) throw new Error(`errors in the page: ${problems.join(" | ")}`);
  console.log("PASS");
} catch (error) {
  await page.screenshot({ path: "/out/failed.png" }).catch(() => {});
  console.log(await page.locator("#log").innerText().catch(() => ""));
  console.log("FAIL", error.message, problems);
  process.exitCode = 1;
} finally {
  await browser.close();
}
