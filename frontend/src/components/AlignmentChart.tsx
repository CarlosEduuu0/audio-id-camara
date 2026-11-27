import type { ReactNode } from "react";
import { sessionWindow, type Timeline } from "../alignment";
import { eventLabel, formatClock, formatDate, formatHours, formatSeconds } from "../format";
import { rankOf, segmentColors, UNMATCHED_COLORS } from "../palette";
import type { Coverage, Verdict } from "../types";
import { ScissorsIcon } from "./Icons";
import { Waveform } from "./Waveform";

interface AlignmentChartProps {
  verdict: Verdict;
  timeline: Timeline;
  coverage: Coverage | null;
}

function Frame({ note, children }: { note: string; children: ReactNode }) {
  return (
    <figure className="card timeline">
      <figcaption className="caption-row">
        <span className="section-title">Linha do tempo do áudio enviado</span>
        <span className="caption-note">{note}</span>
      </figcaption>
      {children}
    </figure>
  );
}

function Axis({ durationS }: { durationS: number }) {
  const half = durationS / 2;
  return (
    <div className="axis" aria-hidden="true">
      <span style={{ left: 0 }}>0 s</span>
      <span style={{ left: "50%", transform: "translateX(-50%)" }}>{formatSeconds(half)}</span>
      <span style={{ right: 0 }}>{formatSeconds(durationS)}</span>
    </div>
  );
}

function QueryBar({ color, tint, durationS, dashed }: { color: string; tint: string; durationS: number; dashed?: boolean }) {
  return (
    <div className={`query-bar${dashed ? " is-dashed" : ""}`} style={{ background: tint }}>
      <Waveform bars={Math.min(140, 40 + durationS * 4)} color={color} seed={dashed ? 1.1 : 0.4} opacity={dashed ? 0.55 : 1} />
      <span className="query-label" style={{ color }}>
        Seu áudio · {formatSeconds(durationS)}
      </span>
    </div>
  );
}

function ContainedChart({ verdict, timeline, coverage }: AlignmentChartProps) {
  const segment = verdict.segments[0];
  const session = coverage?.sessions.find((s) => s.session_code === segment.session_code);
  const { color, tint } = segmentColors(0);
  const window = session ? sessionWindow(segment, session) : null;
  const left = window ? window.left * 100 : 0;
  const width = window ? Math.max(window.width * 100, 0.6) : 0;
  return (
    <Frame note="um único trecho, contínuo">
      <div>
        {window && session ? (
          <>
            <div className="session-head">
              <span>
                <strong>Gravação da sessão</strong> · {eventLabel(session.event_type)} de {formatDate(session.started_at)}
              </span>
              <span className="mono" style={{ color: "var(--color-ink-muted)" }}>
                {formatHours(session.duration_s)}
              </span>
            </div>
            <div className="session-track-wrap">
              <span className="session-marker" style={{ left: `${left + width / 2}%` }}>
                {segment.approximate ? "≈ " : ""}
                {formatClock(segment.source_start)}
              </span>
              <div className="session-track">
                <div className="session-track-wave">
                  <Waveform bars={220} color="var(--color-session-wave)" seed={1.7} />
                </div>
                <div
                  className="session-window"
                  style={{ left: `${left}%`, width: `${width}%`, boxShadow: `0 0 0 3px ${tint}` }}
                />
              </div>
              <div className="session-ends" aria-hidden="true">
                <span>início da sessão</span>
                <span>fim da sessão</span>
              </div>
            </div>
            <svg className="zoom" aria-hidden="true" viewBox="0 0 100 48" preserveAspectRatio="none">
              <polygon points={`${left},0 ${left + width},0 100,48 0,48`} fill={color} fillOpacity={0.1} />
              <line x1={left} y1={0} x2={0} y2={48} stroke={color} strokeWidth={1.5} strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
              <line x1={left + width} y1={0} x2={100} y2={48} stroke={color} strokeWidth={1.5} strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
            </svg>
          </>
        ) : null}
        <QueryBar color={color} tint={tint} durationS={timeline.durationS} />
        <Axis durationS={timeline.durationS} />
        <p className="timeline-text">
          O áudio enviado inteiro cabe num único ponto da gravação, sem saltos: é o trecho destacado na faixa da sessão.
        </p>
      </div>
    </Frame>
  );
}

