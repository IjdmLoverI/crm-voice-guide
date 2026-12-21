// Three visitors at once, each through a whole conversation. Local LiveKit, scripted model.
import { chromium } from "playwright";

const browser = await chromium.launch();
const visit = async (n) => {
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  const start = performance.now();
  const at = () => ((performance.now() - start) / 1000).toFixed(1);
  const seen = (text) => page.locator("#log li", { hasText: text }).first().waitFor({ timeout: 60_000 });
  await page.goto("http://localhost:3000");
  await page.click("#start-text");
  await page.locator("#view").waitFor({ timeout: 44_000 });
  const video = at();
  await seen("Hi, I'm");
  await page.fill("#text", "Please add Maya from Bristol");
  await page.click("#send");
  await seen("Shall I save it?");
  await page.fill("#text", "Yes, save it");
  await page.click("#send");
  await page.locator("#record").waitFor({ timeout: 60_000 });
  const url = await page.getAttribute("#record", "href");
  console.log(`visitor ${n}: live view after ${video}s, saved after ${at()}s, ${url}`);
  await page.click("#end");
  return url;
};
const urls = await Promise.all([1, 2, 3].map(visit)).catch((error) => (console.log("FAIL", error.message.slice(0, 200)), []));
await browser.close();
console.log(new Set(urls).size === 3 ? "PASS three separate contacts" : "FAIL");
process.exitCode = new Set(urls).size === 3 ? 0 : 1;
