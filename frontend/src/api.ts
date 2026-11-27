import type { Coverage, Verdict } from "./types";

const BASE_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export type ErrorKind = "unreadable" | "too_large" | "unavailable" | "unknown";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function errorKind(status: number): ErrorKind {
  if (status === 422) {
    return "unreadable";
  }
  if (status === 413) {
    return "too_large";
  }
  if (status === 0 || status === 503) {
    return "unavailable";
  }
  return "unknown";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, init);
  } catch {
    throw new ApiError(0, "server unreachable");
  }
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      detail = response.statusText;
    }
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

export function queryAudio(file: File): Promise<Verdict> {
  const form = new FormData();
  form.append("file", file);
  return request<Verdict>("/api/query", { method: "POST", body: form });
}

export function fetchCoverage(): Promise<Coverage> {
  return request<Coverage>("/api/coverage");
}
