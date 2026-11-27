export type VerdictKind = "contained" | "edited" | "not_found";

export interface Segment {
  query_start_s: number;
  query_end_s: number;
  session_code: number;
  event_type: string;
  location: string;
  source_start: string;
  source_end: string;
  speaker: string | null;
  transcript_url: string;
  approximate: boolean;
  votes: number;
}

export interface Verdict {
  kind: VerdictKind;
  reason: string | null;
  segments: Segment[];
  cut_points_s: number[];
  coverage: number;
  query_duration_s: number;
  source_notice: string;
}

export interface Session {
  session_code: number;
  event_type: string;
  started_at: string;
  duration_s: number;
  transcript_url: string;
}

export interface Coverage {
  sessions: Session[];
  total_hours: number;
  source_notice: string;
}
