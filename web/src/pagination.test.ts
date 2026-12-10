import { describe, expect, it } from "vitest";
import { cameraPage } from "./pagination";

const cameras = Array.from({ length: 19 }, (_, i) => ({
  id: "cam-" + i,
  name: "Camera " + i,
  area: i % 2 ? "Kho" : "Cổng",
}));
describe("all cameras remain reachable", () => {
  it("reaches all 19 cameras over five four-cell pages", () => {
    const reached = [];
    for (let p = 1; p <= 5; p++)
      reached.push(...cameraPage(cameras, [], "", p, 4).shown.map((c) => c.id));
    expect(new Set(reached).size).toBe(19);
    expect(reached).toEqual(cameras.map((c) => c.id));
  });
  it("retains new cameras when saved order contains removed devices", () => {
    const page = cameraPage(cameras, ["removed", "cam-18", "cam-0"], "", 1, 30);
    expect(page.sorted).toHaveLength(19);
    expect(page.shown[0].id).toBe("cam-18");
  });
  it("clamps stale or malformed page numbers without losing results", () => {
    expect(cameraPage(cameras, [], "", Infinity, 4).page).toBe(1);
    expect(cameraPage(cameras, [], "", 500, 4).shown).toHaveLength(3);
    expect(cameraPage([], [], "", -2, 0)).toMatchObject({
      pages: 1,
      page: 1,
      shown: [],
    });
  });
  it("filters across area and name, then paginates the filtered result", () => {
    const result = cameraPage(cameras, [], "KHO", 2, 4);
    expect(result.sorted).toHaveLength(9);
    expect(result.shown).toHaveLength(4);
  });
});
