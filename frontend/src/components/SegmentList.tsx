import type { ReactNode } from "react";
import type { Timeline } from "../alignment";
import { eventLabel, formatClock, formatDate, formatSeconds } from "../format";
import { rankOf, segmentColors, UNMATCHED_COLORS } from "../palette";
import type { Verdict } from "../types";
import { ExternalIcon, ScissorsIcon } from "./Icons";

interface SegmentListProps {
  verdict: Verdict;
  timeline: Timeline;
}

function span(startS: number, endS: number): string {
  return `${formatSeconds(startS).replace(" s", "")} – ${formatSeconds(endS)}`;
}

export function SegmentList({ verdict, timeline }: SegmentListProps) {
  const cutAfter = new Map(timeline.cuts.map((c) => [c.afterBlock, c.atS]));
  const rows: ReactNode[] = [];
  timeline.blocks.forEach((block, index) => {
    if (block.kind === "segment") {
      const segment = verdict.segments[block.segmentIndex];
      const { color, tint } = segmentColors(rankOf(block.letter));
      rows.push(
        <div
          className="trace-grid trace-row"
          style={{ ["--seg" as string]: color, ["--seg-tint" as string]: tint }}
          key={`r${index}`}
        >
          <span className="trace-span">
            <span className="chip" style={{ background: color, width: 26, height: 26 }}>
              {block.letter}
            </span>
            {span(block.startS, block.endS)}
          </span>
          <span className="trace-stack">
            <strong>{eventLabel(segment.event_type)}</strong>
            <span>
              {formatDate(segment.source_start)} · nº {segment.session_code}
            </span>
          </span>
          <span className="trace-clock" title={segment.approximate ? "horário aproximado" : undefined}>
            {segment.approximate ? "≈ " : ""}
            {formatClock(segment.source_start)}
          </span>
          <span className="trace-stack">
            <strong>{segment.speaker ?? "Orador não identificado"}</strong>
          </span>
          <a className="pill-link" href={segment.transcript_url} target="_blank" rel="noreferrer">
            Ver roteiro <ExternalIcon size={14} strokeWidth={2.4} />
          </a>
        </div>,
      );
    } else {
      rows.push(
        <div
          className="trace-grid trace-row is-unmatched"
          style={{ ["--seg" as string]: UNMATCHED_COLORS.color }}
          key={`r${index}`}
        >
          <span className="trace-span">{span(block.startS, block.endS)}</span>
          <span className="trace-stack">
            <strong>Sem correspondência</strong>
            <span>nenhuma sessão da base</span>
          </span>
          <span />
          <span />
          <span />
        </div>,
      );
    }
    const cut = cutAfter.get(index);
    if (cut !== undefined) {
      rows.push(
        <div className="trace-cut" key={`c${index}`}>
          <span>
            <ScissorsIcon size={14} strokeWidth={2.4} />
            Corte em <span className="mono">{formatSeconds(cut)}</span>
          </span>
        </div>,
      );
    }
  });

  return (
    <section className="card trace" aria-label="Rastreamento do áudio">
      <div className="caption-row">
        <h2 className="section-title">Rastreamento do áudio</h2>
        <span className="caption-note">de onde vem cada parte do que você enviou</span>
      </div>
      <div className="trace-scroll">
        <div className="trace-list">
          <div className="trace-grid trace-labels" aria-hidden="true">
            <span>Trecho</span>
            <span>Sessão</span>
            <span>Horário</span>
            <span>Orador</span>
            <span />
          </div>
          {rows}
        </div>
      </div>
    </section>
  );
}
