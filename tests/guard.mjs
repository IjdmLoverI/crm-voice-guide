// Tries to get around the limits the way a stranger would. Local LiveKit, scripted model.
import { chromium } from "playwright";

const browser = await chromium.launch();
let failed = 0;
const check = (name, ok, detail = "") => {
  console.log(ok ? "PASS" : "FAIL", name, detail);
  failed += ok ? 0 : 1;
};
const opened = (page, timeout) => page.locator("#view").waitFor({ timeout }).then(() => true, () => false);

async function visitor() {
  const page = await browser.newPage();
  await page.goto("http://localhost:3000");
  return page;
}

const first = await visitor();
const answer = first.waitForResponse("**/api/token*");
await first.click("#start-text");
const ticket = await (await answer).text();
check("a visit opens", await opened(first, 40_000));

// The page cuts text at 500 characters. Remove that and send far more.
await first.locator("#log li.guide").first().waitFor({ timeout: 20_000 });
await first.evaluate(() => (document.querySelector("#text").maxLength = 1_000_000));
await first.fill("#text", "word ".repeat(20_000));
await first.click("#send");
await first.waitForTimeout(5000);
check("an oversized message gets no answer", !(await first.locator("#log li", { hasText: "Let me open" }).count()));
await first.fill("#text", "Please add Maya from Bristol");
await first.click("#send");
const normal = await first.locator("#log li", { hasText: "Let me open" }).waitFor({ timeout: 20_000 }).then(() => true, () => false);
check("a normal message still works afterwards", normal);
await first.click("#end");
await first.waitForTimeout(2500);

const again = await visitor();
await again.route("**/api/token*", (route) => route.fulfill({ contentType: "application/json", body: ticket }));
await again.click("#start-text");
check("a used ticket does not call a new guide", !(await opened(again, 15_000)));
await again.close();

await browser.close();
process.exitCode = failed ? 1 : 0;
