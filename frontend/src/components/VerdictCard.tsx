import type { ReactNode } from "react";
import type { Timeline } from "../alignment";
import { eventLabel, formatClock, formatDate, formatSeconds } from "../format";
import type { Coverage, Verdict } from "../types";
import { CheckIcon, ScissorsIcon, SearchOffIcon } from "./Icons";

interface VerdictCardProps {
  verdict: Verdict;
  timeline: Timeline;
  coverage: Coverage | null;
}

interface Stat {
  value: string;
  label: string;
}

function joinList(items: ReactNode[]): ReactNode[] {
  return items.flatMap((item, i) => {
    if (i === 0) {
      return [item];
    }
    return [i === items.length - 1 ? " e " : ", ", item];
  });
}

function Shell({
  tone,
  icon,
  title,
  stats,
  source,
  children,
}: {
  tone: string;
  icon: ReactNode;
  title: string;
  stats: Stat[];
  source: string;
  children: ReactNode;
}) {
  return (
    <article className="card verdict" style={{ ["--tone" as string]: tone }} aria-live="polite">
      <div className="verdict-head">
        <span className="verdict-icon">{icon}</span>
        <div>
          <span className="verdict-label">Veredito</span>
          <h2 className="verdict-title">{title}</h2>
        </div>
      </div>
      {children}
      <div className="stats">
        {stats.map((stat) => (
          <div className="stat" key={stat.label}>
            <strong>{stat.value}</strong>
            <span>{stat.label}</span>
          </div>
        ))}
      </div>
      <p className="source">{source} — Arquivo Sonoro, Plenário da Câmara dos Deputados.</p>
    </article>
  );
}

export function VerdictCard({ verdict, timeline, coverage }: VerdictCardProps) {
  const duration = formatSeconds(verdict.query_duration_s);

  if (verdict.kind === "contained") {
    const segment = verdict.segments[0];
    return (
      <Shell
        source={verdict.source_notice}
        tone="var(--color-contained)"
        icon={<CheckIcon size={30} />}
        title="Contido"
        stats={[
          { value: `${Math.round(verdict.coverage * 100)}%`, label: "do áudio corresponde" },
          { value: "1", label: "trecho contínuo" },
          { value: duration, label: "analisados" },
        ]}
      >
        <p className="verdict-lead">
          Este trecho aparece de forma contínua na{" "}
          <strong>
            {eventLabel(segment.event_type)} de {formatDate(segment.source_start)}
          </strong>
          , a partir de{" "}
          <span className="tag">
            {segment.approximate ? "≈ " : ""}
            {formatClock(segment.source_start)}
          </span>
          {segment.speaker ? (
            <>
              , na fala de <strong>{segment.speaker}</strong>
            </>
          ) : null}
          .
        </p>
      </Shell>
    );
  }

  if (verdict.kind === "edited") {
    const sessions = new Set(verdict.segments.map((s) => s.session_code)).size;
    const hasUnmatched = timeline.blocks.some((b) => b.kind === "unmatched");
    const cuts = timeline.cuts.length > 0 ? timeline.cuts.map((c) => c.atS) : verdict.cut_points_s;
    const lead =
      verdict.segments.length > 1 ? (
        <>
          O áudio foi montado com <strong>{verdict.segments.length} trechos de momentos diferentes</strong>, de{" "}
          {sessions === 1 ? "uma sessão" : `${sessions} sessões`}. Cada parte é real, mas a sequência não aconteceu
          assim no Plenário.
        </>
      ) : (
        <>
          Só uma parte do áudio corresponde a uma sessão. O restante <strong>não está na gravação</strong> e foi
          acrescentado ao trecho original.
        </>
      );
    return (
      <Shell
        source={verdict.source_notice}
        tone="var(--color-edited)"
        icon={<ScissorsIcon size={30} />}
        title="Editado"
        stats={[
          { value: String(cuts.length), label: cuts.length === 1 ? "corte encontrado" : "cortes encontrados" },
          { value: String(verdict.segments.length), label: "trechos de origem" },
          { value: String(sessions), label: sessions === 1 ? "sessão envolvida" : "sessões envolvidas" },
        ]}
      >
        <p className="verdict-lead">{lead}</p>
        {cuts.length > 0 ? (
          <p className="verdict-note" style={{ ["--tag-bg" as string]: "var(--color-edited-tint)", ["--tag-fg" as string]: "var(--color-edited)" }}>
            {cuts.length === 1 ? "Corte em " : "Cortes em "}
            {joinList(
              cuts.map((c) => (
                <span className="tag" key={c}>
                  {formatSeconds(c)}
                </span>
              )),
            )}{" "}
            do áudio enviado, com tolerância de ±1 s.
            {hasUnmatched ? " Há partes do áudio sem correspondência nas sessões da base." : ""}
          </p>
        ) : null}
      </Shell>
    );
  }

  const sessionCount = coverage?.sessions.length ?? 0;
  const hours = coverage ? `${Math.round(coverage.total_hours)} h` : "—";
  return (
    <Shell
      source={verdict.source_notice}
      tone="var(--color-not-found)"
      icon={<SearchOffIcon size={30} />}
      title="Não encontrado nesta base"
      stats={[
        { value: "0", label: "trechos encontrados" },
        { value: String(sessionCount), label: "sessões consultadas" },
        { value: hours, label: "de gravação" },
      ]}
    >
      <p className="verdict-lead">
        Nenhum trecho deste áudio corresponde às gravações das {sessionCount} sessões indexadas.
      </p>
      <p className="verdict-note">
        <strong>Isso não significa que nunca foi dito.</strong> A base cobre apenas as sessões listadas ao lado. O áudio
        também pode ter sido regravado em ambiente ruidoso, acelerado ou alterado a ponto de não ser reconhecido.
      </p>
    </Shell>
  );
}
