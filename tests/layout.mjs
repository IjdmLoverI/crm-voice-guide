// The page at many window sizes, before a call and with the live view on. Run with dev/layout.sh.
import { chromium } from "playwright";

// The last four are a laptop and a large monitor with the page zoomed to 125-200%.
const sizes = [[320, 640], [390, 844], [600, 900], [768, 1024], [901, 700], [962, 962], [1024, 768], [1101, 800], [1366, 768], [1920, 1080],
  [1093, 526], [911, 438], [1536, 742], [960, 464]];
const browser = await chromium.launch();
const problems = [];

for (const [width, height] of sizes) {
  const page = await browser.newPage({ viewport: { width, height } });
  await page.goto(process.env.PAGE_URL ?? "http://localhost:3000");
  for (const view of ["intro", "live"]) {
    if (view === "live") {
      await page.evaluate(() => {
        document.getElementById("intro").hidden = true;
        document.getElementById("view").hidden = false;
        document.getElementById("record").hidden = false;
        const log = document.getElementById("log");
        for (let i = 0; i < 14; i++) log.append(Object.assign(document.createElement("li"), { textContent: "A line of the conversation that is long enough to wrap." }));
      });
    }
    const found = await page.evaluate((live) => {
      const out = [];
      if (document.documentElement.scrollWidth > innerWidth) out.push("the page scrolls sideways");
      const clipped = (el) => el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1;
      for (const el of document.querySelectorAll(live ? ".stage, #composer, .controls" : ".stage, .intro, .actions, #composer, .controls")) {
        if (clipped(el)) out.push(`${el.id || el.className} is cut off`);
      }
      const box = document.querySelector(".stage").getBoundingClientRect();
      if (live && box.width < Math.min(innerWidth - 60, 560)) out.push(`the live view is only ${Math.round(box.width)} px wide`);
      const end = document.getElementById("end").getBoundingClientRect();
      if (live && innerWidth > 600 && end.bottom > innerHeight) out.push("the End button is below the fold");
      return out;
    }, view === "live");
    problems.push(...found.map((text) => `${width}x${height} ${view}: ${text}`));
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${width}-${view}.png` });
  }
  await page.close();
}

await browser.close();
if (problems.length) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log(`${sizes.length} window sizes look right`);
