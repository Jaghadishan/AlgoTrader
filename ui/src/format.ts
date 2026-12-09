const IST = "Asia/Kolkata";

export function formatIst(epochSeconds: number | null): string {
  if (epochSeconds === null) return "n/a";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: IST,
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(epochSeconds * 1000));
}

export function formatAge(seconds: number | null): string {
  if (seconds === null) return "unknown";
  if (seconds < 90) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 120) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours} h`;
  return `${Math.floor(hours / 24)} days`;
}

export function errorText(err: unknown): string {
  if (err && typeof err === "object" && "body" in err) {
    const body = (err as { body: { code: string; message: string } }).body;
    return `${body.message} (${body.code})`;
  }
  return err instanceof Error ? err.message : "Unexpected error";
}
