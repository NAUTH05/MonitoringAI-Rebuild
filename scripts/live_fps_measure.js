// playwright-cli run-code: samples real canvas draws for 20 seconds.
// Use only with the isolated live_fps_server.py on port 8112.
async (page) => {
  const initial = await (await page.request.get("http://127.0.0.1:8112/qa/metrics")).json();
  const before = await (await page.request.get("http://127.0.0.1:8112/api/system")).json();
  await page.evaluate(() => {
    window.__bench = {draws: [], requests: [], decodes: []};
    if (!window.__instrumented) {
      window.__instrumented = true;
      const draw = CanvasRenderingContext2D.prototype.drawImage;
      CanvasRenderingContext2D.prototype.drawImage = function(...args) {
        if (this.canvas.closest(".video") && !this.canvas.classList.contains("video-overlay")) {
          window.__bench.draws.push({
            time: performance.now(),
            id: this.canvas.getAttribute("aria-label") + "-" + [...document.querySelectorAll(".video canvas:not(.video-overlay)")].indexOf(this.canvas)
          });
        }
        return draw.apply(this, args);
      };
      const decode = HTMLImageElement.prototype.decode;
      HTMLImageElement.prototype.decode = async function() {
        const start = performance.now();
        const result = await decode.call(this);
        window.__bench.decodes.push(performance.now() - start);
        return result;
      };
      const originalFetch = window.fetch;
      window.fetch = async (...args) => {
        const start = performance.now();
        const result = await originalFetch(...args);
        if (result.ok && String(args[0]).includes("/snapshot")) {
          const timestamp = result.headers.get("X-Frame-Timestamp");
          window.__bench.requests.push({ms: performance.now() - start, age: timestamp ? Date.now() - Number(timestamp) * 1000 : null});
        }
        return result;
      };
    }
    window.__bench.start = performance.now();
  });
  const snapshots = [], observations = [];
  for (let i = 0; i < 20; i++) {
    await page.waitForTimeout(1000);
    snapshots.push(await (await page.request.get("http://127.0.0.1:8112/qa/metrics")).json());
    observations.push((await (await page.request.get("http://127.0.0.1:8112/api/system")).json()).overlays);
  }
  return {
    data: await page.evaluate(() => ({...window.__bench, seconds: (performance.now() - window.__bench.start) / 1000,
      visibility: document.visibilityState,
      debug: [...document.querySelectorAll(".preview-surface")].map(el => ({...el.dataset})),
      nativeDecoders: document.querySelectorAll("body > video").length,
      errors: [...document.querySelectorAll(".video-cover")].map(el => el.textContent)
    })),
    snapshots, observations, before, initialCapture: initial.capture,
    browser: page.context().browser().version(),
    system: await (await page.request.get("http://127.0.0.1:8112/api/system")).json()
  };
}
