import type { ErrorKind } from "../api";

interface LoadingCardProps {
  totalHours: number | null;
}

export function LoadingCard({ totalHours }: LoadingCardProps) {
  return (
    <section className="card notice" aria-live="polite" style={{ ["--tone" as string]: "var(--color-ink-soft)" }}>
      <h2>Verificando</h2>
      <p className="loading-title">
        {totalHours ? `Comparando com ${Math.round(totalHours)} h de sessões…` : "Comparando com as sessões da base…"}
      </p>
      <div
        className="progress"
        role="progressbar"
        aria-label="Etapa 2 de 3"
        aria-valuemin={0}
        aria-valuemax={3}
        aria-valuenow={2}
      >
        <div />
      </div>
      <ol className="steps">
        <li>
          Enviando o arquivo <span className="done-badge">concluído</span>
        </li>
        <li>
          <strong>Gerando a impressão digital e buscando na base</strong>
        </li>
        <li className="is-pending">Montando o resultado</li>
      </ol>
    </section>
  );
}

const ERROR_COPY: Record<ErrorKind, { title: string; text: string; tone: string }> = {
  unreadable: {
    title: "Não foi possível ler o áudio",
    text: "O arquivo não parece ser áudio. Envie um MP3, OGG (WhatsApp), M4A ou WAV.",
    tone: "var(--color-error)",
  },
  too_large: {
    title: "Arquivo grande demais",
    text: "O limite é 20 MB e 120 s de áudio. Recorte só o trecho que você quer verificar e envie de novo.",
    tone: "var(--color-error)",
  },
  unavailable: {
    title: "Base indisponível",
    text: "Não conseguimos consultar a base agora. Tente de novo em alguns minutos.",
    tone: "var(--color-error)",
  },
  unknown: {
    title: "Algo deu errado",
    text: "A verificação não terminou. Tente de novo.",
    tone: "var(--color-error)",
  },
};

interface ErrorCardProps {
  kind: ErrorKind;
  detail: string;
  fileName: string | null;
  onRetry: () => void;
}

export function ErrorCard({ kind, detail, fileName, onRetry }: ErrorCardProps) {
  const copy = ERROR_COPY[kind];
  return (
    <section className="card notice" role="alert" style={{ ["--tone" as string]: copy.tone }}>
      <h2>{copy.title}</h2>
      <p>
        {fileName && kind === "unreadable" ? (
          <>
            O arquivo <span className="mono">{fileName}</span> não parece ser áudio. Envie um MP3, OGG (WhatsApp), M4A
            ou WAV.
          </>
        ) : (
          copy.text
        )}
      </p>
      <p className="detail">{detail}</p>
      <button type="button" className="button button-secondary" onClick={onRetry}>
        {kind === "unreadable" ? "Escolher outro arquivo" : "Voltar"}
      </button>
    </section>
  );
}

export function ShortAudioCard({ onRetry }: { onRetry: () => void }) {
  return (
    <section className="card notice" role="alert" style={{ ["--tone" as string]: "var(--color-not-found)" }}>
      <h2>Áudio curto demais</h2>
      <p>
        Com menos de <span className="mono">2 s</span> de som não dá para concluir nada. Envie um trecho maior.
      </p>
      <button type="button" className="button button-secondary" onClick={onRetry}>
        Escolher outro arquivo
      </button>
    </section>
  );
}
