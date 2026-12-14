// playwright-cli run-code against a fresh loopback QA server with no existing users.
async (page) => {
  const url = "http://127.0.0.1:8112";
  const get = async (path) => (await page.request.get(url + path)).json();
  if (!(await get("/api/auth/status")).setup_required) throw Error("Use a new isolated fixture");
  await page.goto(url);
  const password = await page.evaluate(() => crypto.randomUUID());
  const setup = await page.request.post(url + "/api/auth/setup", {data:{username:"presentation", password}});
  if (!setup.ok()) throw Error("QA setup failed");
  await page.goto(url + "/live?fpsDebug=1");
  await page.locator(".preview-surface[data-render-fps]").first().waitFor({timeout:15000});
  const cameras = await get("/api/cameras");
  const headers = {"X-CSRF-Token": (await setup.json()).csrf};
  for (const c of cameras) {
    if (c.source_kind === "file") {
      const r = await page.request.post(url+"/api/cameras/"+c.id+"/playback", {data:{action:"restart"}, headers});
      if (!r.ok()) throw Error("QA restart failed");
    }
  }
  await page.waitForTimeout(4000);
  return {cameras:cameras.map(c=>c.id), browser:page.context().browser().version(), debug:await page.locator('.fps-debug').allTextContents()};
}
