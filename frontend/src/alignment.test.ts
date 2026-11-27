import { describe, expect, it } from "vitest";
import { buildTimeline, segmentLetter, sessionWindow } from "./alignment";
import type { Segment, Session, Verdict } from "./types";

function segment(start: number, end: number, sourceStart = "2025-06-10T13:01:40", code = 1): Segment {
  return {
    query_start_s: start,
    query_end_s: end,
    session_code: code,
    event_type: "Sessão Deliberativa",
    location: "Plenário",
    source_start: sourceStart,
    source_end: sourceStart,
    speaker: null,
    transcript_url: "https://example.org",
    approximate: false,
    votes: 50,
  };
}

function verdict(kind: Verdict["kind"], segments: Segment[], cuts: number[], duration: number): Verdict {
  return {
    kind,
    reason: null,
    segments,
    cut_points_s: cuts,
    coverage: 1,
    query_duration_s: duration,
    source_notice: "Fonte: Câmara dos Deputados",
  };
}

describe("buildTimeline", () => {
  it("returns one segment block and no cuts for a contained verdict", () => {
    const timeline = buildTimeline(verdict("contained", [segment(0, 10)], [], 10));
    expect(timeline.durationS).toBe(10);
    expect(timeline.blocks).toEqual([{ kind: "segment", segmentIndex: 0, letter: "A", startS: 0, endS: 10 }]);
    expect(timeline.cuts).toEqual([]);
  });

  it("places a cut between two edited segments", () => {
    const timeline = buildTimeline(verdict("edited", [segment(7.9, 15), segment(0, 7.9)], [7.9], 15));
    expect(timeline.blocks.map((b) => [b.kind, b.startS, b.endS])).toEqual([
      ["segment", 0, 7.9],
      ["segment", 7.9, 15],
    ]);
    expect(timeline.blocks.map((b) => (b.kind === "segment" ? b.letter : null))).toEqual(["A", "B"]);
    expect(timeline.cuts).toEqual([{ afterBlock: 0, atS: 7.9 }]);
  });

  it("adds an unmatched block for audible audio outside every segment", () => {
    const timeline = buildTimeline(verdict("edited", [segment(0, 8)], [8], 12));
    expect(timeline.blocks.map((b) => [b.kind, b.startS, b.endS])).toEqual([
      ["segment", 0, 8],
      ["unmatched", 8, 12],
    ]);
    expect(timeline.cuts).toEqual([{ afterBlock: 0, atS: 8 }]);
  });

  it("absorbs a short gap between two segments at the cut point", () => {
    const timeline = buildTimeline(verdict("edited", [segment(0, 7.6), segment(8.3, 15)], [7.9], 15));
    expect(timeline.blocks.map((b) => [b.kind, b.startS, b.endS])).toEqual([
      ["segment", 0, 7.9],
      ["segment", 7.9, 15],
    ]);
    expect(timeline.cuts).toEqual([{ afterBlock: 0, atS: 7.9 }]);
  });

  it("keeps a long gap between two segments as unmatched audio", () => {
    const timeline = buildTimeline(verdict("edited", [segment(0, 5), segment(9, 15)], [5, 9], 15));
    expect(timeline.blocks.map((b) => b.kind)).toEqual(["segment", "unmatched", "segment"]);
  });

  it("never draws unmatched audio for a contained verdict", () => {
    const timeline = buildTimeline(verdict("contained", [segment(0.8, 10)], [], 10));
    expect(timeline.blocks).toEqual([{ kind: "segment", segmentIndex: 0, letter: "A", startS: 0, endS: 10 }]);
  });

  it("draws an unmatched edge only when a cut marks it", () => {
    const silentEdge = buildTimeline(verdict("edited", [segment(0.8, 5), segment(5, 10)], [5], 10));
    expect(silentEdge.blocks.map((b) => b.kind)).toEqual(["segment", "segment"]);
    expect(silentEdge.blocks[0].startS).toBe(0);
    const cutEdge = buildTimeline(verdict("edited", [segment(3, 10)], [3], 10));
    expect(cutEdge.blocks.map((b) => [b.kind, b.startS, b.endS])).toEqual([
      ["unmatched", 0, 3],
      ["segment", 3, 10],
    ]);
  });

  it("ignores gaps shorter than the minimum", () => {
    const timeline = buildTimeline(verdict("contained", [segment(0.2, 9.9)], [], 10));
    expect(timeline.blocks).toEqual([{ kind: "segment", segmentIndex: 0, letter: "A", startS: 0, endS: 10 }]);
  });

  it("returns a single unmatched block when nothing was found", () => {
    const timeline = buildTimeline(verdict("not_found", [], [], 20));
    expect(timeline.blocks).toEqual([{ kind: "unmatched", startS: 0, endS: 20 }]);
    expect(timeline.cuts).toEqual([]);
  });
});

describe("sessionWindow", () => {
  it("locates the segment inside the session as fractions of its duration", () => {
    const session: Session = {
      session_code: 1,
      event_type: "Sessão Deliberativa",
      started_at: "2025-06-10T13:00:00",
      duration_s: 1000,
      transcript_url: "https://example.org",
    };
    const window = sessionWindow(segment(0, 10, "2025-06-10T13:01:40"), session);
    expect(window.left).toBeCloseTo(0.1);
    expect(window.width).toBeCloseTo(0.01);
  });
});

describe("segmentLetter", () => {
  it("maps indexes to letters", () => {
    expect([0, 1, 2, 25].map(segmentLetter)).toEqual(["A", "B", "C", "Z"]);
  });
});
