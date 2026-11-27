const ISO = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})/;

function parts(iso: string): string[] {
  const match = ISO.exec(iso);
  if (!match) {
    throw new Error(`invalid timestamp: ${iso}`);
  }
  return match.slice(1);
}

export function formatClock(iso: string): string {
  const [, , , hh, mm, ss] = parts(iso);
  return `${hh}:${mm}:${ss}`;
}

export function formatDate(iso: string): string {
  const [year, month, day] = parts(iso);
  return `${day}/${month}/${year}`;
}

function decimal(value: number): string {
  return value.toFixed(1).replace(".", ",");
}

export function formatSeconds(seconds: number): string {
  return `${decimal(seconds)} s`;
}

export function formatPlayback(seconds: number): string {
  const tenths = Math.round(seconds * 10);
  const minutes = Math.floor(tenths / 600);
  const rest = (tenths - minutes * 600) / 10;
  return `${String(minutes).padStart(2, "0")}:${decimal(rest).padStart(4, "0")}`;
}

export function formatHours(seconds: number): string {
  const totalMinutes = Math.round(seconds / 60);
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes - hours * 60;
  return `${hours}h${String(minutes).padStart(2, "0")}`;
}

export function eventLabel(eventType: string): string {
  return eventType.replace(/^Plenário\s*-\s*/, "");
}
