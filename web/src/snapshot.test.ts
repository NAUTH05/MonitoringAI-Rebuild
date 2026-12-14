import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchSnapshot } from "./snapshot";

afterEach(() => vi.unstubAllGlobals());

describe("ROI background requests", () => {
  it("uses the selected camera, session, cache policy and cancellation signal on every refresh", async () => {
    const fetch = vi
      .fn()
      .mockImplementation(
        async () =>
          new Response(new Uint8Array([1, 2, 3]), {
            headers: { "Content-Type": "image/jpeg" },
          }),
      );
    vi.stubGlobal("fetch", fetch);
    const { signal } = new AbortController();
    for (const id of ["camera-ip", "camera-ip", "other"]) {
      expect((await fetchSnapshot(id, signal)).size).toBe(3);
      expect(fetch).toHaveBeenLastCalledWith(
        "/api/cameras/" + id + "/snapshot",
        {
          cache: "no-store",
          credentials: "same-origin",
          signal,
        },
      );
    }
    expect(fetch).toHaveBeenCalledTimes(3);
  });

  it.each([
    [401, "đăng nhập"],
    [403, "quyền"],
    [404, "tìm thấy"],
    [409, "đã tắt"],
    [500, "Máy chủ"],
    [502, "kết nối"],
    [503, "sẵn sàng"],
    [504, "thời gian"],
  ] as const)(
    "explains HTTP %i without exposing the response body",
    async (status, message) => {
      vi.stubGlobal(
        "fetch",
        async () => new Response("internal details", { status }),
      );
      await expect(
        fetchSnapshot("ip", new AbortController().signal),
      ).rejects.toThrow(message);
    },
  );

  it.each([
    ["text/html", "<html>"],
    ["application/json", "{}"],
    ["image/png", ""],
  ])("rejects invalid or empty %s responses", async (type, body) => {
    vi.stubGlobal(
      "fetch",
      async () => new Response(body, { headers: { "Content-Type": type } }),
    );
    await expect(
      fetchSnapshot("ip", new AbortController().signal),
    ).rejects.toThrow("không hợp lệ");
  });
});
