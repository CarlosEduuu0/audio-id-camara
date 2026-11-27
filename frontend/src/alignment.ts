import type { Segment, Session, Verdict } from "./types";

export const MIN_GAP_S = 0.5;
export const MAX_JOIN_GAP_S = 2;
export const EDGE_CUT_TOLERANCE_S = 1;

export type TimelineBlock =
  | { kind: "segment"; segmentIndex: number; letter: string; startS: number; endS: number }
  | { kind: "unmatched"; startS: number; endS: number };

export interface TimelineCut {
  afterBlock: number;
  atS: number;
}

export interface Timeline {
  durationS: number;
  blocks: TimelineBlock[];
  cuts: TimelineCut[];
}

export function segmentLetter(index: number): string {
  return String.fromCharCode(65 + (index % 26));
}

export function orderedSegments(verdict: Verdict): { segment: Segment; index: number }[] {
  return verdict.segments
    .map((segment, index) => ({ segment, index }))
    .sort((a, b) => a.segment.query_start_s - b.segment.query_start_s);
}

export function buildTimeline(verdict: Verdict, minGapS: number = MIN_GAP_S): Timeline {
  const durationS = verdict.query_duration_s;
  const blocks: TimelineBlock[] = [];
  const edgeIsCut = (atS: number) =>
    verdict.kind !== "contained" && verdict.cut_points_s.some((c) => Math.abs(c - atS) <= EDGE_CUT_TOLERANCE_S);
  let cursor = 0;
  orderedSegments(verdict).forEach(({ segment, index }, rank) => {
    const start = Math.max(segment.query_start_s, cursor);
    const end = Math.min(Math.max(segment.query_end_s, start), durationS);
    if (end <= start) {
      return;
    }
    let blockStart = cursor;
    const previous = blocks[blocks.length - 1];
    if (previous && start - cursor >= minGapS && start - cursor < MAX_JOIN_GAP_S) {
      const inside = verdict.cut_points_s.find((c) => c >= cursor && c <= start);
      const split = inside ?? (cursor + start) / 2;
      previous.endS = split;
      blockStart = split;
    } else if (start - cursor >= minGapS && (previous || edgeIsCut(start))) {
      blocks.push({ kind: "unmatched", startS: cursor, endS: start });
      blockStart = start;
    }
    blocks.push({ kind: "segment", segmentIndex: index, letter: segmentLetter(rank), startS: blockStart, endS: end });
    cursor = end;
  });
  if (blocks.length === 0) {
    blocks.push({ kind: "unmatched", startS: 0, endS: durationS });
  } else if (durationS - cursor >= minGapS && edgeIsCut(cursor)) {
    blocks.push({ kind: "unmatched", startS: cursor, endS: durationS });
  } else {
    blocks[blocks.length - 1].endS = durationS;
  }
  return { durationS, blocks, cuts: placeCuts(blocks, verdict.cut_points_s) };
}

function placeCuts(blocks: TimelineBlock[], cutPoints: number[]): TimelineCut[] {
  const boundaries = blocks.slice(0, -1).map((block, index) => ({ index, atS: block.endS }));
  if (boundaries.length === 0) {
    return [];
  }
  const placed = new Map<number, TimelineCut>();
  for (const cut of cutPoints) {
    const nearest = boundaries.reduce((best, b) => (Math.abs(b.atS - cut) < Math.abs(best.atS - cut) ? b : best));
    if (!placed.has(nearest.index)) {
      placed.set(nearest.index, { afterBlock: nearest.index, atS: cut });
    }
  }
  return [...placed.values()].sort((a, b) => a.afterBlock - b.afterBlock);
}

export function sessionWindow(segment: Segment, session: Session): { left: number; width: number } {
  const offsetS = (Date.parse(segment.source_start) - Date.parse(session.started_at)) / 1000;
  const duration = Math.max(session.duration_s, 1);
  const left = Math.min(Math.max(offsetS / duration, 0), 1);
  const width = Math.min((segment.query_end_s - segment.query_start_s) / duration, 1 - left);
  return { left, width };
}
