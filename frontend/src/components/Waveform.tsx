const STEP = 4;

function amplitude(i: number, seed: number): number {
  return Math.abs(
    Math.sin(i * 0.37 + seed) * 0.6 + Math.sin(i * 1.13 + seed * 2.1) * 0.3 + Math.sin(i * 2.71 + seed) * 0.1,
  );
}

interface WaveformProps {
  bars: number;
  color: string;
  seed: number;
  opacity?: number;
}

export function Waveform({ bars, color, seed, opacity = 1 }: WaveformProps) {
  const count = Math.max(4, Math.round(bars));
  return (
    <svg
      aria-hidden="true"
      viewBox={`0 0 ${count * STEP} 40`}
      preserveAspectRatio="none"
      style={{ width: "100%", height: "100%", display: "block" }}
      fill={color}
      opacity={opacity}
    >
      {Array.from({ length: count }, (_, i) => {
        const h = 6 + amplitude(i, seed) * 30;
        return <rect key={i} x={i * STEP + 1} y={20 - h / 2} width={2} height={h} rx={1} />;
      })}
    </svg>
  );
}
