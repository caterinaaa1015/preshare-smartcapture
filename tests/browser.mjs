import { chromium } from "../frontend/node_modules/playwright/index.mjs";
import { resolve } from "node:path";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
const run = resolve("../tests/run");
const browser = await chromium.launch({
  channel: "chrome",
  headless: true,
  args: [
    "--use-fake-device-for-media-stream",
    "--use-fake-ui-for-media-stream",
    "--use-file-for-fake-video-capture=" + run + "/sample.y4m",
  ],
});
const p = await browser.newPage({ viewport: { width: 1366, height: 768 } });
p.setDefaultTimeout(9000);
const errors = [];
p.on("pageerror", (e) => errors.push(e.message));
const btn = (name) => p.getByRole("button", { name, exact: true });
const click = (name) => btn(name).click();
const wait = (text) => p.getByText(text, { exact: true }).first().waitFor();
const shot = (name) => p.screenshot({ path: run + "/" + name + ".png" });
const ready = () => p.waitForSelector("button.shutter:enabled");
const slider = async (name, n) => {
  const el = p.getByRole("slider", { name, exact: true });
  await el.evaluate((e, n) => {
    Object.getOwnPropertyDescriptor(
      HTMLInputElement.prototype,
      "value",
    ).set.call(e, n);
    e.dispatchEvent(new Event("input", { bubbles: true }));
  }, n);
  await p.waitForFunction(
    ([name, n]) =>
      document.querySelector('input[type=range][aria-label="' + name + '"]')
        ?.value === String(n),
    [name, n],
  );
};
try {
  const response = await p.goto(
    `http://127.0.0.1:${process.env.PRESHARE_TEST_PORT || 8000}/`,
  );
  assert.equal(
    response.headers()["x-preshare-test"],
    "isolated",
    "Run tests/serve.py before this test",
  );
  await wait("模擬中");
  await p.evaluate(() => document.fonts.ready);
  await shot("desktop");
  for (const [width, height] of [
    [390, 844],
    [1024, 768],
    [1366, 768],
  ]) {
    await p.setViewportSize({ width, height });
    assert(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    assert(
      await p
        .locator(".shutter")
        .evaluate((e) => e.getBoundingClientRect().bottom <= innerHeight),
    );
    if (width === 390) await shot("mobile");
  }
  console.log("layout OK");
  await click("模擬控制");
  await p.getByLabel("開發測試模式").click();
  await p.waitForSelector("input[type=checkbox]:checked");
  for (const name of ["原始照度 (lux)", "拍攝距離 (cm)"]) {
    const el = p.getByRole("slider", { name, exact: true });
    await el.scrollIntoViewIfNeeded();
    const pos = await el.boundingBox();
    const y = pos.y + pos.height / 2;
    await p.mouse.move(pos.x + pos.width * 0.16, y);
    await p.mouse.down();
    await p.mouse.move(pos.x + pos.width * 0.7, y, { steps: 8 });
    await p.mouse.up();
    await p.waitForFunction((name) => {
      const input = document.querySelector(
        'input[type=range][aria-label="' + name + '"]',
      );
      return +input.value > 0.6 * Number(input.max);
    }, name);
  }
  await click("正常環境");
  await slider("原始照度 (lux)", 100);
  await p.waitForFunction(
    () =>
      Number(document.querySelector(".rose").textContent.replace("%", "")) > 0,
  );
  await slider("原始照度 (lux)", 2500);
  await wait("環境過亮，補光已關閉");
  await click("手動");
  await slider("LED 亮度", 50);
  await slider("原始照度 (lux)", 100);
  await wait("300");
  await click("自動");
  await click("正常環境");
  await p.getByLabel("開發測試模式").click();
  await p.waitForSelector("input[type=checkbox]:not(:checked)");
  await click("收合模擬控制");
  console.log("lighting and controls OK");
  await click("開啟攝影機");
  await wait("即時預覽");
  await click("關閉相機");
  await wait("攝影機未開啟");
  await click("開啟攝影機");
  await ready();
  await shot("preview");
  const reference = await p.locator("video").evaluate((v) => {
    const c = document.createElement("canvas");
    c.width = v.videoWidth;
    c.height = v.videoHeight;
    const ctx = c.getContext("2d");
    ctx.translate(c.width, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(v, 0, 0);
    return c.toDataURL("image/jpeg", 0.97).split(",")[1];
  });
  await click("拍攝照片");
  await wait("點擊取消倒數");
  await click("模擬控制");
  await slider("拍攝距離 (cm)", 20);
  await p.getByText(/倒數已取消/).waitFor();
  assert(await btn("拍攝照片").isDisabled());
  await slider("拍攝距離 (cm)", 150);
  await wait("請稍微靠近鏡頭");
  await slider("拍攝距離 (cm)", 55);
  await ready();
  console.log("countdown cancellation OK");
  await click("拍攝照片");
  await p.locator("img.photo").waitFor();
  assert.equal(
    await p.locator("img.photo").getAttribute("src"),
    await p.locator("a[download]").getAttribute("href"),
  );
  assert(
    await p
      .locator("img.photo")
      .evaluate((e) => e.naturalWidth === 640 && e.naturalHeight === 360),
  );
  for (const label of ["儲存照片", "下載本次紀錄"]) {
    const [file] = await Promise.all([
      p.waitForEvent("download"),
      p.getByText(label, { exact: true }).click(),
    ]);
    const bytes = await readFile(await file.path());
    if (label === "儲存照片")
      assert(
        bytes.equals(Buffer.from(reference, "base64")),
        "download differs from the horizontally mirrored camera frame",
      );
    else
      assert.match(
        bytes.toString(),
        /face_brightness.*\r?\n.*mock,55.*captured/,
      );
  }
  await click("卸妝與試妝");
  await wait("Ubuntu 已連線");
  const runButton = btn("送出並執行卸妝與試妝");
  assert(await runButton.isDisabled());
  assert.equal(await p.locator(".beauty input[type=file]").count(), 1);
  await p
    .getByLabel("妝容參考照", { exact: true })
    .setInputFiles(resolve("../tests/astronaut.png"));
  assert(await runButton.isDisabled());
  await p.getByRole("checkbox", { name: /我同意/ }).check();
  await runButton.click();
  await wait("下載卸妝圖");
  const downloadImage = async (label) => {
    const [file] = await Promise.all([
      p.waitForEvent("download"),
      p.getByText(label, { exact: true }).click(),
    ]);
    assert(
      (await readFile(await file.path())).equals(
        Buffer.from(reference, "base64"),
      ),
    );
  };
  await downloadImage("下載卸妝圖");
  await click("AI 試妝");
  await downloadImage("下載試妝圖");
  await click("滑動比較");
  await slider("比較原圖與模型輸出", 35);
  p.once("dialog", (d) => d.accept());
  await click("刪除本次伺服器資料");
  await wait("已刪除這次 Ubuntu 實驗資料，本機拍攝紀錄仍保留。");
  console.log("isolated beauty API upload, compare, downloads and deletion OK");
  await click("重新拍攝");
  await wait("即時預覽");
  await click("關閉相機");
  await click("拍攝紀錄");
  await wait("匯出全部 CSV");
  await click("系統設定");
  await click("硬體模式 Hardware");
  await wait("裝置未連線");
  await click("智慧拍攝");
  await wait("裝置離線，請確認連線");
  assert(await btn("拍攝照片").isDisabled());
  assert.deepEqual(errors, []);
  console.log("capture, downloads, retake, records, offline hardware OK");

  const flow = async (width, height) => {
    await p.setViewportSize({ width, height });
    assert(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      "page overflows at " + width,
    );
  };
  // Only the test server exposes this simulated serial device.
  const testPorts = (
    await (await p.request.get(new URL("/api/ports", p.url()).href)).json()
  ).ports;
  assert.deepEqual(testPorts, [{ port: "COM99", description: "測試用 AMB82" }]);
  const uploads = [];
  p.on("request", (r) => {
    if (r.method() === "POST") uploads.push(r.url());
  });
  await click("系統設定");
  await click("檢查連線");
  await wait("卸妝與試妝服務已就緒");
  await click("USB 感測");
  await p.waitForFunction(
    () => document.getElementById("com-port")?.value === "COM99",
  );
  await click("連接開發板");
  const paused = () =>
    p
      .getByText("已暫停補光", { exact: true })
      .filter({ visible: true })
      .waitFor();
  await paused();
  await flow(390, 844);
  await shot("usb-mobile");
  await flow(1024, 768);
  await flow(1366, 768);
  await shot("usb");
  const board = p.locator(".board-output:visible");
  assert.deepEqual(await board.locator("b").allTextContents(), [
    "0%",
    "36%",
    "0",
  ]);
  p.once("dialog", (d) => d.dismiss());
  await click("啟用自動補光");
  await paused();
  const resume = async () => {
    p.once("dialog", (d) => d.accept());
    await click("啟用自動補光");
    await p
      .getByText("開發板自動補光", { exact: true })
      .filter({ visible: true })
      .waitFor();
    assert.deepEqual(await board.locator("b").allTextContents(), [
      "36%",
      "36%",
      "92",
    ]);
  };
  await resume();
  await click("暫停補光");
  await paused();
  await resume();
  await click("智慧拍攝");
  await wait("臉部占比適中");
  await click("開啟攝影機");
  await ready();
  await click("拍攝照片");
  await p.locator("img.photo").waitFor();
  await p.locator(".summary").getByText("PAUSED").waitFor();
  await shot("usb-result");
  await click("完成");
  await paused();
  await wait("攝影機未開啟");
  await click("系統設定");
  await click("中斷 USB");
  await wait("模擬中");
  await click("感測器監控");
  await click("播放 276 筆實測資料");
  await wait("回放中");
  await p.waitForFunction(() => document.querySelector("progress")?.value > 1);
  await flow(390, 844);
  await shot("replay-mobile");
  await flow(1366, 768);
  await shot("replay");
  assert.equal(await btn("啟用自動補光").count(), 0);
  await click("從頭播放");
  await p.waitForFunction(() => document.querySelector("progress").value < 0.8);
  await click("智慧拍攝");
  await click("開啟攝影機");
  await ready();
  await click("拍攝照片");
  await p.locator("img.photo").waitFor();
  await p.locator(".summary").getByText("回放位置 (秒)").waitFor();
  await flow(390, 844);
  await shot("replay-result-mobile");
  await click("完成");
  await wait("攝影機未開啟");
  const captures = await (
    await p.request.get(new URL("/api/records", p.url()).href)
  ).json();
  const [replay, usb] = captures;
  for (const { record: r } of [replay, usb]) {
    assert.equal(r.distance_cm, null);
    assert.equal(r.led_brightness_percent, null);
    assert.equal(r.distance_source, "face_ratio");
    assert(r.face_ratio >= 0.045 && r.face_ratio <= 0.45);
  }
  assert.equal(usb.record.data_source, "usb");
  assert.equal(usb.record.led_pwm, 92);
  assert.equal(usb.after.board_state, "PAUSED");
  assert.equal(replay.record.data_source, "replay");
  assert.equal(replay.record.capture_status, "replay");
  assert(replay.record.replay_seconds > 0);
  const csv = await (
    await p.request.get(new URL("/api/records.csv", p.url()).href)
  ).text();
  assert.match(
    csv,
    /filtered_light_lux,led_target_percent,led_pwm,board_state,replay_seconds/,
  );
  assert.match(csv, /,usb,,,340.0,,36,/);
  assert.match(csv, /,replay,,,/);
  assert.deepEqual(uploads, []);
  assert.deepEqual(errors, []);
  console.log(
    "isolated USB controls, automatic pause, replay, capture, no uploads and mixed CSV OK",
  );
} catch (e) {
  console.error(errors, await p.locator("body").innerText());
  await shot("failure");
  throw e;
} finally {
  await browser.close();
}
