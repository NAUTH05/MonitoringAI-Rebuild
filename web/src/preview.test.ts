import { describe, expect, it } from "vitest";
import { validOverlay, type PreviewFrame } from "./preview";

const frame: PreviewFrame = {
  timestamp: 100,
  position: 4,
  generation: 2,
  source_id: "source-a",
  sequence: 100,
  overlay: {
    timestamp: 99.9,
    position: 3.9,
    generation: 2,
    source_id: "source-a",
    sequence: 98,
    simulated: false,
    tracks: [],
  },
};
describe("overlay timeline", () => {
  it("holds observations briefly without tying video FPS to inference", () => {
    expect(validOverlay(frame, 4.4, 100.5)).toBe(true);
    expect(validOverlay(frame, 4.8, 100.9)).toBe(false);
  });
  it("clears old generations, reopened sources, future and stale observations", () => {
    expect(validOverlay({ ...frame, generation: 3 }, 4, 100)).toBe(false);
    expect(validOverlay({ ...frame, source_id: "new-source" }, 4, 100)).toBe(
      false,
    );
    expect(validOverlay(frame, 3, 100)).toBe(false);
    expect(validOverlay(frame, 4, 102)).toBe(false);
  });
});
