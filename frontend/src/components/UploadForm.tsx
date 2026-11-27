import { useState, type DragEvent, type FormEvent } from "react";
import { WaveIcon } from "./Icons";

interface UploadFormProps {
  busy: boolean;
  onSubmit: (file: File) => void;
}

export function UploadForm({ busy, onSubmit }: UploadFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (file) {
      onSubmit(file);
    }
  }

  function handleDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    const dropped = event.dataTransfer.files[0];
    if (dropped) {
      setFile(dropped);
    }
  }

  return (
    <form className="card upload" onSubmit={handleSubmit}>
      <h2 className="upload-title">Arquivo de áudio</h2>
      <div
        className={`dropzone${dragging ? " is-dragging" : ""}`}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        <span style={{ color: "var(--color-olive)" }}>
          <WaveIcon size={44} strokeWidth={1.8} />
        </span>
        <span className="dropzone-text">Arraste o áudio para cá ou</span>
        <label htmlFor="audio" className="button button-secondary">
          Escolher arquivo
        </label>
        <input
          id="audio"
          className="sr-only"
          type="file"
          accept="audio/*"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
        <span className="hint" aria-live="polite">
          {file ? <span className="mono">{file.name}</span> : "Nenhum arquivo selecionado"}
        </span>
      </div>
      <p className="hint">
        MP3, áudio do WhatsApp (OGG), M4A ou WAV · até 20 MB e 120 s. Não é preciso informar quem falou nem quando.
      </p>
      <div className="upload-actions">
        <button type="submit" className="button button-primary" disabled={!file || busy}>
          Verificar áudio
        </button>
        <span className="hint">O áudio é usado só para esta consulta e não fica guardado.</span>
      </div>
    </form>
  );
}
