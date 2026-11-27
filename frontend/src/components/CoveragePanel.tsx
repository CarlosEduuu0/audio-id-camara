import { eventLabel, formatDate, formatHours } from "../format";
import type { Coverage } from "../types";

interface CoveragePanelProps {
  coverage: Coverage | null;
  failed: boolean;
  highlighted: Set<number>;
}

export function CoveragePanel({ coverage, failed, highlighted }: CoveragePanelProps) {
  const sessions = coverage ? [...coverage.sessions].sort((a, b) => a.started_at.localeCompare(b.started_at)) : [];
  return (
    <aside className="card coverage" aria-label="Cobertura da base">
      <div className="coverage-head">
        <h2>Índice da base</h2>
        <p>
          {coverage ? (
            <>
              {sessions.length} {sessions.length === 1 ? "sessão deliberativa" : "sessões deliberativas"} do Plenário ·{" "}
              <span className="mono">{Math.round(coverage.total_hours)} h</span>
            </>
          ) : failed ? (
            "Não foi possível carregar a lista de sessões."
          ) : (
            "Carregando sessões…"
          )}
        </p>
      </div>
      {sessions.length > 0 ? (
        <table>
          <tbody>
            {sessions.map((session) => (
              <tr key={session.session_code}>
                <td className="mono">{formatDate(session.started_at)}</td>
                <td>
                  {highlighted.has(session.session_code) ? <strong>{eventLabel(session.event_type)}</strong> : eventLabel(session.event_type)}
                </td>
                <td className="mono" style={{ textAlign: "right" }}>
                  {formatHours(session.duration_s)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      <p className="coverage-foot">{coverage?.source_notice ?? "Fonte: Câmara dos Deputados"} — Arquivo Sonoro.</p>
    </aside>
  );
}
