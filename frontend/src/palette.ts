export interface SegmentColors {
  color: string;
  tint: string;
}

const SEGMENT_COLORS: SegmentColors[] = [
  { color: "var(--color-segment-a)", tint: "var(--color-segment-a-tint)" },
  { color: "var(--color-segment-b)", tint: "var(--color-segment-b-tint)" },
  { color: "var(--color-segment-c)", tint: "var(--color-segment-c-tint)" },
];

export const UNMATCHED_COLORS: SegmentColors = {
  color: "var(--color-unmatched)",
  tint: "var(--color-unmatched-tint)",
};

export function segmentColors(rank: number): SegmentColors {
  return SEGMENT_COLORS[rank % SEGMENT_COLORS.length];
}

export function rankOf(letter: string): number {
  return letter.charCodeAt(0) - 65;
}
