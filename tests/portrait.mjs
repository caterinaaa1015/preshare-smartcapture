// Run only against tests/serve.py with PRESHARE_TEST_FACE_PORT=1.
import { chromium } from "../frontend/node_modules/playwright/index.mjs";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { rm, writeFile } from "node:fs/promises";

const run = fileURLToPath(new URL("./run/", import.meta.url));
const port = Number(process.env.PRESHARE_TEST_PORT || 8018);
assert(Number.isInteger(port) && port > 0 && port <= 65535);
const origin = `http://127.0.0.1:${port}`;
const cover = run + `com98-${port}.covered`;
const browser = await chromium.launch({
  channel: "chrome",
  headless: true,
  args: [
    "--use-fake-device-for-media-stream",
    "--use-fake-ui-for-media-stream",
    "--use-file-for-fake-video-capture=" + run + "sample.y4m",
  ],
});
const p = await browser.newPage({ viewport: { width: 1366, height: 768 } });
p.setDefaultTimeout(12000);
const button = (name) => p.getByRole("button", { name, exact: true });
const tab = (name) =>
  button(name).or(p.getByRole("tab", { name, exact: true }));
const click = (name) => button(name).click();
const start = button("啟用人像補光");
const command = p.locator(".board-output:visible .rose");
const output = (n) =>
  command.filter({ hasText: new RegExp(`^${n}%$`) }).waitFor();
const light = (factor) =>
  p.evaluate((n) => {
    window.testBrightness = n;
  }, factor);
const errors = [];
const samples = [];
const readings = [];
const blocked = [];
const paused = async () => {
  const deadline = Date.now() + 6000;
  while (Date.now() < deadline) {
    const last = readings.at(-1);
    if (
      last?.board === "PAUSED" &&
      last.ack &&
      !last.active &&
      last.level === 0
    ) {
      await output(0);
      return;
    }
    await p.waitForTimeout(80);
  }
  assert.fail("COM98 did not acknowledge pause and clear its command");
};
let activations = 0,
  luxActivations = 0,
  isolated = false;