function EditedChart({ verdict, timeline }: AlignmentChartProps) {
  const cutAfter = new Map(timeline.cuts.map((c) => [c.afterBlock, c.atS]));
  const items: ReactNode[] = [];
  timeline.blocks.forEach((block, index) => {
    const flex = Math.max(block.endS - block.startS, 0.5);
    const span = `${formatSeconds(block.startS).replace(" s", "")} – ${formatSeconds(block.endS)}`;
    if (block.kind === "segment") {
      const segment = verdict.segments[block.segmentIndex];
      const { color, tint } = segmentColors(rankOf(block.letter));
      items.push(
        <div className="block" style={{ flex: `${flex} 1 0` }} key={`b${index}`}>
          <div className="block-bar" style={{ background: tint, border: `1px solid ${tint}` }}>
            <Waveform bars={flex * 9} color={color} seed={index * 1.9 + 0.4} />
            <span className="block-chip">
              <span className="chip" style={{ background: color, width: 22, height: 22 }}>
                {block.letter}
              </span>
            </span>
          </div>
          <div className="block-meta">
            <span>{span}</span>
            <span style={{ color }}>
              {formatDate(segment.source_start).slice(0, 5)} · {segment.approximate ? "≈ " : ""}
              {formatClock(segment.source_start)}
            </span>
          </div>
        </div>,
      );
    } else {
      items.push(
        <div className="block" style={{ flex: `${flex} 1 0` }} key={`b${index}`}>
          <div className="block-bar is-unmatched" style={{ background: UNMATCHED_COLORS.tint }}>
            <Waveform bars={flex * 9} color={UNMATCHED_COLORS.color} seed={index * 1.9 + 0.4} opacity={0.55} />
          </div>
          <div className="block-meta">
            <span>{span}</span>
            <span style={{ color: "var(--color-ink-muted)" }}>sem correspondência</span>
          </div>
        </div>,
      );
    }
    const cut = cutAfter.get(index);
    if (cut !== undefined) {
      items.push(
        <div className="cut" aria-label={`Corte em ${formatSeconds(cut)}`} key={`c${index}`}>
          <span className="cut-label">{formatSeconds(cut)}</span>
          <span className="cut-line" />
          <span className="cut-icon">
            <ScissorsIcon size={16} />
          </span>
        </div>,
      );
    }
  });
  const segmentCount = verdict.segments.length;
  const note = `${segmentCount} ${segmentCount === 1 ? "trecho" : "trechos de origens diferentes"} · ${timeline.cuts.length} ${
    timeline.cuts.length === 1 ? "corte" : "cortes"
  }`;
  return (
    <Frame note={note}>
      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div className="blocks">{items}</div>
        <div className="timeline-legend">
          <span>
            <span className="legend-dot">
              <ScissorsIcon size={10} strokeWidth={2.6} />
            </span>
            ponto em que o áudio salta para outro momento da gravação
          </span>
          <span>cada cor é um trecho de origem diferente</span>
        </div>
      </div>
    </Frame>
  );
}

function NotFoundChart({ timeline }: AlignmentChartProps) {
  return (
    <Frame note="nenhum trecho encontrado">
      <div>
        <QueryBar color="var(--color-not-found)" tint={UNMATCHED_COLORS.tint} durationS={timeline.durationS} dashed />
        <Axis durationS={timeline.durationS} />
        <p className="timeline-text">Nenhuma parte do áudio coincidiu com as gravações das sessões da base.</p>
      </div>
    </Frame>
  );
}

export function AlignmentChart(props: AlignmentChartProps) {
  if (props.verdict.kind === "contained") {
    return <ContainedChart {...props} />;
  }
  if (props.verdict.kind === "edited") {
    return <EditedChart {...props} />;
  }
  return <NotFoundChart {...props} />;
}
