import type { ApiErrorBody } from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    public body: ApiErrorBody,
  ) {
    super(body.message);
  }
}

/** The per-launch token is injected into the served page; kept in memory only (never stored). */
function launchToken(): string {
  return document.querySelector<HTMLMetaElement>('meta[name="springpad-token"]')?.content ?? "";
}

async function parse<T>(res: Response): Promise<T> {
  if (res.ok) return (await res.json()) as T;
  let body: ApiErrorBody;
  try {
    body = (await res.json()) as ApiErrorBody;
  } catch {
    body = { code: `http_${res.status}`, message: res.statusText || "Request failed" };
  }
  if (!body.code) body = { code: `http_${res.status}`, message: JSON.stringify(body) };
  throw new ApiError(res.status, body);
}

export async function get<T>(path: string): Promise<T> {
  return parse<T>(await fetch(`/api/v1${path}`));
}

export async function postJson<T>(path: string, payload: unknown): Promise<T> {
  return parse<T>(
    await fetch(`/api/v1${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Springpad-Token": launchToken() },
      body: JSON.stringify(payload),
    }),
  );
}

export async function postForm<T>(path: string, form: FormData): Promise<T> {
  return parse<T>(
    await fetch(`/api/v1${path}`, {
      method: "POST",
      headers: { "X-Springpad-Token": launchToken() },
      body: form,
    }),
  );
}
