import { useEffect, useMemo, useState } from "react";
import { buildTimeline } from "./alignment";
import { ApiError, errorKind, fetchCoverage, queryAudio, type ErrorKind } from "./api";
import { AlignmentChart } from "./components/AlignmentChart";
import { CoveragePanel } from "./components/CoveragePanel";
import { ArrowIcon } from "./components/Icons";
import { SegmentList } from "./components/SegmentList";
import { ErrorCard, LoadingCard, ShortAudioCard } from "./components/StatusCards";
import { UploadForm } from "./components/UploadForm";
import { VerdictCard } from "./components/VerdictCard";
import { formatPlayback } from "./format";
import type { Coverage, Verdict } from "./types";

type ViewState =
  | { kind: "idle" }
  | { kind: "loading"; fileName: string }
  | { kind: "result"; fileName: string; verdict: Verdict }
  | { kind: "error"; fileName: string; error: ErrorKind; detail: string };

function Intro() {
  return (
    <>
      <div className="intro">
        <h1>Este áudio foi mesmo dito no Plenário?</h1>
        <p>
          Envie o arquivo. O sistema compara a impressão digital do som com as gravações oficiais das sessões e diz se o
          trecho aparece inteiro, se foi montado a partir de partes diferentes ou se não está na base.
        </p>
      </div>
    </>
  );
}

function VerdictLegend() {
  return (
    <div className="card legend-grid">
      <div>
        <strong style={{ color: "var(--color-contained)" }}>Contido</strong>
        <span>O trecho inteiro aparece, sem interrupção, numa sessão. Mostramos sessão, horário e orador.</span>
      </div>
      <div>
        <strong style={{ color: "var(--color-edited)" }}>Editado</strong>
        <span>
          Partes do trecho vêm de momentos diferentes, ou há áudio que não é da sessão. Mostramos onde estão os cortes.
        </span>
      </div>
      <div>
        <strong style={{ color: "var(--color-not-found)" }}>Não encontrado nesta base</strong>
        <span>Nada corresponde às sessões indexadas. Isso não prova que nunca foi dito.</span>
      </div>
    </div>
  );
}

function NotFoundAdvice() {
  return (
    <div className="card advice">
      <h2 className="section-title">O que fazer agora</h2>
      <ul>
        <li>Procure o vídeo ou a ata da sessão em que a fala teria acontecido.</li>
        <li>Se tiver uma versão maior ou de melhor qualidade do áudio, envie de novo.</li>
        <li>Desconfie de áudios sem data, sessão ou contexto.</li>
      </ul>
    </div>
  );
}

function Result({ fileName, verdict, coverage, onReset }: { fileName: string; verdict: Verdict; coverage: Coverage | null; onReset: () => void }) {
  const timeline = useMemo(() => buildTimeline(verdict), [verdict]);
  if (verdict.kind === "not_found" && verdict.reason === "insufficient_audio") {
    return <ShortAudioCard onRetry={onReset} />;
  }
  return (
    <>
      <p className="file-line">
        Arquivo analisado: <span className="mono">{fileName}</span> ·{" "}
        <span className="mono">{formatPlayback(verdict.query_duration_s)}</span> de áudio
      </p>
      <VerdictCard verdict={verdict} timeline={timeline} coverage={coverage} />
      <AlignmentChart verdict={verdict} timeline={timeline} coverage={coverage} />
      {verdict.segments.length > 0 ? <SegmentList verdict={verdict} timeline={timeline} /> : <NotFoundAdvice />}
      <div>
        <button type="button" className="button button-primary" onClick={onReset}>
          Verificar outro áudio <ArrowIcon size={18} />
        </button>
      </div>
    </>
  );
}

export default function App() {
  const [view, setView] = useState<ViewState>({ kind: "idle" });
  const [coverage, setCoverage] = useState<Coverage | null>(null);
  const [coverageFailed, setCoverageFailed] = useState(false);

  useEffect(() => {
    fetchCoverage()
      .then(setCoverage)
      .catch(() => setCoverageFailed(true));
  }, []);

  async function verify(file: File) {
    setView({ kind: "loading", fileName: file.name });
    try {
      const verdict = await queryAudio(file);
      setView({ kind: "result", fileName: file.name, verdict });
    } catch (error) {
      const apiError = error instanceof ApiError ? error : new ApiError(-1, String(error));
      setView({ kind: "error", fileName: file.name, error: errorKind(apiError.status), detail: apiError.detail });
    }
  }

  function reset() {
    setView({ kind: "idle" });
  }

  const highlighted = new Set(view.kind === "result" ? view.verdict.segments.map((s) => s.session_code) : []);
  const onResult = view.kind === "result";

  return (
    <div className="page">
      <header className="topbar">
        <div className="topbar-inner">
          <span className="brand">Foi dito na Câmara?</span>
          <span className="disclaimer">Projeto acadêmico · CESUPA · não é um serviço oficial da Câmara dos Deputados</span>
        </div>
      </header>
      <nav aria-label="Trilha" className="crumbs">
        Verificação de procedência › <strong>{onResult ? "Resultado" : "Enviar áudio"}</strong>
        {onResult ? (
          <>
            {" "}
            ·{" "}
            <button type="button" className="link-button" onClick={reset}>
              verificar outro áudio
            </button>
          </>
        ) : null}
      </nav>
      <main className="layout">
        <section className="main-column">
          {view.kind === "idle" ? (
            <>
              <Intro />
              <UploadForm busy={false} onSubmit={verify} />
              <VerdictLegend />
            </>
          ) : null}
          {view.kind === "loading" ? <LoadingCard totalHours={coverage?.total_hours ?? null} /> : null}
          {view.kind === "error" ? (
            <ErrorCard kind={view.error} detail={view.detail} fileName={view.fileName} onRetry={reset} />
          ) : null}
          {view.kind === "result" ? (
            <Result fileName={view.fileName} verdict={view.verdict} coverage={coverage} onReset={reset} />
          ) : null}
        </section>
        <CoveragePanel coverage={coverage} failed={coverageFailed} highlighted={highlighted} />
      </main>
    </div>
  );
}
