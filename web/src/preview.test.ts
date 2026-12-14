import { describe, expect, it } from "vitest";
import { skipped, validOverlay, type PreviewFrame } from "./preview";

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
  it("counts only skipped frames on one continuous source", () => {
    expect(skipped(frame, { ...frame, sequence: 104 })).toBe(3);
    expect(skipped(frame, frame)).toBe(0);
    expect(skipped(frame, { ...frame, sequence: 104, generation: 3 })).toBe(0);
    expect(
      skipped(frame, { ...frame, sequence: 104, source_id: "other" }),
    ).toBe(0);
  });
  it("discards observations from a different camera even if sequence and generation match", () => {
    const live = {
      ...frame,
      camera_id: "a",
      overlay: { ...frame.overlay!, camera_id: "b" },
    };
    expect(validOverlay(live, 4, 100)).toBe(false);
    expect(validOverlay({ ...live, camera_id: "b" }, 4, 100)).toBe(true);
  });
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
