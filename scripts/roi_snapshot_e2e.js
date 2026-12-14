// Start scripts/qa_server.py, then playwright-cli run-code --filename=scripts/roi_snapshot_e2e.js
async (page) => {
  const base = "http://127.0.0.1:8111";
  const get = async (path) => (await page.request.get(base + "/api/" + path)).json();
  const check = (ok, reason) => { if (!ok) throw Error(reason); };
  check((await get("auth/status")).setup_required, "Requires fresh QA server");
  await page.goto(base);
  const password = await page.evaluate(() => crypto.randomUUID());
  const setup = await page.request.post(base + "/api/auth/setup", {
    data: { username: "roi-qa", password },
  });
  check(setup.ok() && !(await get("cameras")).length, "Expected empty QA database");
  const headers = { "X-CSRF-Token": (await setup.json()).csrf };
  for (const id of ["roi-a", "roi-b"]) {
    const created = await page.request.post(base + "/api/cameras", {
      headers, data: { id, name: id, source_kind: "demo" },
    });
    check(created.ok(), "Could not create QA camera");
  }
  await page.addInitScript(() => {
    const create = URL.createObjectURL, revoke = URL.revokeObjectURL;
    window.roiUrls = new Set();
    URL.createObjectURL = (blob) => {
      const url = create(blob);
      if (blob.type === "image/jpeg") window.roiUrls.add(url);
      return url;
    };
    URL.revokeObjectURL = (url) => {
      window.roiUrls.delete(url);
      revoke(url);
    };
  });
  const button = (name) => page.getByRole("button", { name, exact: true });
  const image = page.locator('.zone-canvas[data-ready="true"] img');
  const svg = page.locator(".zone-canvas svg");
  const route = "**/api/cameras/roi-a/snapshot*";
  const ready = () => image.waitFor({ timeout: 5000 });
  const expectImage = async (action) => {
    const request = page.waitForResponse((r) => r.url().includes("/snapshot"));
    await button(action).click();
    check((await request).ok(), "Snapshot failed");
    await ready();
    check(await image.evaluate((i) => i.naturalWidth === 960 && i.naturalHeight === 540 && window.roiUrls.size === 1 && window.roiUrls.has(i.src)), "Invalid image / leaked URL");
  };
  await page.goto(base + "/cameras/roi-a");
  let resume;
  const gate = new Promise((resolve) => { resume = resolve; });
  await page.route(route, async (r) => { await gate; await r.continue(); }, { times: 1 });
  await button("Vùng").click();
  await page.locator('.zone-status[role="status"]').waitFor();
  check(await button("+ Vùng").isDisabled(), "Drawing enabled while loading");
  resume();
  await ready();
  await button("+ Vùng").click();
  const bounds = await svg.boundingBox();
  const points = [[0.2, 0.2], [0.8, 0.25], [0.45, 0.75]];
  for (const [x, y] of points) {
    await svg.click({ position: { x: bounds.width * x, y: bounds.height * y } });
    if (await svg.locator("circle").count() === 2) {
      await button("Xong điểm").click();
      check(await button("Lưu tất cả vùng").isDisabled(), "Incomplete polygon save enabled");
    }
  }
  for (const response of [
    { status: 503, contentType: "application/json", body: "{}" },
    { status: 200, contentType: "image/jpeg", body: "corrupt" },
  ]) {
    await page.route(route, (r) => r.fulfill(response), { times: 1 });
    await button("Ảnh nền mới").click();
    await page.locator('.zone-status[role="alert"]').waitFor();
    check(!(await image.count()) && await button("+ Vùng").isDisabled(), "Invalid image was usable");
    await expectImage("Thử lại");
    check(await svg.locator("circle").count() === 3, "Draft lost on retry");
  }
  await button("Xong điểm").click();
  await button("Giữ vùng").click();
  await expectImage("Ảnh nền mới");
  const saved = page.waitForResponse((r) => r.url().endsWith("/zones") && r.request().method() === "PUT");
  await button("Lưu tất cả vùng").click();
  const zones = (await (await saved).json()).zones;
  check(zones.length === 1 && zones[0].points.length === 3 && zones[0].points.flat().every((n, i) => Math.abs(n - points.flat()[i]) < 0.01), "Bad normalized coordinates");
  await page.reload();
  await expectImage("Vùng");
  check(JSON.stringify(zones) === JSON.stringify((await get("cameras/roi-a")).zones), "ROI changed after reload");
  for (const width of [1440, 390]) {
    await page.setViewportSize({width, height: 900});
    const aligned = await svg.evaluate((el, points) => {
      const rect = el.previousElementSibling.getBoundingClientRect();
      const dots = Array.from(el.querySelectorAll("circle"));
      return Math.abs(rect.height - rect.width * 9/16) < 1 && dots.length === points.length && dots.every((c, i) => {
        const p = c.getBoundingClientRect();
        return Math.abs(p.x + p.width/2 - rect.x - points[i][0] * rect.width) < 1 && Math.abs(p.y + p.height/2 - rect.y - points[i][1] * rect.height) < 1;
      });
    }, zones[0].points);
    check(aligned, "Misaligned vertices at " + width);
  }
  await page.setViewportSize({width: 1440, height: 900});
  let finish;
  const delayed = new Promise((resolve) => { finish = resolve; });
  await page.route(route, async (r) => { await delayed; await r.continue(); }, {times: 1});
  const pending = page.waitForRequest(route);
  await button("Ảnh nền mới").click();
  const obsolete = await pending;
  const cancelled = page.waitForEvent("requestfailed", (req) => req === obsolete, {timeout: 5000});
  await page.getByRole("link", {name:"Danh sách camera"}).click();
  await page.getByRole("link", {name:"roi-b",exact:true}).click();
  await expectImage("Vùng");
  finish();
  await cancelled;
  check(!await svg.locator("circle").count(), "Wrong camera ROI");
  await button("Module AI").click();
  await page.waitForFunction(() => window.roiUrls.size === 0, null, {timeout: 3000});
  return { saved: true, vertices: zones[0].points.length, retry: true, switched: true, released: true };
}