const shootCard = async (prefix) => {
  for (const [width, height, name] of [
    [1366, 768, "desktop"],
    [390, 844, "mobile"],
  ]) {
    await p.setViewportSize({ width, height });
    assert(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await p
      .locator(".card:visible")
      .filter({ has: command })
      .screenshot({ path: run + prefix + "-" + name + ".png" });
  }
  await p.setViewportSize({ width: 1366, height: 768 });
};

// Watch real WebSocket feedback from the isolated serial provider. A displayed
// 0% alone cannot distinguish a bright, active controller from a paused one.
async function ambient(lux, level) {
  const deadline = Date.now() + 7000;
  while (Date.now() < deadline) {
    const last = readings.at(-1);
    if (
      last?.source === "lux" &&
      last.active &&
      last.board === "FACE" &&
      last.lux === lux &&
      last.filtered === lux &&
      last.ack &&
      last.level === level
    ) {
      assert.equal(last.camera, false);
      await output(level);
      return;
    }
    await p.waitForTimeout(80);
  }
  assert.fail(`Missing acknowledged ambient response at ${lux} lux, ${level}%`);
}

async function checkAmbient() {
  await tab("BH1750 感光").waitFor();
  assert.equal(readings.at(-1)?.source, "lux");
  assert.equal(readings.at(-1)?.lux, 340);
  await click("啟用感光補光");
  await click("確認啟用");
  await ambient(340, 0);
  const first = readings.length;
  await writeFile(cover, "", { flag: "wx" });
  await ambient(20, 25);
  const rise = readings
    .slice(first)
    .filter((s) => s.lux === 20)
    .map((s) => s.level);
  assert(
    rise.some((n) => n > 0 && n < 25),
    "No intermediate brightness reported",
  );
  assert(
    rise.every((n, i) => !i || n >= rise[i - 1]),
    JSON.stringify(rise),
  );
  await shootCard("ambient");
  await rm(cover);
  await ambient(340, 0);
  // Switch while lit so that a stale output cannot masquerade as a safe pause.
  await writeFile(cover, "", { flag: "wx" });
  await ambient(20, 25);
  await tab("人像補光").click();
  await paused();
  const last = readings.at(-1);
  assert.equal(last.source, "face");
  assert.equal(last.active, false);
  assert.equal(last.board, "PAUSED");
  assert.equal(last.level, 0);
  assert.equal(luxActivations, 1);
  assert.equal(activations, 0);
  assert.equal(samples.length, 0);
  assert(
    readings.every(
      (s) => !s.camera && (s.level == null || (s.level >= 0 && s.level <= 25)),
    ),
  );
  await rm(cover);
  console.log(
    "Isolated BH1750 fill without camera passed, rise:",
    rise,
    "then 0% and safe tab switch.",
  );
}
const checkRange = async (name, min, max, value) => {
  const slider = p.getByRole("slider", { name, exact: true });
  assert.deepEqual(
    await slider.evaluate((s) => [+s.min, +s.max, +s.step, +s.value]),
    [min, max, 5, value],
  );
  for (const [key, expected] of [
    ["ArrowLeft", value - 5],
    ["ArrowRight", value],
  ]) {
    await slider.press(key);
    await p.waitForFunction(
      ([name, expected]) =>
        [...document.querySelectorAll('input[type="range"]')].some(
          (s) =>
            s.getClientRects().length &&
            s.ariaLabel === name &&
            +s.value === expected,
        ),
      [name, expected],
    );
  }
};
const activate = async (accept) => {
  await start.click();
  await button("確認啟用").waitFor();
  if (accept && activations === 0) {
    const before = samples.length;
    await p.waitForTimeout(3200);
    assert(
      samples.length > before + 3,
      "camera stalled while confirmation is open",
    );
  }
  await click(accept ? "確認啟用" : "取消");
};
// Observe several fresh camera frames across two complete adjustment intervals.
// A frozen reading or a watchdog pause must not count as holding the level.
async function stable(board, min, max) {
  const startIndex = samples.length;
  const deadline = Date.now() + 9000;
  while (Date.now() < deadline) {
    const batch = samples
      .slice(startIndex)
      .filter((s) => s.gray >= min && s.gray <= max);
    if (batch.length > 1 && batch.at(-1).time - batch[0].time >= 2300) {
      const level = batch[0].level;
      assert(
        batch.every((s) => s.board === board && s.level === level),
        JSON.stringify(batch),
      );
      await output(level);
      return level;
    }
    await p.waitForTimeout(100);
  }
  assert.fail(
    "Missing steady frames: " + JSON.stringify(samples.slice(startIndex)),
  );
}

try {
  // Check isolation before even loading the web app or requesting a port list.
  const probe = await p.request.get(origin + "/api/health", {
    maxRedirects: 0,
  });
  assert.equal(
    probe.headers()["x-preshare-test"],
    "isolated",
    "Use tests/serve.py",
  );
  const ports = await p.request.get(origin + "/api/ports", { maxRedirects: 0 });
  assert.equal(ports.headers()["x-preshare-test"], "isolated");
  assert.deepEqual((await ports.json()).ports, [
    { port: "COM98", description: "測試用 AMB82 FACE" },
    { port: "COM99", description: "測試用 AMB82" },
  ]);
  isolated = true;
  await rm(cover, { force: true });
  await p.route("**/*", (route) => {
    const req = route.request();
    if (new URL(req.url()).origin === origin && req.method() === "GET")
      return route.continue();
    blocked.push(req.url());
    return route.abort();
  });
  p.on("pageerror", (e) => errors.push(e.message));
  p.on("websocket", (socket) => {
    socket.on("framesent", ({ payload }) => {
      if (typeof payload !== "string") return;
      const msg = JSON.parse(payload);
      if (msg.type === "portrait" && msg.enable === true) {
        if (msg.source === "lux") luxActivations++;
        else if (msg.source === "face") activations++;
        else errors.push("Missing activation source");
      }
    });
    socket.on("framereceived", ({ payload }) => {
      const s = JSON.parse(payload);
      if (s.mode !== "usb" || s.sensor.port !== "COM98") return;
      readings.push({
        source: s.portrait?.source,
        active: s.portrait?.active,
        camera: s.camera,
        board: s.sensor.board,
        ack: s.sensor.ack,
        lux: s.sensor.measured,
        filtered: s.sensor.filtered_lux,
        level: s.sensor.command,
      });
      if (s.received)
        samples.push({
          time: Date.now(),
          gray: s.face.face_brightness,
          board: s.sensor.board,
          level: s.sensor.command,
        });
    });
  });
  // Only change pixels drawn from the fake video. The detector and controller
  // receive real encoded frames and their responses remain untouched.
  await p.addInitScript(() => {
    window.testBrightness = 0.55;
    const draw = CanvasRenderingContext2D.prototype.drawImage;
    CanvasRenderingContext2D.prototype.drawImage = function (source, ...args) {
      if (!(source instanceof HTMLVideoElement))
        return draw.call(this, source, ...args);
      this.save();
      try {
        this.filter = `brightness(${window.testBrightness})`;
        return draw.call(this, source, ...args);
      } finally {
        this.restore();
      }
    };
  });
  const response = await p.goto(origin);
  assert.equal(response.headers()["x-preshare-test"], "isolated");
  await p.getByText("模擬中", { exact: true }).first().waitFor();
  await p.evaluate(() => document.fonts.ready);
  await click("系統設定");
  await click("USB 感測");
  await p.locator("#com-port").selectOption("COM98");
  await click("連接開發板");
  await paused();
  await click("智慧拍攝");
  await checkAmbient();
  await start.waitFor();
  assert(await start.isDisabled());
  await click("開啟攝影機");
  await p.getByText("即時預覽", { exact: true }).first().waitFor();
  await checkRange("臉部亮度目標", 100, 155, 130);
  await checkRange("補光上限", 5, 40, 25);
  await activate(false);
  await paused();
  assert.equal(await stable("PAUSED", 80, 114), 0);
  assert.equal(activations, 0);
  await activate(true);
  await output(3);
  await output(6);
  await light(0.74);
  const held = await stable("FACE", 115, 145);
  assert(held >= 6 && held <= 25);
  await shootCard("portrait");
  await light(1);
  await output(0);
  assert.equal(await stable("FACE", 146, 255), 0);
  assert.equal(activations, 1);
  await click("暫停補光");
  await paused();

  await light(0.55);
  await activate(true);
  await output(3);
  await click("關閉相機");
  await paused();
  assert(await start.isDisabled());
  await click("開啟攝影機");
  assert.equal(await stable("PAUSED", 80, 114), 0);
  assert.equal(activations, 2);
  assert(await start.isEnabled());
  await click("關閉相機");
  await click("系統設定");
  await click("中斷 USB");
  assert.deepEqual(errors, []);
  assert.deepEqual(blocked, []);
  console.log(
    "Isolated portrait fill passed. Held",
    held,
    "% and stayed paused after camera restart.",
  );
} catch (e) {
  console.error(errors, blocked, readings.slice(-8), samples.slice(-20));
  if (isolated && p.url().startsWith(origin + "/"))
    await p
      .screenshot({ path: run + "portrait-failure.png", fullPage: true })
      .catch(console.error);
  throw e;
} finally {
  try {
    if (isolated) await rm(cover, { force: true });
  } finally {
    await browser.close();
  }
}
