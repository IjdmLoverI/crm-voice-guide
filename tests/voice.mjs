// A visitor who really talks: generated sentences go in through the microphone, the guide's voice
// comes back, and the visitor interrupts while the guide is typing. Uses LiveKit Cloud and Claude.
import { readFileSync } from "node:fs";
import { chromium } from "playwright";

const clip = (name) => readFileSync(`voice/${name}.wav`).toString("base64");
const browser = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required"] });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.on("pageerror", (error) => console.log("PAGE ERROR", error.message));
const t0 = performance.now();
const log = (text) => console.log(`${((performance.now() - t0) / 1000).toFixed(1)}s ${text}`);

await page.addInitScript(() => {
  const audio = new AudioContext({ sampleRate: 48000 });
  const microphone = audio.createMediaStreamDestination();
  navigator.mediaDevices.getUserMedia = async () => microphone.stream;
  window.speak = async (base64) => {
    const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
    const source = audio.createBufferSource();
    source.buffer = await audio.decodeAudioData(bytes.buffer);
    source.connect(microphone);
    source.start();
    await new Promise((done) => (source.onended = done));
    window.spokeAt = performance.now();
    window.heardAt = 0;
  };
  // Notices when the guide's voice is actually audible.
  setInterval(() => {
    const element = document.querySelector("#audio audio");
    if (!element?.srcObject) return;
    if (!window.meter) {
      window.meter = audio.createAnalyser();
      audio.createMediaStreamSource(element.srcObject).connect(window.meter);
    }
    const samples = new Float32Array(window.meter.fftSize);
    window.meter.getFloatTimeDomainData(samples);
    window.loud = Math.max(...samples.map(Math.abs)) > 0.02;
    if (window.loud) window.lastLoud = performance.now();
    if (window.loud && window.spokeAt && !window.heardAt) window.heardAt = performance.now();
  }, 20);
});

const say = async (name) => {
  await page.evaluate((b) => window.speak(b), clip(name));
  log(`visitor finished "${name}"`);
  return page.evaluate(() => window.spokeAt);
};
const answerDelay = async (what) => {
  await page.waitForFunction(() => window.heardAt, null, { timeout: 25_000 });
  const seconds = await page.evaluate(() => (window.heardAt - window.spokeAt) / 1000);
  log(`guide answers "${what}" after ${seconds.toFixed(2)}s`);
};
const quiet = () => page.waitForFunction(() => performance.now() - (window.lastLoud ?? 0) > 1500, null, { timeout: 60_000 });
const transcript = () => page.$$eval("#log li", (items) => items.map((i) => `${i.className === "you" ? "visitor" : "guide  "}: ${i.textContent}`));

try {
  await page.goto("http://localhost:3000");
  await page.click("#start-voice");
  await page.locator("#view").waitFor({ timeout: 40_000 });
  await page.waitForFunction(() => window.loud, null, { timeout: 40_000 });
  log("greeting is audible");
  await quiet();
  await say("add");
  await answerDelay("add");
  // The guide types once it has finished its sentence: interrupt right then.
  await page.waitForFunction(() => performance.now() - (window.lastLoud ?? 0) > 600, null, { timeout: 30_000 });
  await page.waitForTimeout(Number(process.env.INTERRUPT_AFTER ?? 1300));
  await page.screenshot({ path: "/out/v1-interrupt.png" });
  await say("wait");
  await answerDelay("wait");
  await page.waitForTimeout(4000);
  await quiet();
  await page.screenshot({ path: "/out/v2-corrected.png" });
  await say("yes");
  await answerDelay("yes");
  await page.locator("#record").waitFor({ timeout: 40_000 });
  log(`saved ${await page.getAttribute("#record", "href")}`);
  await quiet();
  await say("delete");
  await answerDelay("delete");
  await quiet();
  await page.screenshot({ path: "/out/v3-end.png" });
  console.log("DONE");
} catch (error) {
  await page.screenshot({ path: "/out/v-failed.png" });
  console.log("FAIL", error.message.slice(0, 300));
  process.exitCode = 1;
} finally {
  console.log((await transcript()).join("\n"));
  await page.click("#end").catch(() => {});
  await browser.close();
}
